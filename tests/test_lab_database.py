
from sqlalchemy.orm import Session

from backend.models.user import User
from backend.models.lab import Lab, LabSession, LabSubmission


def test_lab_database_workflow(db_session: Session):

    db = db_session

    # Create a temporary test user.
    user = User(
        username="testuser_database",
        email="test_database@example.com",
        password_hash="test-only-placeholder",
        role="student"
    )

    db.add(user)
    db.flush()

    # Create a test lab.
    lab = Lab(
        slug="test-sqli-database",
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
    assert db.query(User).filter_by(id=user.id).first() is not None
    assert db.query(Lab).filter_by(id=lab.id).first() is not None
    assert db.query(LabSession).filter_by(id=session.id).first() is not None
    assert db.query(LabSubmission).filter_by(id=submission.id).first() is not None

    print("Lab database workflow successful!")
