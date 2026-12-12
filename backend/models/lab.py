
from datetime import datetime, timezone

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import relationship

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

    releases = relationship("LabRelease", back_populates="lab", cascade="all, delete-orphan")


class LabSession(Base):
    __tablename__ = "lab_sessions"
    __table_args__ = (
        Index(
            "uq_active_lab_session_release",
            "user_id",
            "lab_id",
            "release_id",
            unique=True,
            sqlite_where=text("status = 'active' AND release_id IS NOT NULL"),
        ),
    )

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

    release_id = Column(
        Integer,
        ForeignKey("lab_releases.id", ondelete="RESTRICT"),
        nullable=True,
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

    release = relationship("LabRelease", back_populates="sessions")
    environment = relationship("LabEnvironment", back_populates="session", uselist=False)
    objective_progress = relationship("LabObjectiveProgress", back_populates="session", cascade="all, delete-orphan")
    findings = relationship("LabFinding", back_populates="session", cascade="all, delete-orphan")
    events = relationship("LabSessionEvent", back_populates="session", cascade="all, delete-orphan")
    operations = relationship("LabOperation", back_populates="session", cascade="all, delete-orphan")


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


class LabRelease(Base):
    __tablename__ = "lab_releases"
    __table_args__ = (
        UniqueConstraint("lab_id", "release_version", name="uq_lab_release_version"),
        UniqueConstraint("manifest_digest", name="uq_lab_release_manifest_digest"),
        CheckConstraint("lifecycle_status in ('draft','published','archived')", name="ck_lab_release_status"),
    )

    IMMUTABLE_FIELDS = {
        "manifest_snapshot",
        "manifest_digest",
        "release_version",
        "experience_mode",
        "public_access",
        "lab_id",
    }

    id = Column(Integer, primary_key=True)
    lab_id = Column(Integer, ForeignKey("labs.id", ondelete="CASCADE"), nullable=False, index=True)
    release_version = Column(String(64), nullable=False)
    manifest_digest = Column(String(64), nullable=False, index=True)
    manifest_snapshot = Column(Text, nullable=False)
    experience_mode = Column(String(32), nullable=False, index=True)
    public_access = Column(String(32), nullable=False, default="authenticated")
    lifecycle_status = Column(String(32), nullable=False, default="draft", server_default=text("'draft'"), index=True)
    published_at = Column(DateTime(timezone=True), nullable=True)
    archived_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc), server_default=text("CURRENT_TIMESTAMP"))
    updated_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc), server_default=text("CURRENT_TIMESTAMP"))

    lab = relationship("Lab", back_populates="releases")
    targets = relationship("LabTargetSpec", back_populates="release", cascade="all, delete-orphan")
    scope_entries = relationship("LabScopeEntry", back_populates="release", cascade="all, delete-orphan")
    objectives = relationship("LabObjective", back_populates="release", cascade="all, delete-orphan")
    hints = relationship("LabHint", back_populates="release", cascade="all, delete-orphan")
    sessions = relationship("LabSession", back_populates="release")

    def __setattr__(self, name, value):
        if name in self.IMMUTABLE_FIELDS and getattr(self, "lifecycle_status", None) == "published":
            raise ValueError("Published lab releases are immutable.")
        super().__setattr__(name, value)

    @property
    def lab_slug(self) -> str:
        return self.lab.slug

    @property
    def lab_title(self) -> str:
        return self.lab.title

    @property
    def lab_description(self) -> str:
        return self.lab.description

    @property
    def lab_category(self) -> str:
        return self.lab.category

    @property
    def lab_difficulty(self) -> str:
        return self.lab.difficulty


class LabTargetSpec(Base):
    __tablename__ = "lab_target_specs"
    __table_args__ = (
        UniqueConstraint("release_id", "service_key", name="uq_lab_target_service"),
        CheckConstraint("internal_port between 1 and 65535", name="ck_lab_target_port"),
    )

    id = Column(Integer, primary_key=True)
    release_id = Column(Integer, ForeignKey("lab_releases.id", ondelete="CASCADE"), nullable=False, index=True)
    service_key = Column(String(64), nullable=False)
    image_reference = Column(String(512), nullable=False)
    image_digest = Column(String(71), nullable=False)
    internal_port = Column(Integer, nullable=False)
    health_check = Column(JSON, nullable=False)
    startup_order = Column(Integer, nullable=False, default=0)

    release = relationship("LabRelease", back_populates="targets")


