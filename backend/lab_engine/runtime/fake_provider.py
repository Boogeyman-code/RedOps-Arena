from threading import Lock
from typing import Iterable

from backend.lab_engine.runtime.provider import (
    EnvironmentRequest,
    HealthCheckRequest,
    HealthCheckResult,
    ProviderResult,
    ProviderSnapshot,
    ProvisionRequest,
    ResourceUsage,
    RuntimeProvider,
)
from backend.lab_engine.services.exceptions import (
    RuntimeEnvironmentNotFoundError,
    RuntimeProviderError,
    RuntimeProviderTimeoutError,
)


class FakeRuntimeProvider(RuntimeProvider):
    """Deterministic in-memory provider. It creates no real lab or network endpoint."""

    def __init__(self) -> None:
        self._lock = Lock()
        self._environments: dict[str, dict] = {}
        self._failures: dict[str, str] = {}

    def fail_next(self, operation: str, code: str = "INJECTED_PROVIDER_FAILURE") -> None:
        if operation not in {"provision", "inspect", "health_check", "stop", "reset", "destroy"}:
            raise ValueError("Unknown fake provider operation.")
        if not isinstance(code, str) or len(code) > 64:
            raise ValueError("Failure code must be a safe string of at most 64 characters.")
        with self._lock:
            self._failures[operation] = code

    def _consume_failure(self, operation: str) -> None:
        code = self._failures.pop(operation, None)
        if code is not None:
            if "TIMEOUT" in code.upper():
                raise RuntimeProviderTimeoutError(code)
            raise RuntimeProviderError(code)

    @staticmethod
    def provider_id(session_id: int, release_id: int) -> str:
        return f"fake-env-{session_id}-{release_id}"

    def provision(self, request: ProvisionRequest) -> ProviderResult:
        with self._lock:
            self._consume_failure("provision")
            provider_id = self.provider_id(request.session_id, request.release_id)
            existing = self._environments.get(provider_id)
            if existing is not None:
                return ProviderResult(
                    provider_id=provider_id,
                    status=existing["status"],
                    healthy=existing["healthy"],
                    owned_by_session_id=request.session_id,
                    fake_target_url=existing["fake_target_url"],
                )
            fake_target_url = f"fake://nonfunctional.invalid/session/{request.session_id}"
            self._environments[provider_id] = {
                "status": "running",
                "healthy": True,
                "owned_by_session_id": request.session_id,
                "fake_target_url": fake_target_url,
            }
            return ProviderResult(
                provider_id=provider_id,
                status="running",
                healthy=True,
                owned_by_session_id=request.session_id,
                fake_target_url=fake_target_url,
            )

    def inspect(self, request: EnvironmentRequest) -> ProviderResult:
        with self._lock:
            self._consume_failure("inspect")
            environment = self._environments.get(request.provider_id)
            if environment is None:
                raise RuntimeEnvironmentNotFoundError("PROVIDER_ENVIRONMENT_NOT_FOUND")
            if environment["owned_by_session_id"] != request.session_id:
                raise RuntimeProviderError("PROVIDER_OWNERSHIP_MISMATCH")
            return ProviderResult(
                provider_id=request.provider_id,
                status=environment["status"],
                healthy=environment["healthy"],
                owned_by_session_id=request.session_id,
                fake_target_url=environment["fake_target_url"],
            )

    def health_check(self, request: HealthCheckRequest) -> HealthCheckResult:
        with self._lock:
            self._consume_failure("health_check")
            environment = self._environments.get(request.provider_id)
            if environment is None:
                raise RuntimeEnvironmentNotFoundError("PROVIDER_ENVIRONMENT_NOT_FOUND")
            if environment["owned_by_session_id"] != request.session_id:
                raise RuntimeProviderError("PROVIDER_OWNERSHIP_MISMATCH")
            return HealthCheckResult(
                provider_id=request.provider_id,
                healthy=environment["healthy"],
                status=environment["status"],
                detail_code="HEALTHY" if environment["healthy"] else "UNHEALTHY",
            )

    def stop(self, request: EnvironmentRequest) -> ProviderResult:
        with self._lock:
            self._consume_failure("stop")
            environment = self._environments.get(request.provider_id)
            if environment is None:
                raise RuntimeEnvironmentNotFoundError("PROVIDER_ENVIRONMENT_NOT_FOUND")
            if environment["owned_by_session_id"] != request.session_id:
                raise RuntimeProviderError("PROVIDER_OWNERSHIP_MISMATCH")
            environment["status"] = "stopped"
            environment["healthy"] = False
            return ProviderResult(
                provider_id=request.provider_id,
                status="stopped",
                healthy=False,
                owned_by_session_id=request.session_id,
                fake_target_url=environment["fake_target_url"],
            )

    def reset(self, request: EnvironmentRequest) -> ProviderResult:
        with self._lock:
            self._consume_failure("reset")
            environment = self._environments.get(request.provider_id)
            if environment is None:
                raise RuntimeEnvironmentNotFoundError("PROVIDER_ENVIRONMENT_NOT_FOUND")
            if environment["owned_by_session_id"] != request.session_id:
                raise RuntimeProviderError("PROVIDER_OWNERSHIP_MISMATCH")
            environment["status"] = "running"
            environment["healthy"] = True
            return ProviderResult(
                provider_id=request.provider_id,
                status="running",
                healthy=True,
                owned_by_session_id=request.session_id,
                fake_target_url=environment["fake_target_url"],
            )

    def destroy(self, request: EnvironmentRequest) -> ProviderResult:
        with self._lock:
            self._consume_failure("destroy")
            environment = self._environments.get(request.provider_id)
            if environment is None:
                raise RuntimeEnvironmentNotFoundError("PROVIDER_ENVIRONMENT_NOT_FOUND")
            if environment["owned_by_session_id"] != request.session_id:
                raise RuntimeProviderError("PROVIDER_OWNERSHIP_MISMATCH")
            del self._environments[request.provider_id]
            return ProviderResult(
                provider_id=request.provider_id,
                status="cleaned",
                healthy=False,
                owned_by_session_id=request.session_id,
                fake_target_url=None,
            )

    def snapshots(self) -> tuple[ProviderSnapshot, ...]:
        with self._lock:
            return tuple(
                ProviderSnapshot(
                    provider_id=provider_id,
                    owned_by_session_id=environment["owned_by_session_id"],
                    status=environment["status"],
                    healthy=environment["healthy"],
                    fake_target_url=environment["fake_target_url"],
                )
                for provider_id, environment in sorted(self._environments.items())
            )

    def list_environments(self) -> tuple[ProviderSnapshot, ...]:
        return self.snapshots()

    def start(self, request: EnvironmentRequest) -> ProviderResult:
        return self.inspect(request)

    def inspect_resource_usage(self, request: EnvironmentRequest) -> ResourceUsage:
        environment = self.inspect(request)
        return ResourceUsage(
            provider_id=request.provider_id,
            cpu_percent=0.0,
            memory_usage_bytes=0,
            memory_limit_bytes=0,
            pids=0,
            status=environment.status,
        )
