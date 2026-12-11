
import pytest

from backend.models.user import User

from backend.lab_engine.services.lab_service import (
    create_lab,
    list_labs,
    start_lab_session,
    submit_lab_answer,
    complete_lab_session,
)


def test_lab_management_workflow(db_session):

    db = db_session

    # Create two temporary users.
    user = User(
        username="service_student",
        email="service_student@example.com",
        password_hash="test-only-placeholder"
    )

    other_user = User(
        username="service_other",
        email="service_other@example.com",
        password_hash="test-only-placeholder"
    )

    db.add_all([user, other_user])
    db.commit()
    db.refresh(user)
    db.refresh(other_user)

    # Create a lab using the service.
    lab = create_lab(
        db=db,
        slug="sqli-service-practice",
        title="SQL Injection Practice",
        description="Beginner Web VAPT training lab"
    )

    assert lab.status == "draft"

    # Verify lab listing.
    labs = list_labs(db)
    assert any(item.id == lab.id for item in labs)

    # Draft labs must not be startable.
    with pytest.raises(ValueError, match="not available"):
        start_lab_session(db, user.id, lab.id)

    # Publish the lab.
    lab.status = "published"
    db.commit()

    # Start a session.
    session = start_lab_session(
        db=db,
        user_id=user.id,
        lab_id=lab.id
    )

    assert session.status == "active"

    # Submit an answer.
    submission = submit_lab_answer(
        db=db,
        user_id=user.id,
        session_id=session.id,
        content="Test SQL injection answer",
        evidence="test-evidence.txt"
    )

    assert submission.session_id == session.id
    assert submission.content == "Test SQL injection answer"

    # Another user must not access this session.
    with pytest.raises(ValueError, match="session not found"):
        submit_lab_answer(
            db=db,
            user_id=other_user.id,
            session_id=session.id,
            content="Unauthorized submission"
        )

    # Complete the session.
    completed = complete_lab_session(
        db=db,
        user_id=user.id,
        session_id=session.id
    )

    assert completed.status == "completed"
    assert completed.completed_at is not None

    # Completed sessions must reject new submissions.
    with pytest.raises(ValueError, match="not active"):
        submit_lab_answer(
            db=db,
            user_id=user.id,
            session_id=session.id,
            content="Late submission"
        )

    print("All Lab Management Service checks passed!")
