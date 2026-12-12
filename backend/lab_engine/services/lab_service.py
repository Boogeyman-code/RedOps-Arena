
from datetime import datetime, timezone
import base64
import binascii
import json
import hashlib
import re
import uuid
from pathlib import Path

from sqlalchemy.orm import Session

from backend.models.user import User
from backend.config import settings
from backend.models.lab import (
    Lab,
    LabSession,
    LabSubmission,
    LabRelease,
    LabTargetSpec,
    LabScopeEntry,
    LabObjective,
    LabHint,
    LabFinding,
    LabEvidence,
    LabObjectiveProgress,
)
from backend.lab_engine.manifest import (
    LabManifest,
    canonical_manifest_digest,
    canonical_manifest_json,
)
from backend.lab_engine.validator_registry import validator_registry
from pydantic import ValidationError
from backend.lab_engine.services.exceptions import (
    LabNotFoundError,
    UserNotFoundError,
    LabNotPublishedError,
    LabSessionNotFoundError,
    LabSessionNotActiveError
)


def create_lab(
    db: Session,
    slug: str,
    title: str,
    description: str,
    category: str = "Web VAPT",
    difficulty: str = "beginner"
):
    """Create a new lab."""

    try:
        lab = Lab(
            slug=slug,
            title=title,
            description=description,
            category=category,
            difficulty=difficulty,
            status="draft"
        )

        db.add(lab)
        db.commit()
        db.refresh(lab)

        return lab

    except Exception:
        db.rollback()
        raise


def list_labs(db: Session, status: str = None):
    """Retrieve labs, optionally filtered by status."""

    query = db.query(Lab)

    if status:
        query = query.filter(Lab.status == status)

    return query.order_by(Lab.id.asc()).all()


def start_lab_session(
    db: Session,
    user_id: int,
    lab_id: int
):
    """Start a lab session for an existing user."""

    user = db.get(User, user_id)

    if user is None:
        raise UserNotFoundError("User not found.")

    lab = db.get(Lab, lab_id)

    if lab is None:
        raise LabNotFoundError("Lab not found.")

    if lab.status != "published":
        raise LabNotPublishedError("This lab is not available yet.")

    try:
        session = LabSession(
            user_id=user_id,
            lab_id=lab_id,
            status="active"
        )

        db.add(session)
        db.commit()
        db.refresh(session)

        return session

    except Exception:
        db.rollback()
        raise


def submit_lab_answer(
    db: Session,
    user_id: int,
    session_id: int,
    content: str,
    evidence: str = None
):
    """Save an answer for a user's active lab session."""

    session = (
        db.query(LabSession)
        .filter(
            LabSession.id == session_id,
            LabSession.user_id == user_id
        )
        .first()
    )

    if session is None:
        raise LabSessionNotFoundError("Lab session not found.")

    if session.status != "active":
        raise LabSessionNotActiveError("This lab session is not active.")

    try:
        submission = LabSubmission(
            session_id=session_id,
            submission_type="answer",
            content=content,
            evidence=evidence
        )

        db.add(submission)
        db.commit()
        db.refresh(submission)

        return submission

    except Exception:
        db.rollback()
        raise


def complete_lab_session(
    db: Session,
    user_id: int,
    session_id: int
):
    """Mark a user's active lab session as completed."""

    session = (
        db.query(LabSession)
        .filter(
            LabSession.id == session_id,
            LabSession.user_id == user_id
        )
        .first()
    )

    if session is None:
        raise LabSessionNotFoundError("Lab session not found.")

    if session.status != "active":
        raise LabSessionNotActiveError("This lab session is not active.")

    try:
        session.status = "completed"
        session.completed_at = datetime.now(timezone.utc)

        db.commit()
        db.refresh(session)

        return session

    except Exception:
        db.rollback()
        raise


