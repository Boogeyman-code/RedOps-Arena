import copy
import hashlib
import shutil
import sqlite3
import tempfile
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy.exc import IntegrityError

from backend.config import settings
from backend.models.lab import (
    Lab,
    LabEnvironment,
    LabEvidence,
    LabFinding,
    LabHint,
    LabObjective,
    LabOperation,
    LabRelease,
    LabSession,
    LabTargetSpec,
)
from backend.lab_engine.services.lab_service import (
    archive_release,
    create_draft_release,
    import_manifest,
    import_phase5_catalog,
    learner_visible_release,
    publish_release,
)
from backend.lab_engine.validator_registry import validator_registry
from backend.models.user import User


def valid_manifest(slug="phase1-test") -> dict:
    digest = "sha256:" + ("a" * 64)
    return {
        "manifest_schema_version": "1",
        "lab": {
            "slug": slug,
            "title": "Phase 1 Test Lab",
            "description": "A strictly validated test lab manifest.",
        },
        "release_version": "1.0.0",
        "experience_mode": "individual",
        "public_access": "authenticated",
        "targets": [
            {
                "service_key": "web",
                "image_reference": f"redops.local/redops-labs/web:1@{digest}",
                "image_digest": digest,
                "internal_ports": [8080],
                "health_check": {
                    "protocol": "http",
                    "path": "/health",
                    "port": 8080,
                    "interval_seconds": 10,
                    "timeout_seconds": 2,
                    "failures_before_unhealthy": 3,
                },
                "startup_order": 0,
            }
        ],
        "scope_entries": [
            {
                "service_key": "web",
                "host_alias": "lab.test",
                "ports": [8080],
                "allowed_paths": ["/", "/login"],
            }
        ],
        "registered_validators": [
            {"validator_id": "harmless_marker", "validator_version": "1"}
        ],
        "objectives": [
            {
                "objective_id": "visible_check",
                "title": "Visible security check",
                "description": "Demonstrate the harmless server-side marker.",
                "visibility": "visible",
                "validator_id": "harmless_marker",
                "validator_version": "1",
                "validator_config": {"marker": "pass"},
                "points": 100,
            },
            {
                "objective_id": "hidden_check",
                "title": "Hidden security check",
                "description": "Demonstrate that hidden content stays private.",
                "visibility": "hidden",
                "validator_id": "harmless_marker",
                "validator_version": "1",
                "validator_config": {"marker": "pass"},
                "points": 200,
            },
        ],
        "hints": [
            {
                "hint_id": "visible_hint",
                "objective_id": "visible_check",
                "tier": 1,
                "text": "Inspect the visible login path.",
                "cost_points": 10,
            }
        ],
        "resource_limits": {
            "cpu_millis": 1000,
            "memory_mb": 1024,
            "storage_mb": 1024,
            "pids": 128,
            "container_count": 1,
            "egress_allowed": False,
        },
        "session_lease": {
            "duration_minutes": 60,
            "max_extensions": 2,
            "extension_minutes": 30,
        },
    }


def create_lab(db, slug="phase1-test"):
    lab = Lab(
        slug=slug,
        title="Phase 1 Test Lab",
        description="A strictly validated test lab.",
        status="draft",
    )
    db.add(lab)
    db.commit()
    db.refresh(lab)
    return lab


def test_manifest_accepts_valid_release_and_computes_digest(db_session):
    lab = create_lab(db_session)
    release = create_draft_release(db_session, lab.id, valid_manifest(lab.slug))

    assert release.lifecycle_status == "draft"
    assert len(release.manifest_digest) == 64
    assert release.targets[0].internal_port == 8080
    assert {objective.visibility for objective in release.objectives} == {"visible", "hidden"}


def test_import_manifest_creates_lab_and_release_transactionally(db_session):
    manifest = valid_manifest("imported-lab")

    release = import_manifest(db_session, manifest)

    lab = db_session.query(Lab).filter(Lab.slug == "imported-lab").first()
    assert lab is not None
    assert lab.status == "draft"
    assert release.lab_id == lab.id
    assert release.lifecycle_status == "draft"
    assert len(release.targets) == 1
    assert len(release.objectives) == 2
    assert len(release.hints) == 1


