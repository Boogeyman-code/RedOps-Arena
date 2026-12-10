
from uuid import uuid4

from sqlalchemy.orm import Session

from backend.database import SessionLocal
from backend.models.user import User
from backend.models.lab import Lab, LabSession, LabSubmission


def test_lab_database_workflow():
    db: Session = SessionLocal()

    user = None
    lab = None
    session = None
    submission = None

    try:
        # Create a temporary test user.
        unique_id = uuid4().hex[:8]

        user = User(
            username=f"testuser_{unique_id}",
            email=f"test_{unique_id}@example.com",
            password_hash="test-only-placeholder",
            role="student"
        )

        db.add(user)
        db.flush()

        # Create a test lab.
        lab = Lab(
            slug=f"test-sqli-{unique_id}",
            title="SQL Injection Practice",
            description="Temporary database workflow test.",
            category="Web VAPT",
            difficulty="beginner",
            status="draft"
        )

        db.add(lab)
        db.flush()

        # Start a lab session.
        session = LabSession(
            user_id=user.id,
            lab_id=lab.id,
            status="active"
        )

        db.add(session)
        db.flush()

        # Record a test submission.
        submission = LabSubmission(
            session_id=session.id,
            submission_type="answer",
            content="Test submission",
            is_correct=None,
            feedback="Database workflow test"
        )

        db.add(submission)
        db.commit()

        # Verify saved records.
        assert db.query(User).filter_by(id=user.id).first()
        assert db.query(Lab).filter_by(id=lab.id).first()
        assert db.query(LabSession).filter_by(id=session.id).first()
        assert db.query(LabSubmission).filter_by(id=submission.id).first()

        print("Lab database workflow successful!")

    finally:
        # Remove temporary test records in foreign-key order.
        if submission is not None:
            db.delete(submission)

        if session is not None:
            db.delete(session)

        if lab is not None:
            db.delete(lab)

        if user is not None:
            db.delete(user)

        db.commit()
        db.close()