class LabScopeEntry(Base):
    __tablename__ = "lab_scope_entries"
    __table_args__ = (
        UniqueConstraint("release_id", "service_key", "host_alias", name="uq_lab_scope_asset"),
    )

    id = Column(Integer, primary_key=True)
    release_id = Column(Integer, ForeignKey("lab_releases.id", ondelete="CASCADE"), nullable=False, index=True)
    service_key = Column(String(64), nullable=False)
    host_alias = Column(String(255), nullable=False)
    ports = Column(JSON, nullable=False)
    allowed_paths = Column(JSON, nullable=False)

    release = relationship("LabRelease", back_populates="scope_entries")


class LabObjective(Base):
    __tablename__ = "lab_objectives"
    __table_args__ = (
        UniqueConstraint("release_id", "objective_key", name="uq_lab_objective_key"),
        CheckConstraint("points >= 0", name="ck_lab_objective_points"),
    )

    id = Column(Integer, primary_key=True)
    release_id = Column(Integer, ForeignKey("lab_releases.id", ondelete="CASCADE"), nullable=False, index=True)
    objective_key = Column(String(64), nullable=False)
    title = Column(String(200), nullable=False)
    description = Column(Text, nullable=False)
    visibility = Column(String(16), nullable=False, default="visible")
    validator_id = Column(String(128), nullable=False)
    validator_version = Column(String(32), nullable=False)
    validator_config = Column(JSON, nullable=False, default=dict)
    points = Column(Integer, nullable=False, default=0)

    release = relationship("LabRelease", back_populates="objectives")
    hints = relationship("LabHint", back_populates="objective", cascade="all, delete-orphan")


class LabHint(Base):
    __tablename__ = "lab_hints"
    __table_args__ = (
        UniqueConstraint("release_id", "hint_key", name="uq_lab_hint_key"),
        UniqueConstraint("objective_id", "tier", name="uq_lab_hint_objective_tier"),
        CheckConstraint("tier between 1 and 5", name="ck_lab_hint_tier"),
    )

    id = Column(Integer, primary_key=True)
    release_id = Column(Integer, ForeignKey("lab_releases.id", ondelete="CASCADE"), nullable=False, index=True)
    objective_id = Column(Integer, ForeignKey("lab_objectives.id", ondelete="CASCADE"), nullable=False, index=True)
    hint_key = Column(String(64), nullable=False)
    tier = Column(Integer, nullable=False)
    text = Column(Text, nullable=False)
    cost_points = Column(Integer, nullable=False, default=0)

    release = relationship("LabRelease", back_populates="hints")
    objective = relationship("LabObjective", back_populates="hints")


class LabEnvironment(Base):
    __tablename__ = "lab_environments"
    __table_args__ = (
        CheckConstraint("lease_expires_at is null or lease_expires_at >= created_at", name="ck_lab_environment_lease"),
        CheckConstraint("lease_extension_count >= 0", name="ck_lab_environment_extension_count"),
    )

    id = Column(Integer, primary_key=True)
    session_id = Column(Integer, ForeignKey("lab_sessions.id", ondelete="CASCADE"), nullable=False, unique=True, index=True)
    provider_id = Column(String(128), nullable=True)
    lifecycle_status = Column(String(32), nullable=False, default="not_created", server_default=text("'not_created'"), index=True)
    lease_expires_at = Column(DateTime(timezone=True), nullable=True)
    lease_extension_count = Column(Integer, nullable=False, default=0, server_default=text("0"))
    readiness_at = Column(DateTime(timezone=True), nullable=True)
    stopped_at = Column(DateTime(timezone=True), nullable=True)
    destroyed_at = Column(DateTime(timezone=True), nullable=True)
    failure_code = Column(String(64), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc), server_default=text("CURRENT_TIMESTAMP"))
    updated_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc), server_default=text("CURRENT_TIMESTAMP"))

    session = relationship("LabSession", back_populates="environment")
    operations = relationship("LabOperation", back_populates="environment", cascade="all, delete-orphan")


class LabOperation(Base):
    __tablename__ = "lab_operations"
    __table_args__ = (
        UniqueConstraint("idempotency_key", name="uq_lab_operation_idempotency"),
        CheckConstraint("operation_type in ('provision','start','stop','reset','destroy','health_check')", name="ck_lab_operation_type"),
        CheckConstraint("retry_count >= 0", name="ck_lab_operation_retry"),
    )

    id = Column(Integer, primary_key=True)
    session_id = Column(Integer, ForeignKey("lab_sessions.id", ondelete="CASCADE"), nullable=False, index=True)
    environment_id = Column(Integer, ForeignKey("lab_environments.id", ondelete="CASCADE"), nullable=True, index=True)
    operation_type = Column(String(32), nullable=False)
    lifecycle_status = Column(String(32), nullable=False, default="pending", index=True)
    idempotency_key = Column(String(128), nullable=False)
    retry_count = Column(Integer, nullable=False, default=0)
    leased_until = Column(DateTime(timezone=True), nullable=True)
    sanitized_error_code = Column(String(64), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc), server_default=text("CURRENT_TIMESTAMP"))
    updated_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc), server_default=text("CURRENT_TIMESTAMP"))

    session = relationship("LabSession", back_populates="operations")
    environment = relationship("LabEnvironment", back_populates="operations")


