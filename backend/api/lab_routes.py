
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError

from backend.database import get_db
from backend.lab_engine.services import lab_service

from backend.api.schemas import (
    LabCreate,
    LabResponse,
    LabStatusUpdate,
    LabSessionResponse,
    LabSubmissionCreate,
    LabSubmissionResponse
)

from backend.lab_engine.services.exceptions import (
    LabNotFoundError,
    UserNotFoundError,
    LabNotPublishedError,
    LabSessionNotFoundError,
    LabSessionNotActiveError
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
# CREATE NEW LAB
# ==========================================

@router.post(
    "/",
    response_model=LabResponse,
    status_code=status.HTTP_201_CREATED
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
    db: Session = Depends(get_db)
):

    return lab_service.list_labs(
        db=db,
        status=status_filter
    )


# ==========================================
# GET LAB DETAILS
# ==========================================

@router.get(
    "/{lab_id}",
    response_model=LabResponse
)
def get_lab_details(
    lab_id: int,
    db: Session = Depends(get_db)
):

    from backend.models.lab import Lab

    lab = db.get(Lab, lab_id)

    if lab is None:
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
    response_model=LabResponse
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
    status_code=status.HTTP_201_CREATED
)
def start_student_lab(
    lab_id: int,
    user_id: int,
    db: Session = Depends(get_db)
):

    try:
        session = lab_service.start_lab_session(
            db=db,
            user_id=user_id,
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
    status_code=status.HTTP_201_CREATED
)
def submit_student_answer(
    session_id: int,
    user_id: int,
    submission_data: LabSubmissionCreate,
    db: Session = Depends(get_db)
):

    try:
        submission = lab_service.submit_lab_answer(
            db=db,
            user_id=user_id,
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
    response_model=LabSessionResponse
)
def complete_student_lab(
    session_id: int,
    user_id: int,
    db: Session = Depends(get_db)
):

    try:
        session = lab_service.complete_lab_session(
            db=db,
            user_id=user_id,
            session_id=session_id
        )

        return session

    except (
        LabSessionNotFoundError,
        LabSessionNotActiveError
    ) as error:

        raise handle_lab_error(error)
