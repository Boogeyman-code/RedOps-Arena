import hashlib
import json
import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


APPROVED_IMAGE_PREFIXES = ("redops.local/redops-labs/",)
IMAGE_DIGEST_RE = re.compile(r"^sha256:[0-9a-f]{64}$")
IDENTIFIER_RE = re.compile(r"^[a-z][a-z0-9_-]{1,63}$")
SEMVER_RE = re.compile(r"^(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)(?:-[0-9A-Za-z.-]+)?$")


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class LabIdentity(StrictModel):
    slug: str = Field(min_length=3, max_length=100)
    title: str = Field(min_length=3, max_length=200)
    description: str = Field(min_length=10)
    category: str = Field(default="Web VAPT", max_length=100)
    difficulty: Literal["beginner", "intermediate", "advanced"] = "beginner"
    estimated_duration_minutes: int = Field(default=60, ge=15, le=1440)
    vulnerability_category: str = Field(default="Web Application", max_length=100)


class LabEducation(StrictModel):
    instructions: str = Field(default="", max_length=20000)
    evidence_requirements: list[str] = Field(default_factory=list, max_length=32)
    completion_criteria: list[str] = Field(default_factory=list, max_length=32)
    remediation: str = Field(default="", max_length=20000)
    references: list[str] = Field(default_factory=list, max_length=64)


class HealthCheck(StrictModel):
    protocol: Literal["http", "tcp"]
    path: str = "/"
    port: int = Field(ge=1, le=65535)
    interval_seconds: int = Field(ge=1, le=300)
    timeout_seconds: int = Field(ge=1, le=60)
    failures_before_unhealthy: int = Field(ge=1, le=20)

    @field_validator("path")
    @classmethod
    def validate_path(cls, value: str) -> str:
        if not value.startswith("/") or ".." in value or "*" in value:
            raise ValueError("Health check path must be a literal absolute path.")
        return value


class TargetSpec(StrictModel):
    service_key: str
    image_reference: str = Field(max_length=512)
    image_digest: str
    internal_ports: list[int] = Field(min_length=1, max_length=16)
    health_check: HealthCheck
    startup_order: int = Field(ge=0, le=100)

    @field_validator("service_key")
    @classmethod
    def validate_identifier(cls, value: str) -> str:
        if not IDENTIFIER_RE.fullmatch(value):
            raise ValueError("Target service_key must be a valid lower-case identifier.")
        return value

    @field_validator("image_reference")
    @classmethod
    def validate_image_reference(cls, value: str) -> str:
        if not value.startswith(APPROVED_IMAGE_PREFIXES):
            raise ValueError("Image reference is not from an approved registry policy.")
        if any(character.isspace() for character in value):
            raise ValueError("Image reference must not contain whitespace.")
        if "://" in value or "\n" in value or "\r" in value:
            raise ValueError("Malformed image reference.")
        return value

    @field_validator("image_digest")
    @classmethod
    def validate_image_digest(cls, value: str) -> str:
        if not IMAGE_DIGEST_RE.fullmatch(value):
            raise ValueError("Image digest must be an immutable sha256 digest.")
        return value

    @field_validator("internal_ports")
    @classmethod
    def validate_ports(cls, values: list[int]) -> list[int]:
        if len(set(values)) != len(values):
            raise ValueError("Duplicate internal ports are not allowed.")
        for port in values:
            if not 1 <= port <= 65535:
                raise ValueError("Internal ports must be between 1 and 65535.")
        return values

    @model_validator(mode="after")
    def validate_pinned_image(self):
        suffix = f"@{self.image_digest}"
        if not self.image_reference.endswith(suffix):
            raise ValueError("Image reference must be pinned to the declared immutable digest.")
        if self.health_check.port not in self.internal_ports:
            raise ValueError("Health check port must be one of the target's internal ports.")
        return self


class ScopeEntry(StrictModel):
    service_key: str
    host_alias: str = Field(min_length=1, max_length=255)
    ports: list[int] = Field(min_length=1, max_length=16)
    allowed_paths: list[str] = Field(min_length=1, max_length=128)

    @field_validator("service_key")
    @classmethod
    def validate_service_key(cls, value: str) -> str:
        if not IDENTIFIER_RE.fullmatch(value):
            raise ValueError("Scope service_key must be a valid lower-case identifier.")
        return value

    @field_validator("host_alias")
    @classmethod
    def validate_host_alias(cls, value: str) -> str:
        if value != value.strip().lower():
            raise ValueError("Host alias must be a lower-case literal host.")
        if any(character.isspace() for character in value) or "/" in value or ":" in value:
            raise ValueError("Host alias must not contain whitespace, path or port.")
        return value

    @field_validator("ports")
    @classmethod
    def validate_ports(cls, values: list[int]) -> list[int]:
        if len(set(values)) != len(values):
            raise ValueError("Duplicate scope ports are not allowed.")
        for port in values:
            if not 1 <= port <= 65535:
                raise ValueError("Scope ports must be between 1 and 65535.")
        return values

    @field_validator("allowed_paths")
    @classmethod
    def validate_paths(cls, values: list[str]) -> list[str]:
        if len(set(values)) != len(values):
            raise ValueError("Duplicate allowed paths are not allowed.")
        for path in values:
            if not path.startswith("/") or ".." in path or "*" in path or "\n" in path:
                raise ValueError("Allowed paths must be literal absolute paths.")
        return values