class LabObjectiveProgress(Base):
    __tablename__ = "lab_objective_progress"
    __table_args__ = (
        UniqueConstraint("session_id", "objective_id", "attempt", name="uq_lab_objective_progress_attempt"),
        CheckConstraint("attempt >= 1", name="ck_lab_objective_attempt"),
    )

    id = Column(Integer, primary_key=True)
    session_id = Column(Integer, ForeignKey("lab_sessions.id", ondelete="CASCADE"), nullable=False, index=True)
    objective_id = Column(Integer, ForeignKey("lab_objectives.id", ondelete="RESTRICT"), nullable=False, index=True)
    attempt = Column(Integer, nullable=False, default=1)
    lifecycle_status = Column(String(32), nullable=False, default="pending", index=True)
    validated_at = Column(DateTime(timezone=True), nullable=True)
    score = Column(Integer, nullable=True)
    validator_result = Column(JSON, nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc), server_default=text("CURRENT_TIMESTAMP"))
    updated_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc), server_default=text("CURRENT_TIMESTAMP"))

    session = relationship("LabSession", back_populates="objective_progress")
    objective = relationship("LabObjective")


class LabFinding(Base):
    __tablename__ = "lab_findings"
    __table_args__ = (
        CheckConstraint("severity in ('informational','low','medium','high','critical')", name="ck_lab_finding_severity"),
    )

    id = Column(Integer, primary_key=True)
    session_id = Column(Integer, ForeignKey("lab_sessions.id", ondelete="CASCADE"), nullable=False, index=True)
    submission_id = Column(Integer, ForeignKey("lab_submissions.id", ondelete="SET NULL"), nullable=True, index=True)
    title = Column(String(200), nullable=False)
    description = Column(Text, nullable=False)
    severity = Column(String(16), nullable=False)
    affected_asset = Column(String(255), nullable=True)
    impact = Column(Text, nullable=True)
    remediation = Column(Text, nullable=True)
    reproduction_steps = Column(Text, nullable=True)
    evaluation_status = Column(String(32), nullable=False, default="pending", index=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc), server_default=text("CURRENT_TIMESTAMP"))
    updated_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc), server_default=text("CURRENT_TIMESTAMP"))

    session = relationship("LabSession", back_populates="findings")
    evidence = relationship("LabEvidence", back_populates="finding", cascade="all, delete-orphan")


class LabEvidence(Base):
    __tablename__ = "lab_evidence"

    id = Column(Integer, primary_key=True)
    session_id = Column(Integer, ForeignKey("lab_sessions.id", ondelete="CASCADE"), nullable=False, index=True)
    finding_id = Column(Integer, ForeignKey("lab_findings.id", ondelete="CASCADE"), nullable=True, index=True)
    evidence_type = Column(String(32), nullable=False)
    private_storage_key = Column(String(512), nullable=False)
    sha256_digest = Column(String(64), nullable=False)
    byte_size = Column(Integer, nullable=False)
    content_type = Column(String(255), nullable=False)
    uploaded_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc), server_default=text("CURRENT_TIMESTAMP"))
    retention_expires_at = Column(DateTime(timezone=True), nullable=True)
    content_text = Column(Text, nullable=True)

    finding = relationship("LabFinding", back_populates="evidence")
    session = relationship("LabSession")


class LabSessionEvent(Base):
    __tablename__ = "lab_session_events"

    id = Column(Integer, primary_key=True)
    session_id = Column(Integer, ForeignKey("lab_sessions.id", ondelete="CASCADE"), nullable=False, index=True)
    environment_id = Column(Integer, ForeignKey("lab_environments.id", ondelete="SET NULL"), nullable=True, index=True)
    actor_type = Column(String(32), nullable=False)
    actor_id = Column(String(128), nullable=True)
    event_type = Column(String(64), nullable=False, index=True)
    correlation_id = Column(String(128), nullable=True)
    event_payload = Column(JSON, nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc), server_default=text("CURRENT_TIMESTAMP"))

    session = relationship("LabSession", back_populates="events")
