
from fastapi import APIRouter, Depends, HTTPException, status
from fastapi import Request
from fastapi.responses import FileResponse, Response
from pathlib import Path
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError

from backend.database import get_db
from backend.lab_engine.services import lab_service

from backend.api.schemas import (
    LabCreate,
    LabResponse,
    LabStatusUpdate,
    ManifestImportRequest,
    LabReleaseResponse,
    LabSessionResponse,
    LabSubmissionCreate,
    LabSubmissionResponse,
    LifecycleOperationRequest,
    LeaseExtensionRequest,
    LifecycleResponse,
    ResourceUsageResponse,
    LabFindingCreate,
    LabFindingResponse,
    LabEvidenceCreate,
    LabEvidenceResponse,
    LabChallengeSubmit,
)
from backend.models.user import User
from backend.security import get_current_user, require_admin, require_csrf

from backend.lab_engine.services.exceptions import (
    LabNotFoundError,
    UserNotFoundError,
    LabNotPublishedError,
    LabSessionNotFoundError,
    LabSessionNotActiveError
)
from backend.lab_engine.services.exceptions import (
    LifecycleIdempotencyConflict,
    LifecycleLeaseError,
    LifecycleStateError,
    RuntimeProviderError,
    RuntimeProviderTimeoutError,
)
from backend.lab_engine.services.lifecycle_service import (
    LifecycleService,
    ReconciliationService,
)
from backend.models.lab import (
    Lab,
    LabEnvironment,
    LabSession,
    LabOperation,
    LabFinding,
    LabEvidence,
    LabRelease,
)


# ==========================================
# LAB API ROUTER
# ==========================================

router = APIRouter(
    prefix="/api/labs",
    tags=["Labs"]
)


# ==========================================
# CUSTOM ERROR HANDLER
# ==========================================

def handle_lab_error(error: Exception):

    if isinstance(
        error,
        (
            LabNotFoundError,
            UserNotFoundError,
            LabSessionNotFoundError
        )
    ):
        error_status = status.HTTP_404_NOT_FOUND

    elif isinstance(
        error,
        (
            LabNotPublishedError,
            LabSessionNotActiveError
        )
    ):
        error_status = status.HTTP_409_CONFLICT

    else:
        error_status = status.HTTP_500_INTERNAL_SERVER_ERROR

    return HTTPException(
        status_code=error_status,
        detail=str(error)
    )


# ==========================================
# LAB RELEASE ADMINISTRATION
# ==========================================

@router.post(
    "/releases/import",
    response_model=LabReleaseResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_csrf), Depends(require_admin)],
)
def import_lab_manifest(
    request: ManifestImportRequest,
    db: Session = Depends(get_db),
):
    try:
        return lab_service.import_manifest(db, request.manifest)
    except LabNotFoundError as error:
        raise handle_lab_error(error)
    except ValueError as error:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(error))
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A conflicting lab release already exists.",
        )


@router.post(
    "/releases/import/catalogue",
    response_model=list[LabReleaseResponse],
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_csrf), Depends(require_admin)],
)
def import_phase5_catalogue(db: Session = Depends(get_db)):
    try:
        return lab_service.import_phase5_catalog(db)
    except (ValueError, LabNotFoundError) as error:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(error),
        )


@router.get(
    "/releases",
    response_model=list[LabReleaseResponse],
)
def list_lab_releases(
    lifecycle_status: str = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if current_user.role == "admin":
        releases = lab_service.list_releases(
            db,
            lifecycle_status=lifecycle_status,
        )
    else:
        releases = lab_service.list_releases(
            db,
            lifecycle_status="published",
        )
    return releases


@router.get(
    "/releases/{release_id}",
)
def get_lab_release(
    release_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        release = lab_service.get_release(db, release_id)
    except LabNotFoundError as error:
        raise handle_lab_error(error)

    if current_user.role != "admin" and release.lifecycle_status != "published":
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Lab release not found.")
    if current_user.role == "admin":
        return LabReleaseResponse.model_validate(release)
    return lab_service.learner_visible_release(release)


@router.post(
    "/releases/{release_id}/publish",
    response_model=LabReleaseResponse,
    dependencies=[Depends(require_csrf), Depends(require_admin)],
)
def publish_lab_release(
    release_id: int,
    db: Session = Depends(get_db),
):
    try:
        return lab_service.publish_release(db, release_id)
    except LabNotFoundError as error:
        raise handle_lab_error(error)
    except ValueError as error:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(error))


@router.post(
    "/releases/{release_id}/archive",
    response_model=LabReleaseResponse,
    dependencies=[Depends(require_csrf), Depends(require_admin)],
)
def archive_lab_release(
    release_id: int,
    db: Session = Depends(get_db),
):
    try:
        return lab_service.archive_release(db, release_id)
    except LabNotFoundError as error:
        raise handle_lab_error(error)
    except ValueError as error:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(error))


