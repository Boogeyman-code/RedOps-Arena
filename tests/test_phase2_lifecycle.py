import copy
from datetime import datetime, timedelta, timezone
import hashlib
from pathlib import Path
import shutil
import sqlite3
import tempfile

from alembic import command
from alembic.config import Config

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

from backend.app import app
from backend.models.lab import (
    Lab,
    LabEnvironment,
    LabEvidence,
    LabFinding,
    LabOperation,
    LabSession,
)
from backend.models.user import User
from backend.security import hash_password
from backend.config import settings
from backend.lab_engine.runtime import (
    EnvironmentRequest,
    FakeRuntimeProvider,
    HealthCheckRequest,
    ProvisionRequest,
)
from backend.lab_engine.services.lab_service import (
    create_draft_release,
    publish_release,
)
from backend.lab_engine.services.lifecycle_service import (
    LifecycleService,
    ReconciliationService,
    scoped_idempotency_key,
)
from backend.lab_engine.services.exceptions import (
    LifecycleLeaseError,
    LifecycleStateError,
    RuntimeProviderError,
    LabSessionNotFoundError,
    LifecycleIdempotencyConflict,
    RuntimeProviderTimeoutError,
)


def valid_manifest(slug: str) -> dict:
    digest = "sha256:" + ("a" * 64)
    return {
        "manifest_schema_version": "1",
        "lab": {
            "slug": slug,
            "title": "Phase 2 Test Lab",
            "description": "A lifecycle test lab manifest.",
        },
        "release_version": "1.0.0",
        "experience_mode": "individual",
        "public_access": "authenticated",
        "targets": [
            {
                "service_key": "web",
                "image_reference": f"redops.local/redops-labs/web:1@{digest}",
                "image_digest": digest,
                "internal_ports": [8080],
                "health_check": {
                    "protocol": "http",
                    "path": "/health",
                    "port": 8080,
                    "interval_seconds": 10,
                    "timeout_seconds": 2,
                    "failures_before_unhealthy": 3,
                },
                "startup_order": 0,
            }
        ],
        "scope_entries": [
            {
                "service_key": "web",
                "host_alias": "lab.test",
                "ports": [8080],
                "allowed_paths": ["/", "/login"],
            }
        ],
        "registered_validators": [
            {"validator_id": "harmless_marker", "validator_version": "1"}
        ],
        "objectives": [
            {
                "objective_id": "visible_check",
                "title": "Visible lifecycle check",
                "description": "A harmless lifecycle objective.",
                "visibility": "visible",
                "validator_id": "harmless_marker",
                "validator_version": "1",
                "validator_config": {"marker": "pass"},
                "points": 100,
            }
        ],
        "hints": [],
        "resource_limits": {
            "cpu_millis": 1000,
            "memory_mb": 1024,
            "storage_mb": 1024,
            "pids": 128,
            "container_count": 1,
            "egress_allowed": False,
        },
        "session_lease": {
            "duration_minutes": 60,
            "max_extensions": 2,
            "extension_minutes": 30,
        },
    }