def test_import_manifest_is_idempotent_for_the_same_digest(db_session):
    manifest = valid_manifest("idempotent-import")

    first = import_manifest(db_session, manifest)
    second = import_manifest(db_session, manifest)

    assert second.id == first.id
    assert db_session.query(LabRelease).filter(LabRelease.lab_id == first.lab_id).count() == 1


def test_import_manifest_rejects_conflicting_version_without_partial_lab(db_session):
    manifest = valid_manifest("conflict-import")
    manifest["release_version"] = "1.0.0"
    import_manifest(db_session, manifest)

    conflicting = copy.deepcopy(manifest)
    conflicting["lab"]["title"] = "Different title"

    with pytest.raises(ValueError, match="lab and version already exists"):
        import_manifest(db_session, conflicting)

    assert db_session.query(Lab).filter(Lab.slug == "conflict-import").count() == 1
    assert db_session.query(LabRelease).count() == 1


def test_phase5_catalog_imports_all_five_manifests(db_session):
    releases = import_phase5_catalog(db_session)

    assert len(releases) == 5
    assert len({release.lab.slug for release in releases}) == 5
    assert all(release.lifecycle_status == "draft" for release in releases)


@pytest.mark.parametrize(
    "mutation",
    [
        lambda data: data.update({"unknown_top_level": True}),
        lambda data: data["targets"][0].update({"public_port": 8080}),
        lambda data: data["targets"][0].update({"internal_ports": [0]}),
        lambda data: data["resource_limits"].update({"cpu_millis": 50}),
        lambda data: data["scope_entries"][0].update({"allowed_paths": ["../../etc"]}),
        lambda data: data["scope_entries"][0].update({"ports": [9999]}),
    ],
)
def test_manifest_rejects_unknown_and_malformed_fields(db_session, mutation):
    lab = create_lab(db_session)
    data = valid_manifest(lab.slug)
    mutation(data)
    with pytest.raises(ValueError):
        create_draft_release(db_session, lab.id, data)


def test_duplicate_targets_objectives_and_scopes_are_rejected(db_session):
    lab = create_lab(db_session)

    target_duplicate = valid_manifest(lab.slug)
    target_duplicate["targets"].append(copy.deepcopy(target_duplicate["targets"][0]))
    with pytest.raises(ValueError, match="Duplicate target"):
        create_draft_release(db_session, lab.id, target_duplicate)

    objective_duplicate = valid_manifest(lab.slug)
    objective_duplicate["objectives"].append(copy.deepcopy(objective_duplicate["objectives"][0]))
    with pytest.raises(ValueError, match="Duplicate objective"):
        create_draft_release(db_session, lab.id, objective_duplicate)

    scope_duplicate = valid_manifest(lab.slug)
    scope_duplicate["scope_entries"].append(copy.deepcopy(scope_duplicate["scope_entries"][0]))
    with pytest.raises(ValueError):
        create_draft_release(db_session, lab.id, scope_duplicate)


def test_unapproved_image_unknown_validator_and_typed_config_are_rejected(db_session):
    lab = create_lab(db_session)

    manifest = valid_manifest(lab.slug)
    manifest["targets"][0]["image_reference"] = "docker.io/library/nginx:latest"
    manifest["targets"][0]["image_digest"] = "sha256:" + ("b" * 64)
    with pytest.raises(ValueError):
        create_draft_release(db_session, lab.id, manifest)

    manifest = valid_manifest(lab.slug)
    manifest["objectives"][0]["validator_id"] = "unknown_validator"
    with pytest.raises(ValueError):
        create_draft_release(db_session, lab.id, manifest)

    manifest = valid_manifest(lab.slug)
    manifest["objectives"][0]["validator_config"] = {"marker": "pass", "unknown": True}
    with pytest.raises(ValueError):
        create_draft_release(db_session, lab.id, manifest)


def test_published_release_is_immutable_and_hidden_objective_is_not_learner_visible(db_session):
    lab = create_lab(db_session)
    release = create_draft_release(db_session, lab.id, valid_manifest(lab.slug))
    release = publish_release(db_session, release.id)

    with pytest.raises(ValueError, match="immutable"):
        release.manifest_snapshot = "{}"
    with pytest.raises(ValueError, match="immutable"):
        release.release_version = "2.0.0"

    learner = learner_visible_release(release)
    objective_ids = {objective["objective_id"] for objective in learner["objectives"]}
    assert "visible_check" in objective_ids
    assert "hidden_check" not in objective_ids
    assert "hidden_check" not in learner
    assert "validator_id" not in learner

    archived = archive_release(db_session, release.id)
    assert archived.lifecycle_status == "archived"


