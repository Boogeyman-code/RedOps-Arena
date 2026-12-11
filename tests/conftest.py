
import pytest

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from fastapi.testclient import TestClient

from backend.database import Base, get_db
from backend.app import app

# Import models so SQLAlchemy registers all database tables.
from backend.models import AuthSession, User, Lab, LabSession, LabSubmission


# ==========================================
# TEST DATABASE ENGINE
# ==========================================

@pytest.fixture
def test_engine():

    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool
    )

    Base.metadata.create_all(bind=engine)

    yield engine

    Base.metadata.drop_all(bind=engine)
    engine.dispose()


# ==========================================
# TEST DATABASE SESSION
# ==========================================

@pytest.fixture
def db_session(test_engine):

    TestingSessionLocal = sessionmaker(
        autocommit=False,
        autoflush=False,
        bind=test_engine
    )

    db = TestingSessionLocal()

    try:
        yield db
    finally:
        db.close()


# ==========================================
# FASTAPI TEST CLIENT
# ==========================================

@pytest.fixture
def client(test_engine):

    TestingSessionLocal = sessionmaker(
        autocommit=False,
        autoflush=False,
        bind=test_engine
    )

    def override_get_db():

        db = TestingSessionLocal()

        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db

    try:
        with TestClient(app) as test_client:
            yield test_client
    finally:
        app.dependency_overrides.pop(get_db, None)