def create_user(db, username="phase2_user", role="student"):
    user = User(
        username=username,
        email=f"{username}@example.com",
        password_hash=hash_password("test-password-123"),
        role=role,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def create_released_lab(db, slug="phase2-lab"):
    lab = Lab(
        slug=slug,
        title="Phase 2 Test Lab",
        description="A fake lifecycle test lab.",
        status="draft",
    )
    db.add(lab)
    db.commit()
    db.refresh(lab)
    release = create_draft_release(db, lab.id, valid_manifest(slug))
    lab.status = "published"
    db.commit()
    return lab, publish_release(db, release.id)


def provision_request(session_id=1, release_id=1):
    return ProvisionRequest(
        session_id=session_id,
        release_id=release_id,
        release_digest="sha256:" + ("a" * 64),
        target_service_keys=("web",),
        resource_limits={
            "cpu_millis": 1000,
            "memory_mb": 1024,
            "storage_mb": 1024,
            "pids": 128,
            "container_count": 1,
            "egress_allowed": False,
        },
    )


def test_fake_provider_lifecycle(db_session):
    provider = FakeRuntimeProvider()
    provisioned = provider.provision(provision_request())
    assert provisioned.status == "running"
    assert provisioned.provider_id == "fake-env-1-1"
    assert provisioned.fake_target_url.startswith("fake://")

    inspected = provider.inspect(EnvironmentRequest(provisioned.provider_id, 1))
    assert inspected.status == "running"
    health = provider.health_check(HealthCheckRequest(provisioned.provider_id, 1))
    assert health.healthy is True

    stopped = provider.stop(EnvironmentRequest(provisioned.provider_id, 1))
    assert stopped.status == "stopped"
    reset = provider.reset(EnvironmentRequest(provisioned.provider_id, 1))
    assert reset.status == "running"
    destroyed = provider.destroy(EnvironmentRequest(provisioned.provider_id, 1))
    assert destroyed.status == "cleaned"

    with pytest.raises(RuntimeProviderError, match="PROVIDER_ENVIRONMENT_NOT_FOUND"):
        provider.inspect(EnvironmentRequest(provisioned.provider_id, 1))


@pytest.mark.parametrize(
    ("operation", "code"),
    [
        ("provision", "INJECTED_PROVISION_FAILURE"),
        ("inspect", "INJECTED_INSPECT_FAILURE"),
        ("health_check", "INJECTED_HEALTH_FAILURE"),
        ("stop", "INJECTED_STOP_FAILURE"),
        ("reset", "INJECTED_RESET_FAILURE"),
        ("destroy", "INJECTED_DESTROY_FAILURE"),
    ],
)
def test_fake_provider_injected_failures(operation, code):
    provider = FakeRuntimeProvider()
    request = provision_request()
    provisioned = provider.provision(request)
    provider.fail_next(operation, code)

    with pytest.raises(RuntimeProviderError, match=code):
        if operation == "provision":
            provider.provision(request)
        elif operation == "inspect":
            provider.inspect(EnvironmentRequest(provisioned.provider_id, 1))
        elif operation == "health_check":
            provider.health_check(HealthCheckRequest(provisioned.provider_id, 1))
        elif operation == "stop":
            provider.stop(EnvironmentRequest(provisioned.provider_id, 1))
        elif operation == "reset":
            provider.reset(EnvironmentRequest(provisioned.provider_id, 1))
        else:
            provider.destroy(EnvironmentRequest(provisioned.provider_id, 1))


def test_lifecycle_start_idempotency_and_duplicate_operation(db_session):
    user = create_user(db_session)
    lab, release = create_released_lab(db_session)
    provider = FakeRuntimeProvider()
    service = LifecycleService(db_session, provider)

    first = service.start(user.id, lab.id, release.id, "phase2-start-key")
    second = service.start(user.id, lab.id, release.id, "phase2-start-key")

    assert first.session_id == second.session_id
    assert second.environment_status == "running"
    assert db_session.query(LabSession).filter(
        LabSession.user_id == user.id,
        LabSession.lab_id == lab.id,
        LabSession.release_id == release.id,
        LabSession.status == "active",
    ).count() == 1
    operations = db_session.query(LabOperation).filter(
        LabOperation.operation_type == "provision",
        LabOperation.session_id == first.session_id,
    ).all()
    assert len(operations) == 1


def test_lifecycle_stop_reset_destroy_and_invalid_transition(db_session):
    user = create_user(db_session)
    lab, release = create_released_lab(db_session)
    provider = FakeRuntimeProvider()
    service = LifecycleService(db_session, provider)
    started = service.start(user.id, lab.id, release.id)
    session_id = started.session_id

    stopped = service.stop(user.id, session_id)
    assert stopped.environment_status == "stopped"
    stopped_again = service.stop(user.id, session_id)
    assert stopped_again.environment_status == "stopped"

    reset = service.reset(user.id, session_id)
    assert reset.environment_status == "running"
    destroyed = service.destroy(user.id, session_id)
    assert destroyed.environment_status == "cleaned"
    destroyed_again = service.destroy(user.id, session_id)
    assert destroyed_again.environment_status == "cleaned"

    with pytest.raises(LifecycleStateError):
        service.stop(user.id, session_id)


def test_reset_preserves_findings_and_evidence(db_session):
    user = create_user(db_session)
    lab, release = create_released_lab(db_session)
    service = LifecycleService(db_session, FakeRuntimeProvider())
    started = service.start(user.id, lab.id, release.id)

    finding = LabFinding(
        session_id=started.session_id,
        title="Preserved finding",
        description="Findings survive reset.",
        severity="medium",
    )
    db_session.add(finding)
    db_session.flush()
    evidence = LabEvidence(
        session_id=started.session_id,
        finding_id=finding.id,
        evidence_type="text",
        private_storage_key="private/phase2/evidence.txt",
        sha256_digest="0" * 64,
        byte_size=12,
        content_type="text/plain",
    )
    db_session.add(evidence)
    db_session.commit()

    result = service.reset(user.id, started.session_id)
    assert result.environment_status == "running"
    assert db_session.query(LabFinding).filter_by(session_id=started.session_id).count() == 1
    assert db_session.query(LabEvidence).filter_by(session_id=started.session_id).count() == 1


def test_lease_expiry_extension_boundaries_and_cleanup(db_session):
    user = create_user(db_session)
    lab, release = create_released_lab(db_session)
    service = LifecycleService(db_session, FakeRuntimeProvider())
    started = service.start(user.id, lab.id, release.id)

    environment = db_session.query(LabEnvironment).filter_by(session_id=started.session_id).first()
    original_lease = environment.lease_expires_at
    if original_lease.tzinfo is None:
        original_lease = original_lease.replace(tzinfo=timezone.utc)

    extended = service.extend_lease(user.id, started.session_id, 30)
    assert extended.lease_expires_at > original_lease

    service.extend_lease(user.id, started.session_id, 30)
    with pytest.raises(LifecycleLeaseError, match="Maximum"):
        service.extend_lease(user.id, started.session_id, 30)

    environment.created_at = datetime.now(timezone.utc) - timedelta(days=1)
    environment.lease_expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
    db_session.commit()
    expired = service.expire_if_due(user_id=user.id, session_id=started.session_id)
    assert expired is not None
    assert expired.environment_status == "cleaned"


def test_provider_failure_marks_operation_failed_and_retry_is_bounded(db_session):
    user = create_user(db_session)
    lab, release = create_released_lab(db_session)
    provider = FakeRuntimeProvider()
    provider.fail_next("provision", "INJECTED_PROVISION_FAILURE")
    service = LifecycleService(db_session, provider)

    with pytest.raises(RuntimeProviderError, match="INJECTED_PROVISION_FAILURE"):
        service.start(user.id, lab.id, release.id)

    session = db_session.query(LabSession).filter_by(user_id=user.id).first()
    operation = db_session.query(LabOperation).filter_by(session_id=session.id).first()
    assert operation.lifecycle_status == "failed"
    assert operation.sanitized_error_code == "INJECTED_PROVISION_FAILURE"

    provider.fail_next("provision", "INJECTED_PROVISION_FAILURE_2")
    with pytest.raises(RuntimeProviderError):
        service.retry_failed_operation(user.id, operation.id)
    assert db_session.get(LabOperation, operation.id).retry_count == 1


def test_reconciliation_detects_missing_and_stopped_provider_state(db_session):
    user = create_user(db_session)
    lab, release = create_released_lab(db_session)
    provider = FakeRuntimeProvider()
    service = LifecycleService(db_session, provider)
    started = service.start(user.id, lab.id, release.id)
    session = db_session.get(LabSession, started.session_id)
    environment = session.environment

    provider.stop(
        EnvironmentRequest(environment.provider_id, session.id)
    )
    report = ReconciliationService(db_session, provider).reconcile()
    stopped_findings = [
        finding for finding in report["findings"]
        if finding.get("issue") == "stopped_environment_marked_running"
    ]
    assert stopped_findings
    assert environment.lifecycle_status == "stopped"

    provider.stop(EnvironmentRequest(environment.provider_id, session.id))
    provider.destroy(EnvironmentRequest(environment.provider_id, session.id))
    environment.provider_id = "missing-fake-provider"
    db_session.commit()
    report = ReconciliationService(db_session, provider).reconcile()
    assert any(
        finding["issue"] == "database_environment_without_provider"
        for finding in report["findings"]
    )


@pytest.mark.parametrize(
    ("operation", "invoke"),
    [
        ("stop", lambda service, user_id, session_id: service.stop(user_id, session_id)),
        ("reset", lambda service, user_id, session_id: service.reset(user_id, session_id)),
        ("destroy", lambda service, user_id, session_id: service.destroy(user_id, session_id)),
    ],
)
def test_lifecycle_provider_failure_operations(db_session, operation, invoke):
    user = create_user(db_session)
    lab, release = create_released_lab(db_session)
    provider = FakeRuntimeProvider()
    service = LifecycleService(db_session, provider)
    started = service.start(user.id, lab.id, release.id)

    code = f"INJECTED_{operation.upper()}_FAILURE"
    provider.fail_next(operation, code)
    with pytest.raises(RuntimeProviderError, match=code):
        invoke(service, user.id, started.session_id)

    operation_row = (
        db_session.query(LabOperation)
        .filter(
            LabOperation.session_id == started.session_id,
            LabOperation.operation_type == operation,
        )
        .order_by(LabOperation.id.desc())
        .first()
    )
    assert operation_row is not None
    assert operation_row.lifecycle_status == "failed"
    assert operation_row.sanitized_error_code == code


def test_concurrent_active_release_session_is_uniquely_protected(db_session):
    user = create_user(db_session)
    lab, release = create_released_lab(db_session)

    first = LabSession(
        user_id=user.id,
        lab_id=lab.id,
        release_id=release.id,
        status="active",
    )
    second = LabSession(
        user_id=user.id,
        lab_id=lab.id,
        release_id=release.id,
        status="active",
    )
    db_session.add(first)
    db_session.commit()
    db_session.add(second)
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_lifecycle_session_authorization_rejects_other_owner(db_session):
    owner = create_user(db_session, "phase2_owner")
    other = create_user(db_session, "phase2_other")
    lab, release = create_released_lab(db_session)
    service = LifecycleService(db_session, FakeRuntimeProvider())
    started = service.start(owner.id, lab.id, release.id)

    with pytest.raises(LabSessionNotFoundError, match="Lab session not found"):
        service.stop(other.id, started.session_id)


def test_lifecycle_api_owner_authorization(client, db_session):
    password = "test-admin-password-123"
    admin = User(
        username="phase2_admin",
        email="phase2_admin@example.com",
        password_hash=hash_password(password),
        role="admin",
    )
    db_session.add(admin)
    db_session.commit()

    csrf = client.get("/api/auth/csrf").json()["csrf_token"]
    login = client.post(
        "/api/auth/login",
        headers={"X-CSRF-Token": csrf},
        json={"identifier": "phase2_admin", "password": password},
    )
    assert login.status_code == 200
    csrf = login.json()["csrf_token"]

    lab_response = client.post(
        "/api/labs/",
        headers={"X-CSRF-Token": csrf},
        json={
            "slug": "phase2-api-lab",
            "title": "Phase 2 API Lab",
            "description": "A lifecycle API test lab.",
            "category": "Web VAPT",
            "difficulty": "beginner",
        },
    )
    assert lab_response.status_code == 201
    lab_id = lab_response.json()["id"]

    from backend.lab_engine.services.lab_service import create_draft_release, publish_release
    release = create_draft_release(db_session, lab_id, valid_manifest("phase2-api-lab"))
    published = publish_release(db_session, release.id)

    start = client.post(
        f"/api/labs/{lab_id}/releases/{published.id}/start",
        headers={"X-CSRF-Token": csrf},
        json={"idempotency_key": "phase2-api-start"},
    )
    assert start.status_code == 201
    body = start.json()
    assert body["fake_target"] is True
    assert "provider_id" not in body

    status_response = client.get(
        f"/api/labs/sessions/{body['session_id']}/lifecycle"
    )
    assert status_response.status_code == 200

    stop = client.post(
        f"/api/labs/sessions/{body['session_id']}/lifecycle/stop",
        headers={"X-CSRF-Token": csrf},
        json={},
    )
    assert stop.status_code == 200


def test_phase2_migration_preserves_disposable_copy():
    project_root = Path(__file__).resolve().parents[1]
    original_database = project_root / "database" / "redops.db"
    original_hash = hashlib.sha256(original_database.read_bytes()).hexdigest()

    with tempfile.TemporaryDirectory() as temporary_directory:
        disposable = Path(temporary_directory) / "phase2-migration.db"
        shutil.copy2(original_database, disposable)

        connection = sqlite3.connect(disposable)
        before = {}
        for table in ("users", "labs", "lab_sessions", "lab_submissions"):
            try:
                before[table] = connection.execute(
                    f'Select * From "{table}" Order By id'
                ).fetchall()
            except sqlite3.OperationalError:
                before[table] = []
        connection.close()

        old_database_url = settings.database_url
        settings.database_url = f"sqlite:///{disposable.as_posix()}"
        try:
            config = Config(str(project_root / "alembic.ini"))
            command.upgrade(config, "head")
        finally:
            settings.database_url = old_database_url

        connection = sqlite3.connect(disposable)
        after = {
            table: connection.execute(
                f'Select * From "{table}" Order By id'
            ).fetchall()
            for table in ("users", "labs", "lab_sessions", "lab_submissions")
        }
        foreign_key_violations = connection.execute(
            "PRAGMA foreign_key_check"
        ).fetchall()
        indexes = connection.execute(
            "PRAGMA index_list(lab_sessions)"
        ).fetchall()
        connection.close()

        assert after["users"] == before["users"]
        assert after["labs"] == before["labs"]
        assert after["lab_submissions"] == before["lab_submissions"]
        for before_row, after_row in zip(before["lab_sessions"], after["lab_sessions"]):
            assert before_row == after_row[:len(before_row)]
        assert foreign_key_violations == []
        assert any(row[1] == "uq_active_lab_session_release" for row in indexes)

    assert hashlib.sha256(original_database.read_bytes()).hexdigest() == original_hash


def test_phase3_cross_user_cannot_inspect_or_mutate_session(db_session):
    owner = create_user(db_session, "phase3_owner")
    other = create_user(db_session, "phase3_other")
    lab, release = create_released_lab(db_session)
    service = LifecycleService(db_session, FakeRuntimeProvider())
    started = service.start(owner.id, lab.id, release.id)

    for operation in (
        lambda: service.inspect(other.id, started.session_id),
        lambda: service.health_check(other.id, started.session_id),
        lambda: service.stop(other.id, started.session_id),
        lambda: service.reset(other.id, started.session_id),
        lambda: service.destroy(other.id, started.session_id),
        lambda: service.extend_lease(other.id, started.session_id, 1),
    ):
        with pytest.raises(LabSessionNotFoundError):
            operation()


def test_phase3_idempotency_keys_are_session_and_type_scoped(db_session):
    user = create_user(db_session)
    lab, release = create_released_lab(db_session)
    service = LifecycleService(db_session, FakeRuntimeProvider())
    first = service.start(user.id, lab.id, release.id, "shared-client-key")
    second = service.start(user.id, lab.id, release.id, "shared-client-key")
    assert first.session_id == second.session_id

    environment = db_session.query(LabEnvironment).filter_by(session_id=first.session_id).first()
    stop_key = scoped_idempotency_key("stop", user.id, first.session_id, "shared-client-key")
    reset_key = scoped_idempotency_key("reset", user.id, first.session_id, "shared-client-key")
    assert stop_key != reset_key

    operation = service._create_operation(
        first.session_id,
        environment.id,
        "stop",
        stop_key,
    )
    db_session.commit()
    with pytest.raises(LifecycleIdempotencyConflict):
        service._create_operation(
            first.session_id,
            environment.id,
            "reset",
            stop_key,
        )


def test_phase3_provider_timeout_persists_failed_operation(db_session):
    user = create_user(db_session)
    lab, release = create_released_lab(db_session)
    provider = FakeRuntimeProvider()
    provider.fail_next("provision", "PROVISION_TIMEOUT")
    service = LifecycleService(db_session, provider)

    with pytest.raises(RuntimeProviderTimeoutError, match="PROVISION_TIMEOUT"):
        service.start(user.id, lab.id, release.id)

    session = db_session.query(LabSession).filter_by(user_id=user.id).first()
    operation = (
        db_session.query(LabOperation)
        .filter_by(session_id=session.id, operation_type="provision")
        .order_by(LabOperation.id.desc())
        .first()
    )
    assert operation.lifecycle_status == "failed"
    assert operation.sanitized_error_code == "PROVISION_TIMEOUT"
    assert session.environment.lifecycle_status == "failed"


def test_phase3_retry_exhaustion_is_bounded(db_session):
    user = create_user(db_session)
    lab, release = create_released_lab(db_session)
    provider = FakeRuntimeProvider()
    provider.fail_next("provision", "PROVISION_TIMEOUT")
    service = LifecycleService(db_session, provider, max_retries=2)

    with pytest.raises(RuntimeProviderTimeoutError):
        service.start(user.id, lab.id, release.id)
    session = db_session.query(LabSession).filter_by(user_id=user.id).first()
    operation = (
        db_session.query(LabOperation)
        .filter_by(session_id=session.id, operation_type="provision")
        .order_by(LabOperation.id.desc())
        .first()
    )

    provider.fail_next("provision", "PROVISION_RETRY_FAILURE")
    with pytest.raises(RuntimeProviderError):
        service.retry_failed_operation(user.id, operation.id)

    provider.fail_next("provision", "PROVISION_RETRY_FAILURE_2")
    with pytest.raises(RuntimeProviderError):
        service.retry_failed_operation(user.id, operation.id)

    with pytest.raises(LifecycleStateError, match="Maximum"):
        service.retry_failed_operation(user.id, operation.id)


def test_phase3_concurrent_duplicate_start_returns_winner(db_session, test_engine):
    user = create_user(db_session)
    lab, release = create_released_lab(db_session)
    user_id = user.id
    lab_id = lab.id
    release_id = release.id

    TestingSessionLocal = sessionmaker(bind=test_engine)

    def start_one():
        with TestingSessionLocal() as thread_db:
            service = LifecycleService(thread_db, FakeRuntimeProvider())
            return service.start(user_id, lab_id, release_id, "concurrent-start")

    from concurrent.futures import ThreadPoolExecutor

    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = [
            executor.submit(start_one),
            executor.submit(start_one),
        ]
        results = [future.result(timeout=5) for future in futures]

    assert results[0].session_id == results[1].session_id
    assert db_session.query(LabSession).filter(
        LabSession.user_id == user.id,
        LabSession.lab_id == lab.id,
        LabSession.release_id == release.id,
        LabSession.status == "active",
    ).count() == 1


def test_phase3_concurrent_lease_extension_is_bounded(db_session, test_engine):
    user = create_user(db_session)
    lab, release = create_released_lab(db_session)
    service = LifecycleService(db_session, FakeRuntimeProvider())
    started = service.start(user.id, lab.id, release.id)
    user_id = user.id
    session_id = started.session_id

    TestingSessionLocal = sessionmaker(bind=test_engine)

    def extend():
        with TestingSessionLocal() as thread_db:
            thread_service = LifecycleService(thread_db, FakeRuntimeProvider())
            try:
                return thread_service.extend_lease(user_id, session_id, 30)
            except LifecycleLeaseError:
                return None

    from concurrent.futures import ThreadPoolExecutor

    with ThreadPoolExecutor(max_workers=3) as executor:
        results = list(executor.map(lambda _: extend(), range(4)))

    successful = [result for result in results if result is not None]
    environment = db_session.query(LabEnvironment).filter_by(session_id=session_id).first()
    assert len(successful) <= 2
    assert environment.lease_extension_count <= 2


def test_phase3_reconciliation_marks_stuck_stop_reset_and_cleanup(db_session):
    user = create_user(db_session)
    lab, release = create_released_lab(db_session)
    provider = FakeRuntimeProvider()
    service = LifecycleService(db_session, provider)
    started = service.start(user.id, lab.id, release.id)
    environment = db_session.query(LabEnvironment).filter_by(session_id=started.session_id).first()

    for status in ("stopping", "resetting", "cleaning"):
        environment.lifecycle_status = status
        environment.updated_at = datetime.now(timezone.utc) - timedelta(seconds=601)
        operation = (
            db_session.query(LabOperation)
            .filter_by(session_id=started.session_id)
            .order_by(LabOperation.id.desc())
            .first()
        )
        if operation is not None:
            operation.lifecycle_status = "running"
            operation.updated_at = environment.updated_at
        db_session.commit()

        report = ReconciliationService(db_session, provider).reconcile(stuck_seconds=300)
        assert any(
            finding["issue"] == f"environment_stuck_in_{status}"
            for finding in report["findings"]
        )
        environment.lifecycle_status = "running"
        db_session.commit()
