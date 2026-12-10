
from sqlalchemy import (
    Column,
    Integer,
    String,
    Text,
    DateTime,
    Boolean,
    ForeignKey,
    text
)

from backend.database import Base


class Lab(Base):
    __tablename__ = "labs"

    id = Column(Integer, primary_key=True, index=True)

    slug = Column(String, unique=True, nullable=False, index=True)

    title = Column(String, nullable=False)

    description = Column(Text, nullable=False)

    category = Column(String, nullable=False, default="Web VAPT")

    difficulty = Column(String, nullable=False, default="beginner")

    status = Column(
        String,
        nullable=False,
        server_default=text("'draft'")
    )

    created_at = Column(
        DateTime,
        server_default=text("CURRENT_TIMESTAMP")
    )


class LabSession(Base):
    __tablename__ = "lab_sessions"

    id = Column(Integer, primary_key=True, index=True)

    user_id = Column(
        Integer,
        ForeignKey("users.id"),
        nullable=False,
        index=True
    )

    lab_id = Column(
        Integer,
        ForeignKey("labs.id"),
        nullable=False,
        index=True
    )

    status = Column(
        String,
        nullable=False,
        server_default=text("'active'")
    )

    started_at = Column(
        DateTime,
        server_default=text("CURRENT_TIMESTAMP")
    )

    completed_at = Column(DateTime, nullable=True)


class LabSubmission(Base):
    __tablename__ = "lab_submissions"

    id = Column(Integer, primary_key=True, index=True)

    session_id = Column(
        Integer,
        ForeignKey("lab_sessions.id"),
        nullable=False,
        index=True
    )

    submission_type = Column(
        String,
        nullable=False,
        default="answer"
    )

    content = Column(Text, nullable=False)

    evidence = Column(Text, nullable=True)

    is_correct = Column(Boolean, nullable=True)

    feedback = Column(Text, nullable=True)

    submitted_at = Column(
        DateTime,
        server_default=text("CURRENT_TIMESTAMP")
    )