def validate_lab_manifest(manifest_data: dict) -> LabManifest:
    """Strictly validate and normalize a version 1 lab manifest."""
    try:
        manifest = LabManifest.model_validate(manifest_data)
    except ValidationError as error:
        raise ValueError("Invalid lab manifest: " + error.json(include_url=False))

    declared = [
        (validator.validator_id, validator.validator_version)
        for validator in manifest.registered_validators
    ]
    try:
        validator_registry.validate_declared(declared)
    except (KeyError, ValueError) as error:
        raise ValueError(str(error))

    for objective in manifest.objectives:
        try:
            objective.validator_config = validator_registry.validate_config(
                objective.validator_id,
                objective.validator_version,
                objective.validator_config,
            )
        except Exception as error:
            raise ValueError(
                f"Invalid validator configuration for objective {objective.objective_id}: {error}"
            )

    return manifest


def validate_target_and_scope(manifest: LabManifest) -> None:
    target_ports = {
        target.service_key: set(target.internal_ports)
        for target in manifest.targets
    }
    for scope in manifest.scope_entries:
        if scope.service_key not in target_ports:
            raise ValueError("Scope entry references an unknown target.")
        if not set(scope.ports).issubset(target_ports[scope.service_key]):
            raise ValueError("Scope ports must belong to the target's internal ports.")


def create_draft_release(
    db: Session,
    lab_id: int,
    manifest_data: dict,
) -> LabRelease:
    lab = db.get(Lab, lab_id)
    if lab is None:
        raise LabNotFoundError("Lab not found.")

    manifest = validate_lab_manifest(manifest_data)
    validate_target_and_scope(manifest)

    if manifest.lab.slug != lab.slug:
        raise ValueError("Manifest lab identity must match the lab slug.")

    digest = canonical_manifest_digest(manifest)
    snapshot = canonical_manifest_json(manifest)

    existing = (
        db.query(LabRelease)
        .filter(
            LabRelease.lab_id == lab_id,
            LabRelease.release_version == manifest.release_version,
        )
        .first()
    )
    if existing is not None:
        raise ValueError("A release with this lab and version already exists.")

    try:
        release = LabRelease(
            lab_id=lab_id,
            release_version=manifest.release_version,
            manifest_digest=digest,
            manifest_snapshot=snapshot,
            experience_mode=manifest.experience_mode,
            public_access=manifest.public_access,
            lifecycle_status="draft",
        )
        db.add(release)
        db.flush()

        for target in manifest.targets:
            db.add(
                LabTargetSpec(
                    release_id=release.id,
                    service_key=target.service_key,
                    image_reference=target.image_reference,
                    image_digest=target.image_digest,
                    internal_port=target.internal_ports[0],
                    health_check=target.health_check.model_dump(),
                    startup_order=target.startup_order,
                )
            )

        for scope in manifest.scope_entries:
            db.add(
                LabScopeEntry(
                    release_id=release.id,
                    service_key=scope.service_key,
                    host_alias=scope.host_alias,
                    ports=scope.ports,
                    allowed_paths=scope.allowed_paths,
                )
            )

        objectives_by_key = {}
        for objective in manifest.objectives:
            objective_row = LabObjective(
                release_id=release.id,
                objective_key=objective.objective_id,
                title=objective.title,
                description=objective.description,
                visibility=objective.visibility,
                validator_id=objective.validator_id,
                validator_version=objective.validator_version,
                validator_config=objective.validator_config,
                points=objective.points,
            )
            db.add(objective_row)
            db.flush()
            objectives_by_key[objective.objective_id] = objective_row

        for hint in manifest.hints:
            db.add(
                LabHint(
                    release_id=release.id,
                    objective_id=objectives_by_key[hint.objective_id].id,
                    hint_key=hint.hint_id,
                    tier=hint.tier,
                    text=hint.text,
                    cost_points=hint.cost_points,
                )
            )

        db.commit()
        db.refresh(release)
        return release
    except Exception:
        db.rollback()
        raise


