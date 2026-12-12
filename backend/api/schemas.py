
from datetime import datetime
import re
from typing import Optional, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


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


class ManifestImportRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    manifest: dict


class LabReleaseResponse(BaseModel):
    id: int
    lab_id: int
    lab_slug: str
    lab_title: str
    lab_description: str
    lab_category: str
    lab_difficulty: str
    release_version: str
    manifest_digest: str
    lifecycle_status: str
    experience_mode: str
    public_access: str
    published_at: Optional[datetime] = None
    archived_at: Optional[datetime] = None
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None

    model_config = ConfigDict(from_attributes=True)


class LeaseExtensionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    minutes: int = Field(ge=1, le=240)


class LifecycleOperationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    idempotency_key: Optional[str] = Field(default=None, min_length=1, max_length=128)


class LifecycleResponse(BaseModel):
    session_id: int
    environment_status: str
    operation_status: str
    lease_expires_at: Optional[datetime] = None
    fake_target: bool = True


class ResourceUsageResponse(BaseModel):
    provider_id: str
    cpu_percent: float
    memory_usage_bytes: int
    memory_limit_bytes: int
    pids: int
    status: str


class LabFindingCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str = Field(min_length=3, max_length=200)
    description: str = Field(min_length=10, max_length=20000)
    severity: Literal["informational", "low", "medium", "high", "critical"]
    affected_asset: Optional[str] = Field(default=None, max_length=255)
    impact: Optional[str] = Field(default=None, max_length=20000)
    remediation: Optional[str] = Field(default=None, max_length=20000)
    reproduction_steps: Optional[str] = Field(default=None, max_length=20000)


class LabFindingResponse(BaseModel):
    id: int
    session_id: int
    title: str
    severity: str
    affected_asset: Optional[str] = None
    reproduction_steps: Optional[str] = None
    evaluation_status: str
    created_at: Optional[datetime] = None

    model_config = ConfigDict(from_attributes=True)


class LabEvidenceCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    finding_id: Optional[int] = None
    evidence_type: Literal["text", "http_request", "http_response", "file"]
    content: str = Field(min_length=1, max_length=65536)
    content_type: Literal[
        "text/plain",
        "application/json",
        "application/octet-stream",
        "image/png",
        "image/jpeg",
        "application/pdf",
    ] = "text/plain"


class LabEvidenceResponse(BaseModel):
    id: int
    session_id: int
    finding_id: Optional[int] = None
    evidence_type: str
    sha256_digest: str
    byte_size: int
    content_type: str
    uploaded_at: Optional[datetime] = None

    model_config = ConfigDict(from_attributes=True)


class LabChallengeSubmit(BaseModel):
    model_config = ConfigDict(extra="forbid")
    flag: str = Field(min_length=8, max_length=128)


class UserRegister(BaseModel):
    username: str = Field(min_length=3, max_length=32)
    email: str = Field(min_length=6, max_length=254)
    password: str = Field(min_length=12, max_length=128)

    @field_validator("username")
    @classmethod
    def normalize_username(cls, value: str) -> str:
        normalized = value.strip().lower()
        if not re.fullmatch(r"[a-z0-9._-]{3,32}", normalized):
            raise ValueError("Username must contain 3-32 letters, numbers, dots, underscores or hyphens.")
        return normalized

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        normalized = value.strip().lower()
        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", normalized):
            raise ValueError("Enter a valid email address.")
        return normalized


class UserLogin(BaseModel):
    identifier: str = Field(min_length=1, max_length=254)
    password: str = Field(min_length=1, max_length=128)


class UserResponse(BaseModel):
    id: int
    username: str
    email: str
    role: str
    created_at: Optional[datetime] = None

    model_config = ConfigDict(from_attributes=True)


class UserRoleUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    role: Literal["student", "admin"]


class AuthResponse(BaseModel):
    user: UserResponse
    csrf_token: str