def test_model_relationships_constraints_and_historical_session_compatibility(db_session):
    user = User(
        username="phase1_user",
        email="phase1@example.com",
        password_hash="test-only-placeholder",
    )
    lab = create_lab(db_session)
    db_session.add(user)
    db_session.commit()

    historical = LabSession(
        user_id=user.id,
        lab_id=lab.id,
        status="completed",
        release_id=None,
    )
    db_session.add(historical)
    db_session.commit()

    assert historical.release_id is None
    assert historical.release is None

    release = create_draft_release(db_session, lab.id, valid_manifest(lab.slug))
    release_session = LabSession(
        user_id=user.id,
        lab_id=lab.id,
        status="active",
        release_id=release.id,
    )
    db_session.add(release_session)
    db_session.commit()

    environment = LabEnvironment(
        session_id=release_session.id,
        lifecycle_status="not_created",
    )
    operation = LabOperation(
        session_id=release_session.id,
        environment_id=None,
        operation_type="provision",
        lifecycle_status="pending",
        idempotency_key="phase1-operation-1",
    )
    db_session.add_all([environment, operation])
    db_session.commit()

    evidence = LabEvidence(
        session_id=release_session.id,
        evidence_type="text",
        private_storage_key="private/evidence/phase1/1.txt",
        sha256_digest="0" * 64,
        byte_size=100,
        content_type="text/plain",
    )
    db_session.add(evidence)
    db_session.commit()
    assert evidence.private_storage_key.startswith("private/")

    with pytest.raises(IntegrityError):
        db_session.add(
            LabOperation(
                session_id=release_session.id,
                operation_type="provision",
                lifecycle_status="pending",
                idempotency_key="phase1-operation-1",
            )
        )
        db_session.commit()
    db_session.rollback()


def test_validator_registry_register_and_reject_unknown():
    assert validator_registry.get("harmless_marker", "1").implementation({"marker": "pass"}).status == "pass"
    with pytest.raises(KeyError, match="Unknown validator"):
        validator_registry.get("not_registered", "1")


def test_phase1_migration_preserves_disposable_copy_rows():
    project_root = Path(__file__).resolve().parents[1]
    original_database = project_root / "database" / "redops.db"

    with tempfile.TemporaryDirectory() as temporary_directory:
        copy_database = Path(temporary_directory) / "migration-test.db"
        shutil.copy2(original_database, copy_database)
        original_before_hash = hashlib.sha256(original_database.read_bytes()).hexdigest()

        connection = sqlite3.connect(copy_database)
        before = {}
        for table in ("users", "labs", "lab_sessions", "lab_submissions"):
            try:
                before[table] = connection.execute(
                    f'Select * From "{table}" Order By id'
                ).fetchall()
            except sqlite3.OperationalError:
                before[table] = []
        connection.close()

        old_database_url = settings.database_url
        settings.database_url = f"sqlite:///{copy_database.as_posix()}"
        try:
            config = Config(str(project_root / "alembic.ini"))
            command.upgrade(config, "head")
        finally:
            settings.database_url = old_database_url

        connection = sqlite3.connect(copy_database)
        after = {
            table: connection.execute(f'Select * From "{table}" Order By id').fetchall()
            for table in ("users", "labs", "lab_sessions", "lab_submissions")
            if table in {
                row[0] for row in connection.execute(
                    "Select name From sqlite_master Where type='table'"
                ).fetchall()
            }
        }
        foreign_key_violations = connection.execute("PRAGMA foreign_key_check").fetchall()
        release_columns = {
            row[1] for row in connection.execute("PRAGMA table_info(lab_sessions)").fetchall()
        }
        connection.close()

        assert after["users"] == before["users"]
        assert after["labs"] == before["labs"]
        assert after["lab_submissions"] == before["lab_submissions"]
        for before_row, after_row in zip(before["lab_sessions"], after["lab_sessions"]):
            assert before_row == after_row[:len(before_row)]
        assert "release_id" in release_columns
        assert foreign_key_violations == []
        assert hashlib.sha256(original_database.read_bytes()).hexdigest() == original_before_hash