def import_manifest(
    db: Session,
    manifest_data: dict,
) -> LabRelease:
    """Create or reconcile a lab and its draft release from one validated manifest."""
    manifest = validate_lab_manifest(manifest_data)
    validate_target_and_scope(manifest)

    lab = db.query(Lab).filter(Lab.slug == manifest.lab.slug).first()

    try:
        if lab is None:
            lab = Lab(
                slug=manifest.lab.slug,
                title=manifest.lab.title,
                description=manifest.lab.description,
                category=manifest.lab.category,
                difficulty=manifest.lab.difficulty,
                status="draft",
            )
            db.add(lab)
            db.flush()
        else:
            if lab.status == "draft":
                lab.title = manifest.lab.title
                lab.description = manifest.lab.description
                lab.category = manifest.lab.category
                lab.difficulty = manifest.lab.difficulty

        digest = canonical_manifest_digest(manifest)
        existing_digest = (
            db.query(LabRelease)
            .filter(LabRelease.manifest_digest == digest)
            .first()
        )
        if existing_digest is not None:
            if existing_digest.lab_id != lab.id:
                raise ValueError("This manifest digest is already imported for a different lab.")
            db.commit()
            db.refresh(existing_digest)
            return existing_digest

        existing_version = (
            db.query(LabRelease)
            .filter(
                LabRelease.lab_id == lab.id,
                LabRelease.release_version == manifest.release_version,
            )
            .first()
        )
        if existing_version is not None:
            raise ValueError(
                "A release with this lab and version already exists."
            )

        release = LabRelease(
            lab_id=lab.id,
            release_version=manifest.release_version,
            manifest_digest=digest,
            manifest_snapshot=canonical_manifest_json(manifest),
            experience_mode=manifest.experience_mode,
            public_access=manifest.public_access,
            lifecycle_status="draft",
        )
        db.add(release)
        db.flush()

        for target in manifest.targets:
            db.add(
                LabTargetSpec(
                    release_id=release.id,
                    service_key=target.service_key,
                    image_reference=target.image_reference,
                    image_digest=target.image_digest,
                    internal_port=target.internal_ports[0],
                    health_check=target.health_check.model_dump(),
                    startup_order=target.startup_order,
                )
            )

        for scope in manifest.scope_entries:
            db.add(
                LabScopeEntry(
                    release_id=release.id,
                    service_key=scope.service_key,
                    host_alias=scope.host_alias,
                    ports=scope.ports,
                    allowed_paths=scope.allowed_paths,
                )
            )

        objectives_by_key = {}
        for objective in manifest.objectives:
            objective_row = LabObjective(
                release_id=release.id,
                objective_key=objective.objective_id,
                title=objective.title,
                description=objective.description,
                visibility=objective.visibility,
                validator_id=objective.validator_id,
                validator_version=objective.validator_version,
                validator_config=objective.validator_config,
                points=objective.points,
            )
            db.add(objective_row)
            db.flush()
            objectives_by_key[objective.objective_id] = objective_row

        for hint in manifest.hints:
            db.add(
                LabHint(
                    release_id=release.id,
                    objective_id=objectives_by_key[hint.objective_id].id,
                    hint_key=hint.hint_id,
                    tier=hint.tier,
                    text=hint.text,
                    cost_points=hint.cost_points,
                )
            )

        db.commit()
        db.refresh(release)
        return release
    except Exception:
        db.rollback()
        raise


def import_phase5_catalog(db: Session) -> list[LabRelease]:
    from labs.web.catalog import load_phase5_catalog

    releases: list[LabRelease] = []
    for manifest in load_phase5_catalog():
        releases.append(import_manifest(db, manifest.model_dump(mode="json")))
    return releases


def publish_release(db: Session, release_id: int) -> LabRelease:
    release = db.get(LabRelease, release_id)
    if release is None:
        raise LabNotFoundError("Lab release not found.")
    if release.lifecycle_status == "published":
        return release
    if release.lifecycle_status == "archived":
        raise ValueError("Archived lab releases cannot be published.")

    manifest = validate_lab_manifest(json.loads(release.manifest_snapshot))
    validate_target_and_scope(manifest)
    try:
        release.published_at = datetime.now(timezone.utc)
        release.lifecycle_status = "published"
        db.commit()
        db.refresh(release)
        return release
    except Exception:
        db.rollback()
        raise


def archive_release(db: Session, release_id: int) -> LabRelease:
    release = db.get(LabRelease, release_id)
    if release is None:
        raise LabNotFoundError("Lab release not found.")
    try:
        release.archived_at = datetime.now(timezone.utc)
        release.lifecycle_status = "archived"
        db.commit()
        db.refresh(release)
        return release
    except Exception:
        db.rollback()
        raise


def modify_published_release(release: LabRelease, **changes) -> None:
    if release.lifecycle_status == "published":
        raise ValueError("Published lab releases are immutable.")
    for name, value in changes.items():
        setattr(release, name, value)


def list_releases(db: Session, lab_id: int = None, lifecycle_status: str = None) -> list[LabRelease]:
    query = db.query(LabRelease)
    if lab_id is not None:
        query = query.filter(LabRelease.lab_id == lab_id)
    if lifecycle_status is not None:
        query = query.filter(LabRelease.lifecycle_status == lifecycle_status)
    return query.order_by(LabRelease.id.asc()).all()


def get_release(db: Session, release_id: int) -> LabRelease:
    release = db.get(LabRelease, release_id)
    if release is None:
        raise LabNotFoundError("Lab release not found.")
    return release


def learner_visible_release(release: LabRelease) -> dict:
    """Return learner-safe release data with hidden objectives and validators removed."""
    manifest = json.loads(release.manifest_snapshot)
    visible_objectives = [
        {
            "objective_id": objective["objective_id"],
            "title": objective["title"],
            "description": objective["description"],
            "points": objective["points"],
            "remediation": objective.get("remediation", ""),
            "completion_criteria": objective.get("completion_criteria", []),
            "references": objective.get("references", []),
        }
        for objective in manifest["objectives"]
        if objective["visibility"] == "visible"
    ]
    visible_objective_ids = {
        objective["objective_id"] for objective in manifest["objectives"]
        if objective["visibility"] == "visible"
    }
    hints = [
        {
            "hint_id": hint["hint_id"],
            "objective_id": hint["objective_id"],
            "tier": hint["tier"],
            "cost_points": hint["cost_points"],
        }
        for hint in manifest["hints"]
        if hint["objective_id"] in visible_objective_ids
    ]
    return {
        "lab": manifest["lab"],
        "release_version": manifest["release_version"],
        "experience_mode": manifest["experience_mode"],
        "scope_entries": manifest["scope_entries"],
        "objectives": visible_objectives,
        "hints": hints,
        "resource_limits": manifest["resource_limits"],
        "session_lease": manifest["session_lease"],
        "education": manifest.get("education", {}),
    }


def submit_lab_finding(
    db: Session,
    user_id: int,
    session_id: int,
    title: str,
    description: str,
    severity: str,
    affected_asset: str | None = None,
    impact: str | None = None,
    remediation: str | None = None,
    reproduction_steps: str | None = None,
    administrator: bool = False,
) -> LabFinding:
    query = db.query(LabSession).filter(LabSession.id == session_id)
    if not administrator:
        query = query.filter(LabSession.user_id == user_id)
    session = query.first()
    if session is None:
        raise LabSessionNotFoundError("Lab session not found.")
    finding = LabFinding(
        session_id=session_id,
        title=title,
        description=description,
        severity=severity,
        affected_asset=affected_asset,
        impact=impact,
        remediation=remediation,
        reproduction_steps=reproduction_steps,
        evaluation_status="pending",
        created_at=datetime.now(timezone.utc),
        updated_at=datetime.now(timezone.utc),
    )
    db.add(finding)
    db.commit()
    db.refresh(finding)
    return finding


