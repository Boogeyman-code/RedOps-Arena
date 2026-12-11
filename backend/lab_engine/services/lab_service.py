
from datetime import datetime,timezone

from sqlalchemy.orm import Session

from backend.models.user import User
from backend.models.lab import Lab, LabSession, LabSubmission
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