# ==========================================
# CREATE NEW LAB
# ==========================================

@router.post(
    "/",
    response_model=LabResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_csrf), Depends(require_admin)],
)
def create_new_lab(
    lab_data: LabCreate,
    db: Session = Depends(get_db)
):

    try:
        lab = lab_service.create_lab(
            db=db,
            slug=lab_data.slug,
            title=lab_data.title,
            description=lab_data.description,
            category=lab_data.category,
            difficulty=lab_data.difficulty
        )

        return lab

    except IntegrityError:
        db.rollback()

        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A lab with this slug already exists."
        )

    except Exception:
        db.rollback()

        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to create the lab. Please try again."
        )


# ==========================================
# LIST ALL LABS
# ==========================================

@router.get(
    "/",
    response_model=list[LabResponse]
)
def get_all_labs(
    status_filter: str = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    if current_user.role != "admin":
        status_filter = "published"

    return lab_service.list_labs(
        db=db,
        status=status_filter
    )


@router.get("/sessions")
def list_sessions(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    sessions = lab_service.list_lab_sessions(db, current_user.id)
    return [
        {
            "id": session.id,
            "lab_id": session.lab_id,
            "release_id": session.release_id,
            "status": session.status,
            "started_at": session.started_at,
            "completed_at": session.completed_at,
        }
        for session in sessions
    ]


# ==========================================
# GET LAB DETAILS
# ==========================================

@router.get(
    "/{lab_id}",
    response_model=LabResponse
)
def get_lab_details(
    lab_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):

    from backend.models.lab import Lab

    lab = db.get(Lab, lab_id)

    if lab is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Lab not found."
        )

    if lab.status != "published" and current_user.role != "admin":
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Lab not found."
        )

    return lab


# ==========================================
# UPDATE LAB STATUS
# ==========================================

@router.patch(
    "/{lab_id}/status",
    response_model=LabResponse,
    dependencies=[Depends(require_csrf), Depends(require_admin)],
)
def update_lab_status(
    lab_id: int,
    status_data: LabStatusUpdate,
    db: Session = Depends(get_db)
):

    from backend.models.lab import Lab

    lab = db.get(Lab, lab_id)

    if lab is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Lab not found."
        )

    lab.status = status_data.status

    try:
        db.commit()
        db.refresh(lab)

        return lab

    except Exception:
        db.rollback()

        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Unable to update lab status."
        )


# ==========================================
# START STUDENT LAB SESSION
# ==========================================

@router.post(
    "/{lab_id}/start",
    response_model=LabSessionResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_csrf)],
)
def start_student_lab(
    lab_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):

    try:
        session = lab_service.start_lab_session(
            db=db,
            user_id=current_user.id,
            lab_id=lab_id
        )

        return session

    except (
        LabNotFoundError,
        UserNotFoundError,
        LabNotPublishedError
    ) as error:

        raise handle_lab_error(error)


# ==========================================
# SUBMIT STUDENT ANSWER
# ==========================================

@router.post(
    "/sessions/{session_id}/submit",
    response_model=LabSubmissionResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_csrf)],
)
def submit_student_answer(
    session_id: int,
    submission_data: LabSubmissionCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):

    try:
        submission = lab_service.submit_lab_answer(
            db=db,
            user_id=current_user.id,
            session_id=session_id,
            content=submission_data.content,
            evidence=submission_data.evidence
        )

        return submission

    except (
        LabSessionNotFoundError,
        LabSessionNotActiveError
    ) as error:

        raise handle_lab_error(error)


# ==========================================
# COMPLETE STUDENT LAB SESSION
# ==========================================

@router.post(
    "/sessions/{session_id}/complete",
    response_model=LabSessionResponse,
    dependencies=[Depends(require_csrf)],
)
def complete_student_lab(
    session_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
):

    try:
        session = lab_service.complete_lab_session(
            db=db,
            user_id=current_user.id,
            session_id=session_id
        )

        return session

    except (
        LabSessionNotFoundError,
        LabSessionNotActiveError
    ) as error:

        raise handle_lab_error(error)


def lifecycle_error(error: Exception) -> HTTPException:
    if isinstance(error, (LabSessionNotFoundError, LabNotFoundError)):
        return HTTPException(status_code=404, detail=str(error))
    if isinstance(error, LifecycleLeaseError):
        return HTTPException(status_code=422, detail=str(error))
    if isinstance(error, LifecycleIdempotencyConflict):
        return HTTPException(status_code=409, detail="Idempotency key conflicts with another operation.")
    if isinstance(error, RuntimeProviderTimeoutError):
        return HTTPException(status_code=504, detail={"safe_error_code": str(error)[:64]})
    if isinstance(error, LifecycleStateError):
        return HTTPException(status_code=409, detail=str(error))
    if isinstance(error, RuntimeProviderError):
        return HTTPException(status_code=502, detail={"safe_error_code": str(error)[:64]})
    return HTTPException(status_code=500, detail="Lifecycle operation failed.")


def lifecycle_response(result, fake_target: bool) -> LifecycleResponse:
    return LifecycleResponse(
        session_id=result.session_id,
        environment_status=result.environment_status,
        operation_status=result.operation_status,
        lease_expires_at=result.lease_expires_at,
        fake_target=fake_target,
    )