def submit_lab_evidence(
    db: Session,
    user_id: int,
    session_id: int,
    evidence_type: str,
    content: str,
    content_type: str = "text/plain",
    finding_id: int | None = None,
    administrator: bool = False,
) -> LabEvidence:
    query = db.query(LabSession).filter(LabSession.id == session_id)
    if not administrator:
        query = query.filter(LabSession.user_id == user_id)
    session = query.first()
    if session is None:
        raise LabSessionNotFoundError("Lab session not found.")

    if finding_id is not None:
        finding = db.get(LabFinding, finding_id)
        if finding is None or finding.session_id != session_id:
            raise LabSessionNotFoundError("Lab finding not found.")

    if evidence_type == "file":
        if content_type not in {
            "application/octet-stream",
            "image/png",
            "image/jpeg",
            "application/pdf",
        }:
            raise ValueError("Unsupported evidence file content type.")
        try:
            encoded = base64.b64decode(content, validate=True)
        except binascii.Error as error:
            raise ValueError("Evidence file content must be valid base64.") from error
        if len(encoded) > 65536:
            raise ValueError("Evidence content exceeds the 64 KiB limit.")
        normalized = None
        extension = {
            "application/octet-stream": "bin",
            "image/png": "png",
            "image/jpeg": "jpg",
            "application/pdf": "pdf",
        }[content_type]
    else:
        if len(content.encode("utf-8")) > 65536:
            raise ValueError("Evidence content exceeds the 64 KiB limit.")
        if any(ord(character) < 32 and character not in "\t\r\n" for character in content):
            raise ValueError("Evidence contains disallowed control characters.")
        normalized = content.replace("\r\n", "\n")
        encoded = normalized.encode("utf-8")
        extension = "txt"

    storage_key = (
        f"private/sessions/{session_id}/"
        f"{finding_id or 'unlinked'}/{uuid.uuid4().hex}.{extension}"
    )
    storage_path = settings.evidence_dir / Path(*storage_key.split("/"))
    storage_path.parent.mkdir(parents=True, exist_ok=True)
    storage_path.write_bytes(encoded)

    evidence = LabEvidence(
        session_id=session_id,
        finding_id=finding_id,
        evidence_type=evidence_type,
        private_storage_key=storage_key,
        sha256_digest=hashlib.sha256(encoded).hexdigest(),
        byte_size=len(encoded),
        content_type=content_type,
        content_text=normalized,
        uploaded_at=datetime.now(timezone.utc),
        retention_expires_at=None,
    )
    db.add(evidence)
    db.commit()
    db.refresh(evidence)
    return evidence


def delete_lab_evidence(
    db: Session,
    user_id: int,
    session_id: int,
    evidence_id: int,
    administrator: bool = False,
) -> None:
    query = db.query(LabSession).filter(LabSession.id == session_id)
    if not administrator:
        query = query.filter(LabSession.user_id == user_id)
    session = query.first()
    if session is None:
        raise LabSessionNotFoundError("Lab session not found.")

    evidence = db.get(LabEvidence, evidence_id)
    if evidence is None or evidence.session_id != session_id:
        raise LabSessionNotFoundError("Lab evidence not found.")

    storage_path = settings.evidence_dir / Path(*evidence.private_storage_key.split("/"))
    if storage_path.is_file():
        storage_path.unlink()
    db.delete(evidence)
    db.commit()


def cleanup_expired_evidence(db: Session, now: datetime | None = None) -> int:
    cutoff = now or datetime.now(timezone.utc)
    rows = (
        db.query(LabEvidence)
        .filter(
            LabEvidence.retention_expires_at.is_not(None),
            LabEvidence.retention_expires_at <= cutoff,
        )
        .all()
    )
    removed = 0
    for evidence in rows:
        storage_path = settings.evidence_dir / Path(*evidence.private_storage_key.split("/"))
        if storage_path.is_file():
            storage_path.unlink()
        db.delete(evidence)
        removed += 1
    db.commit()
    return removed


