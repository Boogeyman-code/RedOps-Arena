from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import json
import hashlib
from threading import RLock

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.lab_engine.runtime.provider import (
    EnvironmentRequest,
    HealthCheckRequest,
    HealthCheckResult,
    ProviderResult,
    ProvisionRequest,
    RuntimeProvider,
    TargetProvisionSpec,
    ResourceUsage,
)
from backend.lab_engine.services.exceptions import (
    LabNotFoundError,
    LabSessionNotFoundError,
    LifecycleIdempotencyConflict,
    LifecycleLeaseError,
    LifecycleStateError,
    RuntimeProviderError,
    RuntimeProviderTimeoutError,
)
from backend.models.lab import (
    LabEnvironment,
    LabFinding,
    LabOperation,
    LabRelease,
    LabSession,
    LabSessionEvent,
)


ENVIRONMENT_TRANSITIONS = {
    "not_created": {"requested", "failed"},
    "requested": {"queued", "failed"},
    "queued": {"provisioning", "failed"},
    "provisioning": {"ready", "running", "failed"},
    "ready": {"running", "resetting", "stopping", "expired", "cleaning", "failed"},
    "running": {"resetting", "stopping", "expired", "cleaning", "failed"},
    "resetting": {"provisioning", "failed"},
    "stopping": {"stopped", "failed"},
    "stopped": {"running", "resetting", "cleaning", "expired", "failed"},
    "expired": {"cleaning", "failed"},
    "cleaning": {"cleaned", "failed"},
    "cleaned": set(),
    "failed": {"requested", "queued", "provisioning", "cleaning", "cleaned"},
}

OPERATION_TRANSITIONS = {
    "pending": {"queued", "running", "failed", "succeeded", "cancelled"},
    "queued": {"running", "failed", "cancelled"},
    "running": {"succeeded", "failed", "cancelled"},
    "failed": {"queued", "pending"},
    "succeeded": set(),
    "cancelled": set(),
}


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def normalize_aware(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


def scoped_idempotency_key(
    operation_type: str,
    user_id: int,
    session_id: int | None,
    supplied_key: str | None,
) -> str:
    parts = [
        "redops-lifecycle-v1",
        operation_type,
        str(user_id),
        str(session_id or "none"),
        (supplied_key or "").strip(),
    ]
    digest = hashlib.sha256("\0".join(parts).encode("utf-8")).hexdigest()
    return f"{operation_type}:{digest}"


def build_target_specs(manifest: dict) -> tuple[TargetProvisionSpec, ...]:
    return tuple(
        TargetProvisionSpec(
            service_key=target["service_key"],
            image_reference=target["image_reference"],
            image_digest=target["image_digest"],
            internal_ports=tuple(int(port) for port in target["internal_ports"]),
            health_check=dict(target["health_check"]),
        )
        for target in manifest["targets"]
    )


@dataclass(frozen=True)
class LifecycleResult:
    session_id: int
    environment_status: str
    operation_status: str
    lease_expires_at: datetime | None
    nonfunctional_fake_target: bool = True


class LifecycleService:
    _start_lock = RLock()
    _lease_lock = RLock()

    def __init__(self, db: Session, provider: RuntimeProvider, max_retries: int = 3) -> None:
        self.db = db
        self.provider = provider
        self.max_retries = max(1, min(max_retries, 10))

    def _authorize_session(self, user_id: int, session_id: int, administrator: bool = False) -> LabSession:
        session = self.db.get(LabSession, session_id)
        if session is None:
            raise LabSessionNotFoundError("Lab session not found.")
        if not administrator and session.user_id != user_id:
            raise LabSessionNotFoundError("Lab session not found.")
        return session

    def _get_environment(self, session_id: int) -> LabEnvironment:
        environment = (
            self.db.query(LabEnvironment)
            .filter(LabEnvironment.session_id == session_id)
            .with_for_update()
            .first()
        )
        if environment is None:
            raise LifecycleStateError("Lab environment does not exist.")
        return environment

    def _transition_environment(
        self,
        environment: LabEnvironment,
        target_status: str,
        failure_code: str | None = None,
    ) -> None:
        current = environment.lifecycle_status
        allowed = ENVIRONMENT_TRANSITIONS.get(current, set())
        if target_status not in allowed:
            raise LifecycleStateError(
                f"Invalid environment transition: {current} -> {target_status}"
            )
        environment.lifecycle_status = target_status
        environment.updated_at = utcnow()
        if failure_code is not None:
            environment.failure_code = failure_code[:64]

    def _transition_operation(
        self,
        operation: LabOperation,
        target_status: str,
        failure_code: str | None = None,
    ) -> None:
        current = operation.lifecycle_status
        if target_status not in OPERATION_TRANSITIONS.get(current, set()):
            raise LifecycleStateError(
                f"Invalid operation transition: {current} -> {target_status}"
            )
        operation.lifecycle_status = target_status
        operation.updated_at = utcnow()
        if failure_code is not None:
            operation.sanitized_error_code = failure_code[:64]

    def _record_event(
        self,
        session_id: int,
        environment_id: int | None,
        event_type: str,
        actor_type: str,
        actor_id: str | None = None,
        correlation_id: str | None = None,
        payload: dict | None = None,
    ) -> LabSessionEvent:
        event = LabSessionEvent(
            session_id=session_id,
            environment_id=environment_id,
            actor_type=actor_type,
            actor_id=actor_id,
            event_type=event_type,
            correlation_id=correlation_id,
            event_payload=payload,
            created_at=utcnow(),
        )
        self.db.add(event)
        return event

    def _create_operation(
        self,
        session_id: int,
        environment_id: int,
        operation_type: str,
        idempotency_key: str,
    ) -> LabOperation:
        existing = (
            self.db.query(LabOperation)
            .filter(LabOperation.idempotency_key == idempotency_key)
            .first()
        )
        if existing is not None:
            if (
                existing.session_id != session_id
                or existing.operation_type != operation_type
                or existing.environment_id != environment_id
            ):
                raise LifecycleIdempotencyConflict(
                    "The idempotency key is not valid for this operation."
                )
            setattr(existing, "_just_created", False)
            return existing
        operation = LabOperation(
            session_id=session_id,
            environment_id=environment_id,
            operation_type=operation_type,
            lifecycle_status="pending",
            idempotency_key=idempotency_key,
            retry_count=0,
            created_at=utcnow(),
            updated_at=utcnow(),
        )
        self.db.add(operation)
        try:
            self.db.flush()
        except IntegrityError:
            self.db.rollback()
            existing = (
                self.db.query(LabOperation)
                .filter(LabOperation.idempotency_key == idempotency_key)
                .first()
            )
            if existing is None:
                raise
            if (
                existing.session_id != session_id
                or existing.operation_type != operation_type
                or existing.environment_id != environment_id
            ):
                raise LifecycleIdempotencyConflict(
                    "The idempotency key is not valid for this operation."
                )
            setattr(existing, "_just_created", False)
            return existing
        setattr(operation, "_just_created", True)
        return operation

    def _lease_manifest(self, release: LabRelease) -> tuple[int, int, int]:
        manifest = json.loads(release.manifest_snapshot)
        lease = manifest["session_lease"]
        return (
            int(lease["duration_minutes"]),
            int(lease["max_extensions"]),
            int(lease["extension_minutes"]),
        )

    def _set_lease(self, environment: LabEnvironment, release: LabRelease) -> datetime:
        duration_minutes, _, _ = self._lease_manifest(release)
        lease_expires_at = utcnow() + timedelta(minutes=duration_minutes)
        environment.lease_expires_at = lease_expires_at
        environment.lease_extension_count = 0
        return lease_expires_at

    def start(
        self,
        user_id: int,
        lab_id: int,
        release_id: int | None = None,
        idempotency_key: str | None = None,
        administrator: bool = False,
    ) -> LifecycleResult:
        with self._start_lock:
            return self._start_unlocked(
                user_id,
                lab_id,
                release_id,
                idempotency_key,
                administrator,
            )

    def _start_unlocked(
        self,
        user_id: int,
        lab_id: int,
        release_id: int | None = None,
        idempotency_key: str | None = None,
        administrator: bool = False,
    ) -> LifecycleResult:
        release = None
        if release_id is not None:
            release = self.db.get(LabRelease, release_id)
            if release is None or release.lab_id != lab_id:
                raise LabNotFoundError("Lab release not found.")
        else:
            release = (
                self.db.query(LabRelease)
                .filter(
                    LabRelease.lab_id == lab_id,
                    LabRelease.lifecycle_status == "published",
                )
                .order_by(LabRelease.id.desc())
                .first()
            )

        if release is None:
            raise LabNotFoundError("No published lab release is available.")
        if release.lifecycle_status != "published":
            raise LifecycleStateError("Only published releases can be started.")

        existing_session = (
            self.db.query(LabSession)
            .filter(
                LabSession.user_id == user_id,
                LabSession.lab_id == lab_id,
                LabSession.release_id == release.id,
                LabSession.status.in_(("active", "expired")),
            )
            .order_by(LabSession.id.desc())
            .first()
        )
        if existing_session is not None:
            environment = existing_session.environment
            if environment is not None and environment.lifecycle_status not in {"cleaned", "failed"}:
                operation = (
                    self.db.query(LabOperation)
                    .filter(
                        LabOperation.session_id == existing_session.id,
                        LabOperation.operation_type.in_(("provision", "start")),
                    )
                    .order_by(LabOperation.id.desc())
                    .first()
                )
                return LifecycleResult(
                    session_id=existing_session.id,
                    environment_status=environment.lifecycle_status,
                    operation_status=operation.lifecycle_status if operation else "pending",
                    lease_expires_at=normalize_aware(environment.lease_expires_at),
                )
            if environment is not None and environment.lifecycle_status == "failed":
                operation = (
                    self.db.query(LabOperation)
                    .filter(
                        LabOperation.session_id == existing_session.id,
                        LabOperation.operation_type == "provision",
                    )
                    .order_by(LabOperation.id.desc())
                    .first()
                )
                if operation is not None and operation.lifecycle_status == "failed":
                    return self.retry_failed_operation(
                        user_id,
                        operation.id,
                        administrator=administrator,
                    )

        stable_key = scoped_idempotency_key(
            "start",
            user_id,
            None,
            f"{lab_id}:{release.id}:{idempotency_key or ''}",
        )
        existing_key_operation = (
            self.db.query(LabOperation)
            .filter(LabOperation.idempotency_key == stable_key)
            .first()
        )
        if existing_key_operation is not None:
            return LifecycleResult(
                session_id=existing_key_operation.session_id,
                environment_status=existing_key_operation.environment.lifecycle_status
                if existing_key_operation.environment
                else "not_created",
                operation_status=existing_key_operation.lifecycle_status,
                lease_expires_at=normalize_aware(
                    existing_key_operation.environment.lease_expires_at
                )
                if existing_key_operation.environment
                else None,
            )

        session = LabSession(
            user_id=user_id,
            lab_id=lab_id,
            release_id=release.id,
            status="active",
            started_at=utcnow(),
        )
        environment = LabEnvironment(
            lifecycle_status="requested",
            created_at=utcnow(),
            updated_at=utcnow(),
        )
        session.environment = environment
        self.db.add(session)
        try:
            self.db.flush()
        except IntegrityError:
            self.db.rollback()
            winner = (
                self.db.query(LabSession)
                .filter(
                    LabSession.user_id == user_id,
                    LabSession.lab_id == lab_id,
                    LabSession.release_id == release.id,
                    LabSession.status.in_(("active", "expired")),
                )
                .order_by(LabSession.id.desc())
                .first()
            )
            if winner is None:
                raise LifecycleStateError("Concurrent environment creation could not be resolved.")
            environment = winner.environment
            operation = (
                self.db.query(LabOperation)
                .filter(
                    LabOperation.session_id == winner.id,
                    LabOperation.operation_type == "provision",
                )
                .order_by(LabOperation.id.desc())
                .first()
            )
            return LifecycleResult(
                session_id=winner.id,
                environment_status=environment.lifecycle_status if environment else "not_created",
                operation_status=operation.lifecycle_status if operation else "pending",
                lease_expires_at=normalize_aware(environment.lease_expires_at)
                if environment
                else None,
            )

        environment_id = environment.id
        operation = LabOperation(
            session_id=session.id,
            environment_id=environment_id,
            operation_type="provision",
            lifecycle_status="pending",
            idempotency_key=stable_key,
            retry_count=0,
            created_at=utcnow(),
            updated_at=utcnow(),
        )
        self.db.add(operation)
        self._record_event(
            session.id,
            environment_id,
            "session_start_requested",
            "administrator" if administrator else "learner",
            str(user_id),
            stable_key,
            {"release_id": release.id, "release_digest": release.manifest_digest},
        )

        try:
            self._transition_environment(environment, "queued")
            self._transition_operation(operation, "queued")
            self.db.commit()

            self._transition_environment(environment, "provisioning")
            self._transition_operation(operation, "running")
            self._record_event(
                session.id,
                environment_id,
                "provisioning_started",
                "administrator" if administrator else "learner",
                str(user_id),
                stable_key,
            )

            manifest = json.loads(release.manifest_snapshot)
            request = ProvisionRequest(
                session_id=session.id,
                release_id=release.id,
                release_digest=release.manifest_digest,
                target_service_keys=tuple(
                    target["service_key"] for target in manifest["targets"]
                ),
                resource_limits={
                    **manifest["resource_limits"],
                    "duration_minutes": manifest["session_lease"]["duration_minutes"],
                },
                target_specs=build_target_specs(manifest),
                user_id=session.user_id,
            )
            try:
                result = self.provider.provision(request)
            except RuntimeProviderError as error:
                code = str(error)[:64]
                self._transition_environment(environment, "failed", code)
                self._transition_operation(operation, "failed", code)
                self._record_event(
                    session.id,
                    environment_id,
                    "operation_failed",
                    "runtime",
                    "fake-provider" if self.provider.__class__.__name__ == "FakeRuntimeProvider" else None,
                    stable_key,
                    {"safe_error_code": code},
                )
                self.db.commit()
                if isinstance(error, RuntimeProviderTimeoutError):
                    raise RuntimeProviderTimeoutError(code)
                raise RuntimeProviderError(code)

            if result.status not in {"ready", "running"}:
                code = "PROVIDER_INVALID_READY_STATE"
                self._transition_environment(environment, "failed", code)
                self._transition_operation(operation, "failed", code)
                self.db.commit()
                raise RuntimeProviderError(code)
            if (
                result.owned_by_session_id != session.id
                or not result.provider_id
            ):
                code = "PROVIDER_OWNERSHIP_MISMATCH"
                self._transition_environment(environment, "failed", code)
                self._transition_operation(operation, "failed", code)
                self.db.commit()
                raise RuntimeProviderError(code)

            environment.provider_id = result.provider_id
            environment.readiness_at = utcnow()
            environment.failure_code = None
            self._transition_environment(environment, "ready")
            self._transition_environment(environment, "running")
            lease_expires_at = self._set_lease(environment, release)
            self._transition_operation(operation, "succeeded")
            self._record_event(
                session.id,
                environment_id,
                "environment_ready",
                "runtime",
                "fake-provider" if self.provider.__class__.__name__ == "FakeRuntimeProvider" else None,
                stable_key,
                {"lease_expires_at": lease_expires_at.isoformat()},
            )
            self.db.commit()
            self.db.refresh(environment)
            return LifecycleResult(
                session_id=session.id,
                environment_status=environment.lifecycle_status,
                operation_status=operation.lifecycle_status,
                lease_expires_at=normalize_aware(environment.lease_expires_at),
            )
        except IntegrityError:
            self.db.rollback()
            winner = (
                self.db.query(LabSession)
                .filter(
                    LabSession.user_id == user_id,
                    LabSession.lab_id == lab_id,
                    LabSession.release_id == release.id,
                    LabSession.status.in_(("active", "expired")),
                )
                .order_by(LabSession.id.desc())
                .first()
            )
            if winner is None:
                raise LifecycleStateError("Concurrent environment creation could not be resolved.")
            environment = winner.environment
            operation = (
                self.db.query(LabOperation)
                .filter(
                    LabOperation.session_id == winner.id,
                    LabOperation.operation_type == "provision",
                )
                .order_by(LabOperation.id.desc())
                .first()
            )
            return LifecycleResult(
                session_id=winner.id,
                environment_status=environment.lifecycle_status if environment else "not_created",
                operation_status=operation.lifecycle_status if operation else "pending",
                lease_expires_at=normalize_aware(environment.lease_expires_at)
                if environment
                else None,
            )
        except RuntimeProviderError:
            raise
        except Exception:
            self.db.rollback()
            raise

    def provision(self, user_id: int, session_id: int, administrator: bool = False) -> LifecycleResult:
        session = self._authorize_session(user_id, session_id, administrator)
        environment = self._get_environment(session_id)
        if environment.lifecycle_status not in {"failed", "not_created", "requested", "queued"}:
            raise LifecycleStateError("Environment is not in a provisionable state.")
        operation = (
            self.db.query(LabOperation)
            .filter(
                LabOperation.session_id == session_id,
                LabOperation.operation_type == "provision",
            )
            .order_by(LabOperation.id.desc())
            .first()
        )
        if operation is None:
            operation = LabOperation(
                session_id=session.id,
                environment_id=environment.id,
                operation_type="provision",
                lifecycle_status="pending",
                idempotency_key=scoped_idempotency_key(
                    "provision",
                    session.user_id,
                    session.id,
                    None,
                ),
                retry_count=0,
                created_at=utcnow(),
                updated_at=utcnow(),
            )
            self.db.add(operation)
            self.db.flush()
        return self._execute_provision_retry(session, environment, operation)

    def _execute_provision_retry(
        self,
        session: LabSession,
        environment: LabEnvironment,
        operation: LabOperation,
    ) -> LifecycleResult:
        if operation.retry_count >= self.max_retries:
            raise LifecycleStateError("Maximum bounded retries exceeded.")
        if environment.lifecycle_status == "failed":
            self._transition_environment(environment, "provisioning")
        elif environment.lifecycle_status in {"not_created", "requested", "queued"}:
            if environment.lifecycle_status == "not_created":
                self._transition_environment(environment, "requested")
            if environment.lifecycle_status == "requested":
                self._transition_environment(environment, "queued")
            if environment.lifecycle_status == "queued":
                self._transition_environment(environment, "provisioning")
        else:
            raise LifecycleStateError("Environment is not in a provisionable state.")

        operation.retry_count += 1
        self._transition_operation(operation, "queued")
        self._transition_operation(operation, "running")
        self.db.commit()

        if session.release is None:
            raise LifecycleLeaseError("Historical sessions cannot receive a runtime lease.")
        manifest = json.loads(session.release.manifest_snapshot)
        try:
            result = self.provider.provision(
                ProvisionRequest(
                    session_id=session.id,
                    release_id=session.release_id,
                    release_digest=session.release.manifest_digest,
                    target_service_keys=tuple(
                        target["service_key"] for target in manifest["targets"]
                    ),
                    resource_limits={
                        **manifest["resource_limits"],
                        "duration_minutes": manifest["session_lease"]["duration_minutes"],
                    },
                    target_specs=build_target_specs(manifest),
                    user_id=session.user_id,
                )
            )
        except RuntimeProviderError as error:
            code = str(error)[:64]
            self._transition_environment(environment, "failed", code)
            self._transition_operation(operation, "failed", code)
            self.db.commit()
            if isinstance(error, RuntimeProviderTimeoutError):
                raise RuntimeProviderTimeoutError(code)
            raise RuntimeProviderError(code)

        if result.status not in {"ready", "running"}:
            code = "PROVIDER_INVALID_READY_STATE"
            self._transition_environment(environment, "failed", code)
            self._transition_operation(operation, "failed", code)
            self.db.commit()
            raise RuntimeProviderError(code)

        if result.owned_by_session_id != session.id or not result.provider_id:
            code = "PROVIDER_OWNERSHIP_MISMATCH"
            self._transition_environment(environment, "failed", code)
            self._transition_operation(operation, "failed", code)
            self.db.commit()
            raise RuntimeProviderError(code)

        environment.provider_id = result.provider_id
        environment.readiness_at = utcnow()
        environment.failure_code = None
        if environment.lifecycle_status == "provisioning":
            self._transition_environment(environment, "ready")
        self._transition_environment(environment, "running")
        lease_expires_at = self._set_lease(environment, session.release)
        self._transition_operation(operation, "succeeded")
        self._record_event(
            session.id,
            environment.id,
            "environment_ready",
            "runtime",
            "fake-provider",
            operation.idempotency_key,
            {"lease_expires_at": lease_expires_at.isoformat()},
        )
        self.db.commit()
        return LifecycleResult(
            session.id,
            "running",
            "succeeded",
            normalize_aware(environment.lease_expires_at),
        )

    def inspect(self, user_id: int, session_id: int, administrator: bool = False) -> ProviderResult:
        session = self._authorize_session(user_id, session_id, administrator)
        environment = self._get_environment(session_id)
        if environment.provider_id is None:
            raise LifecycleStateError("Environment has no provider identifier.")
        return self.provider.inspect(
            EnvironmentRequest(environment.provider_id, session.id)
        )

    def health_check(self, user_id: int, session_id: int, administrator: bool = False) -> HealthCheckResult:
        session = self._authorize_session(user_id, session_id, administrator)
        environment = self._get_environment(session_id)
        if environment.provider_id is None:
            raise LifecycleStateError("Environment has no provider identifier.")
        key = scoped_idempotency_key(
            "health_check",
            session.user_id,
            session.id,
            utcnow().isoformat(),
        )
        operation = self._create_operation(
            session.id,
            environment.id,
            "health_check",
            key,
        )
        self._transition_operation(operation, "queued")
        self._transition_operation(operation, "running")
        self.db.commit()
        try:
            result = self.provider.health_check(
                HealthCheckRequest(environment.provider_id, session.id)
            )
        except RuntimeProviderError as error:
            code = str(error)[:64]
            environment.failure_code = code
            self._transition_operation(operation, "failed", code)
            self._record_event(
                session.id,
                environment.id,
                "operation_failed",
                "runtime",
                "fake-provider" if self.provider.__class__.__name__ == "FakeRuntimeProvider" else None,
                f"health:{session.id}",
                {"safe_error_code": code, "operation": "health_check"},
            )
            self.db.commit()
            raise
        if result.provider_id != environment.provider_id:
            code = "PROVIDER_OWNERSHIP_MISMATCH"
            environment.failure_code = code
            self._transition_operation(operation, "failed", code)
            self.db.commit()
            raise RuntimeProviderError(code)
        self._transition_operation(operation, "succeeded")
        environment.failure_code = None if result.healthy else "ENVIRONMENT_UNHEALTHY"
        self._record_event(
            session.id,
            environment.id,
            "health_check_result",
            "runtime",
            "fake-provider" if self.provider.__class__.__name__ == "FakeRuntimeProvider" else None,
            f"health:{session.id}",
            {"healthy": result.healthy, "detail_code": result.detail_code},
        )
        self.db.commit()
        return result

    def inspect_resource_usage(
        self,
        user_id: int,
        session_id: int,
        administrator: bool = False,
    ) -> ResourceUsage:
        session = self._authorize_session(user_id, session_id, administrator)
        environment = self._get_environment(session_id)
        if environment.provider_id is None:
            raise LifecycleStateError("Environment has no provider identifier.")
        return self.provider.inspect_resource_usage(
            EnvironmentRequest(environment.provider_id, session.id)
        )

    def stop(self, user_id: int, session_id: int, idempotency_key: str | None = None, administrator: bool = False) -> LifecycleResult:
        session = self._authorize_session(user_id, session_id, administrator)
        environment = self._get_environment(session_id)
        if environment.lifecycle_status == "stopped":
            return LifecycleResult(session_id, "stopped", "succeeded", normalize_aware(environment.lease_expires_at))
        if environment.lifecycle_status == "cleaned":
            raise LifecycleStateError("Environment cannot be stopped after cleanup.")
        key = scoped_idempotency_key(
            "stop",
            session.user_id,
            session.id,
            idempotency_key,
        )
        operation = self._create_operation(session.id, environment.id, "stop", key)
        if operation.lifecycle_status == "succeeded":
            return LifecycleResult(session.id, environment.lifecycle_status, "succeeded", normalize_aware(environment.lease_expires_at))
        if operation.lifecycle_status in {"queued", "running"} or (
            operation.lifecycle_status == "pending"
            and not getattr(operation, "_just_created", False)
        ):
            return LifecycleResult(
                session.id,
                environment.lifecycle_status,
                operation.lifecycle_status,
                normalize_aware(environment.lease_expires_at),
            )
        if environment.lifecycle_status not in {"ready", "running"}:
            raise LifecycleStateError("Environment cannot be stopped from its current state.")
        if environment.provider_id is None:
            raise LifecycleStateError("Environment has no provider identifier.")
        self._transition_environment(environment, "stopping")
        self._transition_operation(operation, "queued")
        self.db.commit()

        self._transition_operation(operation, "running")
        self._record_event(session.id, environment.id, "stop_requested", "administrator" if administrator else "learner", str(user_id), key)
        try:
            result = self.provider.stop(EnvironmentRequest(environment.provider_id, session.id))
        except RuntimeProviderError as error:
            code = str(error)[:64]
            self._transition_environment(environment, "failed", code)
            self._transition_operation(operation, "failed", code)
            self._record_event(session.id, environment.id, "operation_failed", "runtime", "fake-provider", key, {"safe_error_code": code})
            self.db.commit()
            raise

        if result.status != "stopped":
            code = "PROVIDER_INVALID_STOP_STATE"
            self._transition_environment(environment, "failed", code)
            self._transition_operation(operation, "failed", code)
            self.db.commit()
            raise RuntimeProviderError(code)
        if result.owned_by_session_id != session.id or result.provider_id != environment.provider_id:
            code = "PROVIDER_OWNERSHIP_MISMATCH"
            self._transition_environment(environment, "failed", code)
            self._transition_operation(operation, "failed", code)
            self.db.commit()
            raise RuntimeProviderError(code)
        self._transition_environment(environment, "stopped")
        environment.stopped_at = utcnow()
        environment.failure_code = None
        self._transition_operation(operation, "succeeded")
        self._record_event(session.id, environment.id, "stop_completed", "runtime", "fake-provider", key)
        self.db.commit()
        return LifecycleResult(session.id, "stopped", "succeeded", normalize_aware(environment.lease_expires_at))

    def reset(self, user_id: int, session_id: int, idempotency_key: str | None = None, administrator: bool = False) -> LifecycleResult:
        session = self._authorize_session(user_id, session_id, administrator)
        environment = self._get_environment(session_id)
        key = scoped_idempotency_key(
            "reset",
            session.user_id,
            session.id,
            idempotency_key,
        )
        operation = self._create_operation(session.id, environment.id, "reset", key)
        if operation.lifecycle_status == "succeeded":
            return LifecycleResult(session.id, environment.lifecycle_status, "succeeded", normalize_aware(environment.lease_expires_at))
        if operation.lifecycle_status in {"queued", "running"} or (
            operation.lifecycle_status == "pending"
            and not getattr(operation, "_just_created", False)
        ):
            return LifecycleResult(
                session.id,
                environment.lifecycle_status,
                operation.lifecycle_status,
                normalize_aware(environment.lease_expires_at),
            )
        if environment.lifecycle_status not in {"running", "ready", "stopped"}:
            raise LifecycleStateError("Environment cannot be reset from its current state.")
        if environment.provider_id is None:
            raise LifecycleStateError("Environment has no provider identifier.")

        self._transition_environment(environment, "resetting")
        self._transition_operation(operation, "queued")
        self.db.commit()
        self._transition_operation(operation, "running")
        self._record_event(session.id, environment.id, "reset_requested", "administrator" if administrator else "learner", str(user_id), key)
        try:
            reset_manifest = json.loads(session.release.manifest_snapshot) if session.release else {}
            reset_request = EnvironmentRequest(
                environment.provider_id,
                session.id,
                target_specs=build_target_specs(reset_manifest) if reset_manifest else (),
                resource_limits={
                    **reset_manifest["resource_limits"],
                    "duration_minutes": reset_manifest["session_lease"]["duration_minutes"],
                } if reset_manifest else {},
                release_id=session.release.id if session.release else 0,
                release_digest=session.release.manifest_digest if session.release else "",
                user_id=session.user_id,
            )
            result = self.provider.reset(reset_request)
        except RuntimeProviderError as error:
            code = str(error)[:64]
            self._transition_environment(environment, "failed", code)
            self._transition_operation(operation, "failed", code)
            self._record_event(session.id, environment.id, "operation_failed", "runtime", "fake-provider", key, {"safe_error_code": code})
            self.db.commit()
            raise

        if result.status not in {"ready", "running"}:
            code = "PROVIDER_INVALID_RESET_STATE"
            self._transition_environment(environment, "failed", code)
            self._transition_operation(operation, "failed", code)
            self.db.commit()
            raise RuntimeProviderError(code)
        if result.owned_by_session_id != session.id or result.provider_id != environment.provider_id:
            code = "PROVIDER_OWNERSHIP_MISMATCH"
            self._transition_environment(environment, "failed", code)
            self._transition_operation(operation, "failed", code)
            self.db.commit()
            raise RuntimeProviderError(code)
        self._transition_environment(environment, "provisioning")
        self._transition_environment(environment, "ready")
        self._transition_environment(environment, "running")
        environment.failure_code = None
        environment.stopped_at = None
        self._transition_operation(operation, "succeeded")
        self._record_event(session.id, environment.id, "reset_completed", "runtime", "fake-provider", key)
        self.db.commit()
        return LifecycleResult(session.id, "running", "succeeded", normalize_aware(environment.lease_expires_at))

    def destroy(self, user_id: int, session_id: int, idempotency_key: str | None = None, administrator: bool = False) -> LifecycleResult:
        session = self._authorize_session(user_id, session_id, administrator)
        environment = self._get_environment(session_id)
        if environment.lifecycle_status == "cleaned":
            return LifecycleResult(session.id, "cleaned", "succeeded", normalize_aware(environment.lease_expires_at))
        key = scoped_idempotency_key(
            "destroy",
            session.user_id,
            session.id,
            idempotency_key,
        )
        operation = self._create_operation(session.id, environment.id, "destroy", key)
        if operation.lifecycle_status == "succeeded":
            return LifecycleResult(session.id, "cleaned", "succeeded", normalize_aware(environment.lease_expires_at))
        if operation.lifecycle_status in {"queued", "running"} or (
            operation.lifecycle_status == "pending"
            and not getattr(operation, "_just_created", False)
        ):
            return LifecycleResult(
                session.id,
                environment.lifecycle_status,
                operation.lifecycle_status,
                normalize_aware(environment.lease_expires_at),
            )

        if environment.lifecycle_status not in {"running", "ready", "stopped", "expired", "failed", "cleaning"}:
            raise LifecycleStateError("Environment cannot be destroyed from its current state.")
        if environment.lifecycle_status == "expired":
            self._transition_environment(environment, "cleaning")
        elif environment.lifecycle_status != "cleaning":
            self._transition_environment(environment, "cleaning")
        self._transition_operation(operation, "queued")
        self.db.commit()
        self._transition_operation(operation, "running")
        try:
            if environment.provider_id is not None:
                destroy_result = self.provider.destroy(
                    EnvironmentRequest(environment.provider_id, session.id)
                )
                if (
                    destroy_result.status != "cleaned"
                    or destroy_result.owned_by_session_id != session.id
                ):
                    code = "PROVIDER_INVALID_DESTROY_STATE"
                    environment.failure_code = code
                    self._transition_operation(operation, "failed", code)
                    self._record_event(
                        session.id,
                        environment.id,
                        "operation_failed",
                        "runtime",
                        "fake-provider",
                        key,
                        {"safe_error_code": code},
                    )
                    self.db.commit()
                    raise RuntimeProviderError(code)
        except RuntimeProviderError as error:
            code = str(error)[:64]
            if code == "PROVIDER_ENVIRONMENT_NOT_FOUND":
                pass
            else:
                environment.failure_code = code
                self._transition_operation(operation, "failed", code)
                self._record_event(session.id, environment.id, "operation_failed", "runtime", "fake-provider", key, {"safe_error_code": code})
                self.db.commit()
                raise

        environment.provider_id = None
        environment.destroyed_at = utcnow()
        environment.lease_expires_at = None
        environment.failure_code = None
        self._transition_environment(environment, "cleaned")
        self._transition_operation(operation, "succeeded")
        self._record_event(session.id, environment.id, "cleanup_completed", "runtime", "fake-provider", key)
        self.db.commit()
        return LifecycleResult(session.id, "cleaned", "succeeded", None)

    def expire(self, user_id: int, session_id: int, administrator: bool = False) -> LifecycleResult:
        session = self._authorize_session(user_id, session_id, administrator)
        environment = self._get_environment(session_id)
        if environment.lifecycle_status == "cleaned":
            return LifecycleResult(session.id, "cleaned", "succeeded", None)
        if environment.lifecycle_status not in {"running", "ready", "stopped", "expired"}:
            raise LifecycleStateError("Environment cannot expire from its current state.")
        if environment.lifecycle_status != "expired":
            self._transition_environment(environment, "expired")
        session.status = "expired"
        self._record_event(session.id, environment.id, "lease_expired", "runtime", "fake-provider")
        self.db.commit()
        return self.destroy(user_id, session_id, idempotency_key=f"cleanup:{session_id}", administrator=administrator)

    def expire_if_due(self, user_id: int, session_id: int, administrator: bool = False) -> LifecycleResult | None:
        session = self._authorize_session(user_id, session_id, administrator)
        environment = self._get_environment(session_id)
        lease = normalize_aware(environment.lease_expires_at)
        if lease is None or lease > utcnow():
            return None
        return self.expire(user_id, session_id, administrator)

    def extend_lease(
        self,
        user_id: int,
        session_id: int,
        minutes: int,
        administrator: bool = False,
    ) -> LifecycleResult:
        with self._lease_lock:
            return self._extend_lease_unlocked(
                user_id,
                session_id,
                minutes,
                administrator,
            )

    def _extend_lease_unlocked(
        self,
        user_id: int,
        session_id: int,
        minutes: int,
        administrator: bool = False,
    ) -> LifecycleResult:
        session = self._authorize_session(user_id, session_id, administrator)
        environment = self._get_environment(session_id)
        if session.release is None:
            raise LifecycleLeaseError("Historical sessions cannot receive a runtime lease.")
        if environment.lifecycle_status not in {"ready", "running", "stopped"}:
            raise LifecycleLeaseError("Lease cannot be extended while environment is unavailable.")
        if minutes < 1:
            raise LifecycleLeaseError("Lease extension must be at least 1 minute.")

        _, max_extensions, configured_extension_minutes = self._lease_manifest(session.release)
        if minutes > configured_extension_minutes:
            raise LifecycleLeaseError(
                f"Lease extension cannot exceed {configured_extension_minutes} minutes."
            )
        extension_count = int(environment.lease_extension_count or 0)
        if extension_count >= max_extensions:
            raise LifecycleLeaseError(
                f"Maximum lease extensions ({max_extensions}) exceeded."
            )

        current_lease = normalize_aware(environment.lease_expires_at)
        base = current_lease if current_lease and current_lease > utcnow() else utcnow()
        new_lease = base + timedelta(minutes=minutes)
        environment.lease_expires_at = new_lease
        environment.lease_extension_count = extension_count + 1
        environment.updated_at = utcnow()
        self._record_event(
            session.id,
            environment.id,
            "lease_extended",
            "administrator" if administrator else "learner",
            str(user_id),
            f"lease-extension:{session.id}:{extension_count + 1}",
            {"minutes": minutes, "lease_expires_at": new_lease.isoformat()},
        )
        self.db.commit()
        return LifecycleResult(session.id, environment.lifecycle_status, "succeeded", new_lease)

    def retry_failed_operation(
        self,
        user_id: int,
        operation_id: int,
        administrator: bool = False,
    ) -> LifecycleResult:
        operation = self.db.get(LabOperation, operation_id)
        if operation is None:
            raise LabSessionNotFoundError("Lab operation not found.")
        if not administrator:
            session = self._authorize_session(user_id, operation.session_id)
        if operation.lifecycle_status != "failed":
            raise LifecycleStateError("Only failed operations can be retried.")
        if operation.retry_count >= self.max_retries:
            raise LifecycleStateError("Maximum bounded retries exceeded.")

        if operation.operation_type == "provision":
            environment = self.db.query(LabEnvironment).filter(
                LabEnvironment.session_id == operation.session_id
            ).first()
            session = self.db.get(LabSession, operation.session_id)
            if environment is None or session is None:
                raise LabSessionNotFoundError("Lab session or environment not found.")
            operation.lifecycle_status = "pending"
            operation.updated_at = utcnow()
            self.db.commit()
            return self._execute_provision_retry(session, environment, operation)

        operation.retry_count += 1
        operation.updated_at = utcnow()
        environment = self.db.query(LabEnvironment).filter(
            LabEnvironment.session_id == operation.session_id
        ).first()
        if environment is not None and environment.lifecycle_status == "failed":
            if operation.operation_type in {"stop", "reset"}:
                environment.lifecycle_status = "running"
            elif operation.operation_type == "destroy":
                environment.lifecycle_status = "cleaning"
            environment.updated_at = utcnow()
        self.db.commit()

        if operation.operation_type == "stop":
            return self.stop(user_id, operation.session_id, idempotency_key=None, administrator=administrator)
        if operation.operation_type == "reset":
            return self.reset(user_id, operation.session_id, idempotency_key=None, administrator=administrator)
        if operation.operation_type == "destroy":
            return self.destroy(user_id, operation.session_id, idempotency_key=None, administrator=administrator)
        if operation.operation_type == "provision":
            session = self.db.get(LabSession, operation.session_id)
            return self.start(
                user_id=session.user_id,
                lab_id=session.lab_id,
                release_id=session.release_id,
                idempotency_key=operation.idempotency_key,
                administrator=administrator,
            )
        raise LifecycleStateError("Unsupported failed operation type.")


class ReconciliationService:
    def __init__(self, db: Session, provider: RuntimeProvider) -> None:
        self.db = db
        self.provider = provider

    def reconcile(self, stuck_seconds: int = 300) -> dict:
        findings: list[dict] = []
        db_envs = self.db.query(LabEnvironment).all()
        db_by_provider: dict[str, LabEnvironment] = {
            environment.provider_id: environment
            for environment in db_envs
            if environment.provider_id
        }

        for environment in db_envs:
            if environment.provider_id is None:
                continue
            try:
                result = self.provider.inspect(
                    EnvironmentRequest(environment.provider_id, environment.session_id)
                )
            except RuntimeProviderError as error:
                findings.append({
                    "session_id": environment.session_id,
                    "environment_id": environment.id,
                    "issue": "database_environment_without_provider",
                    "safe_error_code": str(error)[:64],
                })
                if environment.lifecycle_status not in {"cleaned", "failed"}:
                    environment.lifecycle_status = "failed"
                    environment.failure_code = str(error)[:64]
                    environment.updated_at = utcnow()
                continue

            if result.status == "stopped" and environment.lifecycle_status == "running":
                findings.append({
                    "session_id": environment.session_id,
                    "environment_id": environment.id,
                    "issue": "stopped_environment_marked_running",
                    "recovered": True,
                })
                environment.lifecycle_status = "stopped"
                environment.stopped_at = utcnow()
                environment.updated_at = utcnow()

            lease = normalize_aware(environment.lease_expires_at)
            if lease is not None and lease <= utcnow() and environment.lifecycle_status not in {"expired", "cleaning", "cleaned"}:
                findings.append({
                    "session_id": environment.session_id,
                    "environment_id": environment.id,
                    "issue": "expired_environment_still_active",
                    "recovered": False,
                })

        for provider_environment in self.provider.list_environments():
            if provider_environment.provider_id not in db_by_provider:
                findings.append({
                    "provider_id": provider_environment.provider_id,
                    "issue": "provider_environment_without_database_record",
                    "owned_by_session_id": provider_environment.owned_by_session_id,
                    "recovery": "reported_only_no_automatic_destroy",
                })

        cutoff = utcnow() - timedelta(seconds=max(1, stuck_seconds))
        for environment in db_envs:
            if (
                environment.lifecycle_status in {
                    "provisioning",
                    "stopping",
                    "resetting",
                    "cleaning",
                }
                and normalize_aware(environment.updated_at) is not None
                and normalize_aware(environment.updated_at) <= cutoff
            ):
                stuck_status = environment.lifecycle_status
                findings.append({
                    "session_id": environment.session_id,
                    "environment_id": environment.id,
                    "issue": f"environment_stuck_in_{stuck_status}",
                    "recovered": False,
                })
                environment.lifecycle_status = "failed"
                environment.failure_code = f"{stuck_status.upper()}_STUCK"
                environment.updated_at = utcnow()
                interrupted = (
                    self.db.query(LabOperation)
                    .filter(
                        LabOperation.session_id == environment.session_id,
                        LabOperation.lifecycle_status.in_(("pending", "queued", "running")),
                    )
                    .order_by(LabOperation.id.desc())
                    .first()
                )
                if interrupted is not None:
                    interrupted.lifecycle_status = "failed"
                    interrupted.sanitized_error_code = f"{stuck_status.upper()}_STUCK"
                    interrupted.updated_at = utcnow()

        self.db.commit()
        return {
            "findings": findings,
            "finding_count": len(findings),
            "recovery_policy": "No unknown provider environment is destroyed automatically.",
        }