@router.post(
    "/{lab_id}/releases/{release_id}/start",
    response_model=LifecycleResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_csrf)],
)
def start_released_lab(
    request: Request,
    lab_id: int,
    release_id: int,
    operation: LifecycleOperationRequest = LifecycleOperationRequest(),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        service = LifecycleService(db, request.app.state.runtime_provider)
        result = service.start(
            user_id=current_user.id,
            lab_id=lab_id,
            release_id=release_id,
            idempotency_key=operation.idempotency_key,
            administrator=current_user.role == "admin",
        )
        return lifecycle_response(
            result,
            fake_target=request.app.state.runtime_provider.__class__.__name__ == "FakeRuntimeProvider",
        )
    except Exception as error:
        raise lifecycle_error(error)


@router.get("/sessions/{session_id}/lifecycle")
def get_lab_lifecycle(
    request: Request,
    session_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        session = db.get(LabSession, session_id)
        if session is None:
            raise LabSessionNotFoundError("Lab session not found.")
        if current_user.role != "admin" and session.user_id != current_user.id:
            raise LabSessionNotFoundError("Lab session not found.")
        environment = session.environment
        if environment is None:
            return {
                "session_id": session.id,
                "environment_status": "not_created",
                "operation_status": "pending",
                "lease_expires_at": None,
                "fake_target": request.app.state.runtime_provider.__class__.__name__ == "FakeRuntimeProvider",
            }
        latest = (
            db.query(LabOperation)
            .filter_by(session_id=session.id)
            .order_by(LabOperation.id.desc())
            .first()
        )
        return {
            "session_id": session.id,
            "environment_status": environment.lifecycle_status,
            "operation_status": latest.lifecycle_status if latest else "pending",
            "lease_expires_at": environment.lease_expires_at,
            "fake_target": request.app.state.runtime_provider.__class__.__name__ == "FakeRuntimeProvider",
        }
    except Exception as error:
        raise lifecycle_error(error)


@router.post(
    "/sessions/{session_id}/lifecycle/health",
    dependencies=[Depends(require_csrf)],
)
def lifecycle_health(
    request: Request,
    session_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        service = LifecycleService(db, request.app.state.runtime_provider)
        result = service.health_check(
            current_user.id,
            session_id,
            administrator=current_user.role == "admin",
        )
        return {
            "healthy": result.healthy,
            "status": result.status,
            "detail_code": result.detail_code,
        }
    except Exception as error:
        raise lifecycle_error(error)


@router.get(
    "/sessions/{session_id}/lifecycle/resources",
    response_model=ResourceUsageResponse,
)
def lifecycle_resources(
    request: Request,
    session_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        service = LifecycleService(db, request.app.state.runtime_provider)
        result = service.inspect_resource_usage(
            current_user.id,
            session_id,
            administrator=current_user.role == "admin",
        )
        return ResourceUsageResponse(
            provider_id=result.provider_id,
            cpu_percent=result.cpu_percent,
            memory_usage_bytes=result.memory_usage_bytes,
            memory_limit_bytes=result.memory_limit_bytes,
            pids=result.pids,
            status=result.status,
        )
    except Exception as error:
        raise lifecycle_error(error)


@router.post(
    "/sessions/{session_id}/lifecycle/stop",
    response_model=LifecycleResponse,
    dependencies=[Depends(require_csrf)],
)
def lifecycle_stop(
    request: Request,
    session_id: int,
    operation: LifecycleOperationRequest = LifecycleOperationRequest(),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        service = LifecycleService(db, request.app.state.runtime_provider)
        return lifecycle_response(
            service.stop(
                current_user.id,
                session_id,
                idempotency_key=operation.idempotency_key,
                administrator=current_user.role == "admin",
            ),
            fake_target=request.app.state.runtime_provider.__class__.__name__ == "FakeRuntimeProvider",
        )
    except Exception as error:
        raise lifecycle_error(error)


@router.post(
    "/sessions/{session_id}/lifecycle/reset",
    response_model=LifecycleResponse,
    dependencies=[Depends(require_csrf)],
)
def lifecycle_reset(
    request: Request,
    session_id: int,
    operation: LifecycleOperationRequest = LifecycleOperationRequest(),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        service = LifecycleService(db, request.app.state.runtime_provider)
        return lifecycle_response(
            service.reset(
                current_user.id,
                session_id,
                idempotency_key=operation.idempotency_key,
                administrator=current_user.role == "admin",
            ),
            fake_target=request.app.state.runtime_provider.__class__.__name__ == "FakeRuntimeProvider",
        )
    except Exception as error:
        raise lifecycle_error(error)


@router.post(
    "/sessions/{session_id}/lifecycle/destroy",
    response_model=LifecycleResponse,
    dependencies=[Depends(require_csrf)],
)
def lifecycle_destroy(
    request: Request,
    session_id: int,
    operation: LifecycleOperationRequest = LifecycleOperationRequest(),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        service = LifecycleService(db, request.app.state.runtime_provider)
        return lifecycle_response(
            service.destroy(
                current_user.id,
                session_id,
                idempotency_key=operation.idempotency_key,
                administrator=current_user.role == "admin",
            ),
            fake_target=request.app.state.runtime_provider.__class__.__name__ == "FakeRuntimeProvider",
        )
    except Exception as error:
        raise lifecycle_error(error)


@router.post(
    "/sessions/{session_id}/lifecycle/expire",
    response_model=LifecycleResponse,
    dependencies=[Depends(require_csrf)],
)
def lifecycle_expire(
    request: Request,
    session_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        service = LifecycleService(db, request.app.state.runtime_provider)
        return lifecycle_response(
            service.expire(
                current_user.id,
                session_id,
                administrator=current_user.role == "admin",
            ),
            fake_target=request.app.state.runtime_provider.__class__.__name__ == "FakeRuntimeProvider",
        )
    except Exception as error:
        raise lifecycle_error(error)


@router.post(
    "/sessions/{session_id}/lifecycle/extend",
    response_model=LifecycleResponse,
    dependencies=[Depends(require_csrf)],
)
def lifecycle_extend(
    request: Request,
    session_id: int,
    extension: LeaseExtensionRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        service = LifecycleService(db, request.app.state.runtime_provider)
        return lifecycle_response(
            service.extend_lease(
                current_user.id,
                session_id,
                extension.minutes,
                administrator=current_user.role == "admin",
            ),
            fake_target=request.app.state.runtime_provider.__class__.__name__ == "FakeRuntimeProvider",
        )
    except Exception as error:
        raise lifecycle_error(error)


@router.post(
    "/sessions/{session_id}/findings",
    response_model=LabFindingResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_csrf)],
)
def submit_finding(
    session_id: int,
    finding_data: LabFindingCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if current_user.role != "admin":
        session = db.get(LabSession, session_id)
        if session is None or session.user_id != current_user.id:
            raise HTTPException(status_code=404, detail="Lab session not found.")
    try:
        return lab_service.submit_lab_finding(
            db=db,
            user_id=current_user.id,
            session_id=session_id,
            title=finding_data.title,
            description=finding_data.description,
            severity=finding_data.severity,
            affected_asset=finding_data.affected_asset,
            impact=finding_data.impact,
            remediation=finding_data.remediation,
            reproduction_steps=finding_data.reproduction_steps,
            administrator=current_user.role == "admin",
        )
    except Exception as error:
        if isinstance(error, LabSessionNotFoundError):
            raise HTTPException(status_code=404, detail="Lab session not found.")
        raise HTTPException(status_code=500, detail="Unable to submit the lab finding.")


@router.get(
    "/sessions/{session_id}/findings",
    response_model=list[LabFindingResponse],
)
def list_findings(
    session_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    session = db.get(LabSession, session_id)
    if session is None:
        raise HTTPException(status_code=404, detail="Lab session not found.")
    if current_user.role != "admin" and session.user_id != current_user.id:
        raise HTTPException(status_code=404, detail="Lab session not found.")
    return (
        db.query(LabFinding)
        .filter(LabFinding.session_id == session_id)
        .order_by(LabFinding.id.asc())
        .all()
    )


@router.post(
    "/sessions/{session_id}/evidence",
    response_model=LabEvidenceResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_csrf)],
)
def submit_evidence(
    session_id: int,
    evidence_data: LabEvidenceCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if current_user.role != "admin":
        session = db.get(LabSession, session_id)
        if session is None or session.user_id != current_user.id:
            raise HTTPException(status_code=404, detail="Lab session not found.")
    try:
        return lab_service.submit_lab_evidence(
            db=db,
            user_id=current_user.id,
            session_id=session_id,
            evidence_type=evidence_data.evidence_type,
            content=evidence_data.content,
            content_type=evidence_data.content_type,
            finding_id=evidence_data.finding_id,
            administrator=current_user.role == "admin",
        )
    except LabSessionNotFoundError:
        raise HTTPException(status_code=404, detail="Lab session or finding not found.")
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error))


@router.get(
    "/sessions/{session_id}/evidence",
    response_model=list[LabEvidenceResponse],
)
def list_evidence(
    session_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    session = db.get(LabSession, session_id)
    if session is None:
        raise HTTPException(status_code=404, detail="Lab session not found.")
    if current_user.role != "admin" and session.user_id != current_user.id:
        raise HTTPException(status_code=404, detail="Lab session not found.")
    return (
        db.query(LabEvidence)
        .filter(LabEvidence.session_id == session_id)
        .order_by(LabEvidence.id.asc())
        .all()
    )


@router.get("/sessions/{session_id}/assessment")
def get_assessment(
    session_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        return lab_service.get_session_assessment(
            db,
            current_user.id,
            session_id,
            administrator=current_user.role == "admin",
        )
    except LabSessionNotFoundError:
        raise HTTPException(status_code=404, detail="Lab session not found.")


@router.get("/sessions/{session_id}/evidence/{evidence_id}")
def get_evidence(
    session_id: int,
    evidence_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    session = db.get(LabSession, session_id)
    if session is None:
        raise HTTPException(status_code=404, detail="Lab session not found.")
    if current_user.role != "admin" and session.user_id != current_user.id:
        raise HTTPException(status_code=404, detail="Lab session not found.")
    evidence = db.get(LabEvidence, evidence_id)
    if evidence is None or evidence.session_id != session_id:
        raise HTTPException(status_code=404, detail="Lab evidence not found.")
    if evidence.evidence_type == "file":
        storage_path = lab_service.settings.evidence_dir / Path(
            *evidence.private_storage_key.split("/")
        )
        if not storage_path.is_file():
            raise HTTPException(status_code=404, detail="Lab evidence file not found.")
        return FileResponse(
            storage_path,
            media_type=evidence.content_type,
            filename=f"evidence-{evidence.id}.{storage_path.suffix.lstrip('.')}",
        )
    return {
        "id": evidence.id,
        "session_id": evidence.session_id,
        "finding_id": evidence.finding_id,
        "evidence_type": evidence.evidence_type,
        "sha256_digest": evidence.sha256_digest,
        "byte_size": evidence.byte_size,
        "content_type": evidence.content_type,
        "uploaded_at": evidence.uploaded_at,
        "content": evidence.content_text,
    }


@router.delete(
    "/sessions/{session_id}/evidence/{evidence_id}",
    dependencies=[Depends(require_csrf)],
)
def delete_evidence(
    session_id: int,
    evidence_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        lab_service.delete_lab_evidence(
            db,
            current_user.id,
            session_id,
            evidence_id,
            administrator=current_user.role == "admin",
        )
        return {"deleted": True, "evidence_id": evidence_id}
    except LabSessionNotFoundError:
        raise HTTPException(status_code=404, detail="Lab evidence not found.")


@router.post(
    "/sessions/{session_id}/objectives/{objective_id}/challenge",
    dependencies=[Depends(require_csrf)],
)
def submit_challenge(
    session_id: int,
    objective_id: str,
    challenge_data: LabChallengeSubmit,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if current_user.role != "admin":
        session = db.get(LabSession, session_id)
        if session is None or session.user_id != current_user.id:
            raise HTTPException(status_code=404, detail="Lab session not found.")
    try:
        progress = lab_service.submit_lab_challenge(
            db=db,
            user_id=current_user.id,
            session_id=session_id,
            objective_id=objective_id,
            submitted_flag=challenge_data.flag,
            administrator=current_user.role == "admin",
        )
    except LabSessionNotFoundError:
        raise HTTPException(status_code=404, detail="Lab session not found.")
    except LabNotFoundError:
        raise HTTPException(status_code=404, detail="Lab objective not found.")
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error))
    result = progress.validator_result or {}
    return {
        "objective_id": objective_id,
        "status": result.get("status", progress.lifecycle_status),
        "reason_code": result.get("reason_code"),
        "score": progress.score,
    }


@router.get(
    "/admin/metrics",
    dependencies=[Depends(require_admin)],
)
def admin_metrics(db: Session = Depends(get_db)):
    from backend.models.user import User
    return {
        "students": db.query(User).filter(User.role == "student").count(),
        "administrators": db.query(User).filter(User.role == "admin").count(),
        "labs": db.query(Lab).count(),
        "published_labs": db.query(Lab).filter(Lab.status == "published").count(),
        "published_releases": db.query(LabRelease).filter(
            LabRelease.lifecycle_status == "published"
        ).count(),
        "active_sessions": db.query(LabSession).filter(
            LabSession.status == "active"
        ).count(),
        "completed_sessions": db.query(LabSession).filter(
            LabSession.status == "completed"
        ).count(),
        "failed_environments": db.query(LabEnvironment).filter(
            LabEnvironment.lifecycle_status == "failed"
        ).count(),
        "findings": db.query(LabFinding).count(),
        "evidence": db.query(LabEvidence).count(),
    }


@router.get(
    "/admin/sessions",
    dependencies=[Depends(require_admin)],
)
def admin_sessions(db: Session = Depends(get_db)):
    sessions = db.query(LabSession).order_by(
        LabSession.started_at.desc(),
        LabSession.id.desc(),
    ).all()
    return [
        {
            "id": session.id,
            "user_id": session.user_id,
            "lab_id": session.lab_id,
            "release_id": session.release_id,
            "status": session.status,
            "started_at": session.started_at,
            "completed_at": session.completed_at,
        }
        for session in sessions
    ]


@router.post(
    "/admin/evidence/cleanup",
    dependencies=[Depends(require_csrf), Depends(require_admin)],
)
def cleanup_expired_evidence(db: Session = Depends(get_db)):
    return {
        "removed": lab_service.cleanup_expired_evidence(db),
    }


@router.post(
    "/lifecycle/reconcile",
    dependencies=[Depends(require_csrf), Depends(require_admin)],
)
def reconcile_lifecycle(
    request: Request,
    db: Session = Depends(get_db),
):
    service = ReconciliationService(db, request.app.state.runtime_provider)
    return service.reconcile()