def submit_lab_challenge(
    db: Session,
    user_id: int,
    session_id: int,
    objective_id: str,
    submitted_flag: str,
    administrator: bool = False,
) -> LabObjectiveProgress:
    query = db.query(LabSession).filter(LabSession.id == session_id)
    if not administrator:
        query = query.filter(LabSession.user_id == user_id)
    session = query.first()
    if session is None:
        raise LabSessionNotFoundError("Lab session not found.")
    if session.release is None:
        raise ValueError("Historical sessions have no release challenge.")

    objective = (
        db.query(LabObjective)
        .filter(
            LabObjective.release_id == session.release_id,
            LabObjective.objective_key == objective_id,
        )
        .first()
    )
    if objective is None:
        raise LabNotFoundError("Lab objective not found.")

    registered = validator_registry.get(
        objective.validator_id,
        objective.validator_version,
    )
    if objective.validator_id != "session_flag":
        raise ValueError("Objective is not a server-side challenge flag.")

    context = dict(objective.validator_config)
    context.update(
        {
            "session_id": session_id,
            "submitted_flag": submitted_flag,
        }
    )
    result = registered.implementation(context)

    progress = (
        db.query(LabObjectiveProgress)
        .filter(
            LabObjectiveProgress.session_id == session_id,
            LabObjectiveProgress.objective_id == objective.id,
            LabObjectiveProgress.attempt == 1,
        )
        .first()
    )
    if progress is None:
        progress = LabObjectiveProgress(
            session_id=session_id,
            objective_id=objective.id,
            attempt=1,
            lifecycle_status=result.status,
            validated_at=datetime.now(timezone.utc),
            score=objective.points if result.status == "pass" else 0,
            validator_result={
                "status": result.status,
                "reason_code": result.reason_code,
                "rubric_version": result.rubric_version,
            },
        )
        db.add(progress)
    else:
        progress.lifecycle_status = result.status
        progress.validated_at = datetime.now(timezone.utc)
        progress.score = objective.points if result.status == "pass" else 0
        progress.validator_result = {
            "status": result.status,
            "reason_code": result.reason_code,
            "rubric_version": result.rubric_version,
        }
        progress.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(progress)
    return progress


def list_lab_sessions(db: Session, user_id: int) -> list[LabSession]:
    return (
        db.query(LabSession)
        .filter(LabSession.user_id == user_id)
        .order_by(LabSession.started_at.desc(), LabSession.id.desc())
        .all()
    )


def get_session_assessment(
    db: Session,
    user_id: int,
    session_id: int,
    administrator: bool = False,
) -> dict:
    query = db.query(LabSession).filter(LabSession.id == session_id)
    if not administrator:
        query = query.filter(LabSession.user_id == user_id)
    session = query.first()
    if session is None:
        raise LabSessionNotFoundError("Lab session not found.")

    progress_rows = (
        db.query(LabObjectiveProgress)
        .filter(LabObjectiveProgress.session_id == session_id)
        .all()
    )
    findings = (
        db.query(LabFinding)
        .filter(LabFinding.session_id == session_id)
        .all()
    )
    evidence = (
        db.query(LabEvidence)
        .filter(LabEvidence.session_id == session_id)
        .all()
    )

    objectives: list[dict] = []
    if session.release is not None:
        objective_rows = (
            db.query(LabObjective)
            .filter(LabObjective.release_id == session.release_id)
            .order_by(LabObjective.id.asc())
            .all()
        )
        progress_by_objective = {
            row.objective_id: row for row in progress_rows
        }
        for objective in objective_rows:
            progress = progress_by_objective.get(objective.id)
            if objective.visibility != "visible":
                continue
            objectives.append(
                {
                    "objective_id": objective.objective_key,
                    "title": objective.title,
                    "points": objective.points,
                    "status": progress.lifecycle_status if progress else "pending",
                    "score": progress.score if progress else 0,
                }
            )

    total_possible = sum(int(item["points"]) for item in objectives)
    objective_scores = sum(int(item["score"]) for item in objectives)
    completed_objectives = sum(
        1 for item in objectives if item["status"] == "pass"
    )
    completed = (
        session.status == "completed"
        or (
            bool(objectives)
            and completed_objectives >= len(objectives)
        )
    )
    return {
        "session_id": session.id,
        "lab_id": session.lab_id,
        "release_id": session.release_id,
        "session_status": session.status,
        "completed": completed,
        "started_at": session.started_at,
        "completed_at": session.completed_at,
        "objectives": objectives,
        "completed_objectives": completed_objectives,
        "total_objectives": len(objectives),
        "earned_score": objective_scores,
        "total_score": total_possible,
        "finding_count": len(findings),
        "evidence_count": len(evidence),
    }