class RegisteredValidator(StrictModel):
    validator_id: str
    validator_version: str = Field(min_length=1, max_length=32)

    @field_validator("validator_id")
    @classmethod
    def validate_validator_id(cls, value: str) -> str:
        if not IDENTIFIER_RE.fullmatch(value):
            raise ValueError("Validator identifier must be a valid lower-case identifier.")
        return value


class Objective(StrictModel):
    objective_id: str
    title: str = Field(min_length=3, max_length=200)
    description: str = Field(min_length=10)
    visibility: Literal["visible", "hidden"]
    validator_id: str
    validator_version: str = Field(min_length=1, max_length=32)
    validator_config: dict = Field(default_factory=dict)
    points: int = Field(ge=0, le=1_000_000)
    remediation: str = Field(default="", max_length=20000)
    completion_criteria: list[str] = Field(default_factory=list, max_length=32)
    references: list[str] = Field(default_factory=list, max_length=64)

    @field_validator("objective_id")
    @classmethod
    def validate_objective_id(cls, value: str) -> str:
        if not IDENTIFIER_RE.fullmatch(value):
            raise ValueError("Objective identifier must be valid.")
        return value


class Hint(StrictModel):
    hint_id: str
    objective_id: str
    tier: int = Field(ge=1, le=5)
    text: str = Field(min_length=1, max_length=2000)
    cost_points: int = Field(ge=0, le=1_000_000)

    @field_validator("hint_id")
    @classmethod
    def validate_hint_id(cls, value: str) -> str:
        if not IDENTIFIER_RE.fullmatch(value):
            raise ValueError("Hint identifier must be valid.")
        return value


class ResourceLimits(StrictModel):
    cpu_millis: int = Field(ge=100, le=8000)
    memory_mb: int = Field(ge=128, le=32768)
    storage_mb: int = Field(ge=128, le=100000)
    pids: int = Field(ge=32, le=4096)
    container_count: int = Field(ge=1, le=64)
    egress_allowed: bool = False


class SessionLease(StrictModel):
    duration_minutes: int = Field(ge=1, le=1440)
    max_extensions: int = Field(ge=0, le=10)
    extension_minutes: int = Field(ge=1, le=240)


class LabManifest(StrictModel):
    manifest_schema_version: Literal["1"]
    lab: LabIdentity
    release_version: str
    experience_mode: Literal["individual", "full_application", "blind_bounty"]
    public_access: Literal["authenticated", "public_anonymous"]
    targets: list[TargetSpec] = Field(min_length=1, max_length=64)
    scope_entries: list[ScopeEntry] = Field(min_length=1, max_length=256)
    registered_validators: list[RegisteredValidator] = Field(min_length=1, max_length=128)
    objectives: list[Objective] = Field(min_length=1, max_length=256)
    hints: list[Hint] = Field(default_factory=list, max_length=512)
    resource_limits: ResourceLimits
    session_lease: SessionLease
    education: LabEducation = Field(default_factory=LabEducation)

    @field_validator("release_version")
    @classmethod
    def validate_release_version(cls, value: str) -> str:
        if not SEMVER_RE.fullmatch(value):
            raise ValueError("Release version must use semantic version format.")
        return value

    @model_validator(mode="after")
    def validate_relationships(self):
        target_ids = [target.service_key for target in self.targets]
        if len(set(target_ids)) != len(target_ids):
            raise ValueError("Duplicate target identifiers are not allowed.")

        objective_ids = [objective.objective_id for objective in self.objectives]
        if len(set(objective_ids)) != len(objective_ids):
            raise ValueError("Duplicate objective identifiers are not allowed.")

        hint_ids = [hint.hint_id for hint in self.hints]
        if len(set(hint_ids)) != len(hint_ids):
            raise ValueError("Duplicate hint identifiers are not allowed.")

        objective_tiers = {(hint.objective_id, hint.tier) for hint in self.hints}
        if len(objective_tiers) != len(self.hints):
            raise ValueError("Duplicate objective hint tiers are not allowed.")

        target_set = set(target_ids)
        scope_ids = [
            (scope.service_key, scope.host_alias)
            for scope in self.scope_entries
        ]
        if len(set(scope_ids)) != len(scope_ids):
            raise ValueError("Duplicate scope entries are not allowed.")
        for scope in self.scope_entries:
            if scope.service_key not in target_set:
                raise ValueError("Scope entry references an unknown target.")
            target = next(target for target in self.targets if target.service_key == scope.service_key)
            if not set(scope.ports).issubset(set(target.internal_ports)):
                raise ValueError("Scope ports must be internal ports declared by the target.")

        objective_set = set(objective_ids)
        for hint in self.hints:
            if hint.objective_id not in objective_set:
                raise ValueError("Hint references an unknown objective.")

        validator_versions = {
            (validator.validator_id, validator.validator_version)
            for validator in self.registered_validators
        }
        if len(validator_versions) != len(self.registered_validators):
            raise ValueError("Duplicate registered validator identifiers and versions are not allowed.")
        for objective in self.objectives:
            if (objective.validator_id, objective.validator_version) not in validator_versions:
                raise ValueError("Objective uses an unregistered validator identifier or version.")

        if self.public_access == "public_anonymous":
            if self.experience_mode != "individual":
                raise ValueError("Public anonymous access is limited to individual experience mode.")

        if self.resource_limits.egress_allowed:
            raise ValueError("Manifest egress is disabled by the Phase 1 security policy.")

        return self


def canonical_manifest_digest(manifest: LabManifest) -> str:
    canonical = manifest.model_dump(mode="json")
    encoded = json.dumps(canonical, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def canonical_manifest_json(manifest: LabManifest) -> str:
    return json.dumps(
        manifest.model_dump(mode="json"),
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )
