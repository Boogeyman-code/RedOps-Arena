
from datetime import datetime
from typing import Optional,Literal

from pydantic import BaseModel, ConfigDict, Field


# -----------------------------
# Lab Schemas
# -----------------------------

class LabCreate(BaseModel):
    slug: str = Field(min_length=3, max_length=100)
    title: str = Field(min_length=3, max_length=200)
    description: str = Field(min_length=10)
    category: str = Field(default="Web VAPT", max_length=100)
    difficulty: str = Field(default="beginner")


class LabResponse(BaseModel):
    id: int
    slug: str
    title: str
    description: str
    category: str
    difficulty: str
    status: str
    created_at: Optional[datetime] = None

    model_config = ConfigDict(from_attributes=True)


# -----------------------------
# Lab Session Schemas
# -----------------------------

class LabSessionResponse(BaseModel):
    id: int
    user_id: int
    lab_id: int
    status: str
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None

    model_config = ConfigDict(from_attributes=True)


# -----------------------------
# Lab Submission Schemas
# -----------------------------

class LabSubmissionCreate(BaseModel):
    content: str = Field(min_length=1)
    evidence: Optional[str] = None


class LabSubmissionResponse(BaseModel):
    id: int
    session_id: int
    submission_type: str
    content: str
    evidence: Optional[str] = None
    is_correct: Optional[bool] = None
    feedback: Optional[str] = None
    submitted_at: Optional[datetime] = None

    model_config = ConfigDict(from_attributes=True)

# -----------------------------
# Lab Status Schemas
# -----------------------------

class LabStatusUpdate(BaseModel):
    status: Literal["published", "draft"]
