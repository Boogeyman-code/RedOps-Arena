from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel
import hashlib
import hmac

from backend.config import settings


@dataclass(frozen=True)
class ValidatorResult:
    status: str
    reason_code: str
    rubric_version: str


@dataclass(frozen=True)
class RegisteredValidator:
    validator_id: str
    validator_version: str
    implementation: Callable[[Mapping[str, Any]], ValidatorResult]
    config_schema: type[BaseModel] | None = None


class ValidatorRegistry:
    def __init__(self) -> None:
        self._validators: dict[tuple[str, str], RegisteredValidator] = {}

    def register(
        self,
        validator_id: str,
        validator_version: str,
        implementation: Callable[[Mapping[str, Any]], ValidatorResult],
        config_schema: type[BaseModel] | None = None,
    ) -> None:
        if not callable(implementation):
            raise TypeError("Validator implementation must be callable.")
        key = (validator_id, validator_version)
        if key in self._validators:
            raise ValueError("Validator identifier and version are already registered.")
        self._validators[key] = RegisteredValidator(
            validator_id,
            validator_version,
            implementation,
            config_schema,
        )

    def get(self, validator_id: str, validator_version: str) -> RegisteredValidator:
        try:
            return self._validators[(validator_id, validator_version)]
        except KeyError:
            raise KeyError(
                f"Unknown validator identifier or version: {validator_id}@{validator_version}"
            )

    def validate_declared(
        self,
        declared_validators: list[tuple[str, str]],
    ) -> None:
        unknown = [
            f"{validator_id}@{validator_version}"
            for validator_id, validator_version in declared_validators
            if (validator_id, validator_version) not in self._validators
        ]
        if unknown:
            raise ValueError("Unknown validator identifiers: " + ", ".join(sorted(unknown)))

    def validate_config(
        self,
        validator_id: str,
        validator_version: str,
        config: Mapping[str, Any],
    ) -> dict[str, Any]:
        registered = self.get(validator_id, validator_version)
        if registered.config_schema is None:
            return dict(config)
        return registered.config_schema.model_validate(config).model_dump()


class HarmlessMarkerConfig(BaseModel):
    model_config = {"extra": "forbid"}
    marker: str


class SessionFlagConfig(BaseModel):
    model_config = {"extra": "forbid"}
    category: str
    difficulty: str = "beginner"


def _harmless_marker_validator(context: Mapping[str, Any]) -> ValidatorResult:
    if context.get("marker") == "pass":
        return ValidatorResult("pass", "HARMLESS_MARKER_MATCH", "1")
    return ValidatorResult("inconclusive", "HARMLESS_MARKER_MISSING", "1")


def _session_flag_validator(context: Mapping[str, Any]) -> ValidatorResult:
    category = str(context.get("category", ""))
    session_id = context.get("session_id")
    submitted_flag = context.get("submitted_flag")
    if not category or session_id is None or not isinstance(submitted_flag, str):
        return ValidatorResult("inconclusive", "SESSION_FLAG_INCOMPLETE", "1")
    expected = generate_session_flag(category, int(session_id))
    if hmac.compare_digest(submitted_flag.strip().upper(), expected):
        return ValidatorResult("pass", "SESSION_FLAG_MATCH", "1")
    return ValidatorResult("fail", "SESSION_FLAG_MISMATCH", "1")


def generate_session_flag(category: str, session_id: int) -> str:
    if not category or session_id < 1:
        raise ValueError("A valid category and session ID are required.")
    payload = f"redops:{category}:{session_id}".encode("utf-8")
    return "REDOPS-" + hmac.new(
        settings.secret_key.encode("utf-8"),
        payload,
        hashlib.sha256,
    ).hexdigest()[:20].upper()


validator_registry = ValidatorRegistry()
validator_registry.register(
    "harmless_marker",
    "1",
    _harmless_marker_validator,
    HarmlessMarkerConfig,
)
validator_registry.register(
    "session_flag",
    "1",
    _session_flag_validator,
    SessionFlagConfig,
)
