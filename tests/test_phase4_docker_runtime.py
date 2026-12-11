from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import pytest
import os
from datetime import datetime, timedelta, timezone
from fastapi.testclient import TestClient

from backend.lab_engine.runtime.docker_provider import DockerRuntimeProvider
from backend.lab_engine.runtime.provider import (
    EnvironmentRequest,
    HealthCheckRequest,
    ProvisionRequest,
    TargetProvisionSpec,
)
from backend.lab_engine.services.exceptions import (
    RuntimeEnvironmentNotFoundError,
    RuntimeProviderError,
)
from backend.app import app
from backend.database import get_db
from backend.models.lab import Lab, LabEnvironment, LabSession
from backend.models.user import User
from backend.security import hash_password
from backend.lab_engine.services.lab_service import (
    create_draft_release,
    publish_release,
)
from backend.lab_engine.gateway import canonicalize_gateway_path
from fastapi import HTTPException


class MockContainer:
    def __init__(self, container_id, name, labels, ip="172.18.0.2", status="created"):
        self.id = container_id
        self.name = name
        self.labels = labels
        self.status = status
        session_id = labels["redops.session_id"]
        self.attrs = {
            "Config": {"Labels": labels},
            "NetworkSettings": {
                "Networks": {
                    f"redops-session-{session_id}": {"IPAddress": ip}
                }
            },
            "State": {"Health": {"Status": "healthy"}},
        }

    def reload(self):
        self.attrs["State"] = {"Health": {"Status": "healthy"}}

    def start(self):
        self.status = "running"

    def stop(self, timeout=10):
        self.status = "exited"

    def remove(self, force=True):
        self.status = "removed"

    def stats(self, stream=False):
        return {
            "cpu_stats": {
                "cpu_usage": {"total_usage": 200},
                "system_cpu_usage": 1000,
                "online_cpus": 1,
            },
            "precpu_stats": {
                "cpu_usage": {"total_usage": 100},
                "system_cpu_usage": 500,
            },
            "memory_stats": {"usage": 1234, "limit": 1048576},
            "pids_stats": {"current": 7},
        }


class MockContainers:
    def __init__(self):
        self.items = {}

    def list(self, all=True, filters=None):
        labels_filter = []
        if filters:
            raw = filters.get("label", [])
            labels_filter = raw if isinstance(raw, list) else [raw]
        result = []
        for container in self.items.values():
            if container.status == "removed":
                continue
            if all or container.status == "running":
                if any(
                    label.split("=")[0] in container.labels
                    and (
                        "=" not in label
                        or container.labels.get(label.split("=")[0]) == label.split("=", 1)[1]
                    )
                    for label in labels_filter
                ) or not labels_filter:
                    result.append(container)
        return result

    def get(self, key):
        for container in self.items.values():
            if container.id == key or container.name == key:
                return container
        raise KeyError(key)

    def run(self, image, **kwargs):
        labels = kwargs["labels"]
        session_id = int(labels["redops.session_id"])
        service_key = labels["redops.service_key"]
        container = MockContainer(
            container_id=f"docker-{session_id}-{service_key}",
            name=kwargs["name"],
            labels=labels,
        )
        self.items[container.id] = container
        return container


class MockNetwork:
    def __init__(self, name, labels=None):
        self.name = name
        self.labels = labels or {}

    def remove(self):
        return None


class MockNetworks:
    def __init__(self):
        self.items = {}

    def get(self, name):
        if name not in self.items:
            raise KeyError(name)
        return self.items[name]

    def create(self, name, driver, internal, check_duplicate, labels):
        network = MockNetwork(name, labels)
        self.items[name] = network
        return network


class MockImages:
    def get(self, image_reference):
        if "@sha256:" not in image_reference:
            raise KeyError(image_reference)
        return SimpleNamespace(tags=[image_reference])


class MockDockerClient:
    def __init__(self):
        self.containers = MockContainers()
        self.networks = MockNetworks()
        self.images = MockImages()


def target_spec():
    digest = "sha256:" + ("a" * 64)
    return TargetProvisionSpec(
        service_key="web",
        image_reference=f"redops.local/redops-labs/web:1@{digest}",
        image_digest=digest,
        internal_ports=(8080,),
        health_check={
            "protocol": "http",
            "path": "/health",
            "port": 8080,
            "interval_seconds": 10,
            "timeout_seconds": 2,
            "failures_before_unhealthy": 3,
        },
    )


def provision_request():
    return ProvisionRequest(
        session_id=101,
        release_id=7,
        release_digest="sha256:" + ("b" * 64),
        target_service_keys=("web",),
        resource_limits={
            "cpu_millis": 1000,
            "memory_mb": 1024,
            "storage_mb": 1024,
            "pids": 128,
            "container_count": 1,
            "egress_allowed": False,
        },
        target_specs=(target_spec(),),
        user_id=42,
    )


def test_docker_provider_initialization_and_secure_provision():
    client = MockDockerClient()
    provider = DockerRuntimeProvider(
        client=client,
        max_concurrent_envs=2,
        max_user_envs=2,
        read_only_rootfs=True,
        default_user="65532:65532",
    )
    result = provider.provision(provision_request())

    assert result.status == "running"
    assert result.owned_by_session_id == 101
    assert result.provider_id == "docker-101-web"
    assert result.internal_endpoints["web"].startswith("http://172.")

    container = client.containers.items[result.provider_id]
    assert container.labels["redops.managed"] == "true"
    assert container.labels["redops.owner_user_id"] == "42"
    assert container.labels["redops.session_id"] == "101"

    network = client.networks.items["redops-session-101"]
    assert network.labels["redops.owner_user_id"] == "42"


def test_docker_provider_applies_resource_and_security_limits(monkeypatch):
    client = MockDockerClient()
    provider = DockerRuntimeProvider(client=client)
    captured = {}

    original_run = client.containers.run

    def capture_run(image, **kwargs):
        captured.update(kwargs)
        return original_run(image, **kwargs)

    monkeypatch.setattr(client.containers, "run", capture_run)
    provider.provision(provision_request())

    assert captured["user"] == "65532:65532"
    assert captured["cap_drop"] == ["ALL"]
    assert captured["security_opt"] == ["no-new-privileges:true"]
    assert captured["privileged"] is False
    assert captured["read_only"] is True
    assert captured["mem_limit"] == "1024m"
    assert captured["nano_cpus"] == 1_000_000_000
    assert captured["pids_limit"] == 128
    assert captured["storage_opt"] == {"size": "1024m"}
    assert "ports" in captured
    assert captured["ports"] is None
    assert "/var/run/docker.sock" not in str(captured)


def test_docker_provider_health_stop_reset_destroy_usage():
    client = MockDockerClient()
    provider = DockerRuntimeProvider(client=client)
    provisioned = provider.provision(provision_request())
    request = EnvironmentRequest(provisioned.provider_id, 101)

    health = provider.health_check(
        HealthCheckRequest(provisioned.provider_id, 101)
    )
    assert health.healthy is True

    stopped = provider.stop(request)
    assert stopped.status == "stopped"

    reset_request = EnvironmentRequest(
        provisioned.provider_id,
        101,
        target_specs=(target_spec(),),
        resource_limits=provision_request().resource_limits,
        release_id=7,
        release_digest=provision_request().release_digest,
        user_id=42,
    )
    reset = provider.reset(reset_request)
    assert reset.status == "running"

    usage = provider.inspect_resource_usage(reset_request)
    assert usage.cpu_percent >= 0
    assert usage.memory_usage_bytes == 1234
    assert usage.pids == 7

    destroyed = provider.destroy(reset_request)
    assert destroyed.status == "cleaned"
    with pytest.raises(RuntimeEnvironmentNotFoundError):
        provider.inspect(reset_request)


def test_docker_provider_rejects_unapproved_image_and_cross_session_ownership():
    client = MockDockerClient()
    provider = DockerRuntimeProvider(client=client)
    bad = provision_request()
    bad_target = target_spec()
    object.__setattr__(
        bad_target,
        "image_reference",
        "docker.io/library/nginx:latest",
    )
    object.__setattr__(
        bad_target,
        "image_digest",
        "sha256:" + ("c" * 64),
    )
    bad = ProvisionRequest(
        session_id=bad.session_id,
        release_id=bad.release_id,
        release_digest=bad.release_digest,
        target_service_keys=bad.target_service_keys,
        resource_limits=bad.resource_limits,
        target_specs=(bad_target,),
        user_id=bad.user_id,
    )
    with pytest.raises(RuntimeProviderError, match="UNAPPROVED_LAB_IMAGE"):
        provider.provision(bad)

    good = provider.provision(provision_request())
    wrong = EnvironmentRequest(good.provider_id, 999)
    with pytest.raises(RuntimeProviderError, match="PROVIDER_OWNERSHIP_MISMATCH"):
        provider.inspect(wrong)


def test_docker_provider_reconciliation_lists_only_managed_resources():
    client = MockDockerClient()
    provider = DockerRuntimeProvider(client=client)
    provider.provision(provision_request())

    snapshots = provider.list_environments()
    assert len(snapshots) == 1
    assert snapshots[0].owned_by_session_id == 101


@pytest.mark.parametrize(
    "unsafe_path",
    [
        "login/../admin",
        "login/%2e%2e/admin",
        "%252e%252e/admin",
        "login\\\\..\\\\admin",
        "login/%2f..%2fadmin",
    ],
)
def test_gateway_rejects_dot_segment_and_encoded_traversal(unsafe_path):
    with pytest.raises(HTTPException):
        canonicalize_gateway_path(unsafe_path)


def test_gateway_accepts_only_canonical_in_scope_path():
    assert canonicalize_gateway_path("login") == "/login"
    assert canonicalize_gateway_path("login/user") == "/login/user"


def gateway_manifest(slug):
    digest = "sha256:" + ("d" * 64)
    return {
        "manifest_schema_version": "1",
        "lab": {
            "slug": slug,
            "title": "Gateway Test Lab",
            "description": "A gateway authorization test lab.",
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
                "objective_id": "gateway_check",
                "title": "Gateway authorization check",
                "description": "A harmless gateway authorization objective.",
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


def setup_gateway_session(db_session, owner, slug="phase4-gateway"):
    lab = Lab(
        slug=slug,
        title="Phase 4 Gateway Lab",
        description="Gateway route authorization test lab.",
        status="draft",
    )
    db_session.add(lab)
    db_session.commit()
    db_session.refresh(lab)
    release = create_draft_release(db_session, lab.id, gateway_manifest(slug))
    lab.status = "published"
    db_session.commit()
    release = publish_release(db_session, release.id)

    session = LabSession(
        user_id=owner.id,
        lab_id=lab.id,
        release_id=release.id,
        status="active",
    )
    db_session.add(session)
    db_session.flush()
    environment = LabEnvironment(
        session_id=session.id,
        provider_id="docker-101-web",
        lifecycle_status="running",
        lease_expires_at=datetime.now(timezone.utc) + timedelta(minutes=30),
    )
    session.environment = environment
    db_session.commit()
    db_session.refresh(session)
    return session


def login_user(client, db_session, username, role="student"):
    password = "phase4-test-password-123"
    user = db_session.query(User).filter_by(username=username).first()
    if user is None:
        user = User(
            username=username,
            email=f"{username}@example.com",
            password_hash=hash_password(password),
            role=role,
        )
        db_session.add(user)
        db_session.commit()
        db_session.refresh(user)
    csrf = client.get("/api/auth/csrf").json()["csrf_token"]
    response = client.post(
        "/api/auth/login",
        headers={"X-CSRF-Token": csrf},
        json={"identifier": username, "password": password},
    )
    assert response.status_code == 200
    return user, response.json()["csrf_token"]


def test_gateway_owner_scope_expiry_and_cross_user_denial(
    client,
    db_session,
    monkeypatch,
):
    owner, owner_csrf = login_user(client, db_session, "phase4_owner")
    session = setup_gateway_session(db_session, owner)

    docker_client = MockDockerClient()
    docker_provider = DockerRuntimeProvider(client=docker_client)
    provisioned = docker_provider.provision(
        ProvisionRequest(
            session_id=session.id,
            release_id=session.release_id,
            release_digest=session.release.manifest_digest,
            target_service_keys=("web",),
            resource_limits={
                "cpu_millis": 1000,
                "memory_mb": 1024,
                "storage_mb": 1024,
                "pids": 128,
                "container_count": 1,
                "egress_allowed": False,
            },
            target_specs=(target_spec(),),
            user_id=owner.id,
        )
    )
    session.environment.provider_id = provisioned.provider_id
    db_session.commit()
    app.state.runtime_provider = docker_provider

    class MockAsyncClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb):
            return False

        async def request(self, **kwargs):
            if "large=1" in kwargs["url"]:
                return SimpleNamespace(
                    status_code=200,
                    headers={
                        "content-type": "application/octet-stream",
                        "content-length": str(1024 * 1024 + 1),
                    },
                    content=b"x" * (1024 * 1024 + 1),
                )
            return SimpleNamespace(
                status_code=200,
                headers={"content-type": "text/plain"},
                content=b"gateway-ok",
            )

    monkeypatch.setattr(
        "backend.lab_engine.gateway.httpx.AsyncClient",
        MockAsyncClient,
    )

    in_scope = client.get(
        f"/api/labs/sessions/{session.id}/gateway/web/login"
    )
    assert in_scope.status_code == 200
    assert in_scope.content == b"gateway-ok"

    oversized_request = client.post(
        f"/api/labs/sessions/{session.id}/gateway/web/login",
        content=b"x" * (1024 * 1024 + 1),
    )
    assert oversized_request.status_code == 413

    oversized_response = client.get(
        f"/api/labs/sessions/{session.id}/gateway/web/login?large=1"
    )
    assert oversized_response.status_code == 502

    out_of_scope = client.get(
        f"/api/labs/sessions/{session.id}/gateway/web/admin"
    )
    assert out_of_scope.status_code == 404

    other, other_csrf = login_user(client, db_session, "phase4_other")
    cross_user = client.get(
        f"/api/labs/sessions/{session.id}/gateway/web/login"
    )
    assert cross_user.status_code == 404

    environment = session.environment
    environment.created_at = datetime.now(timezone.utc) - timedelta(days=1)
    environment.lease_expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
    db_session.commit()
    owner, owner_csrf = login_user(client, db_session, "phase4_owner")
    expired = client.get(
        f"/api/labs/sessions/{session.id}/gateway/web/login"
    )
    assert expired.status_code == 410


@pytest.mark.skipif(
    os.getenv("REDOPS_DOCKER_INTEGRATION") != "1",
    reason="Controlled Docker integration requires REDOPS_DOCKER_INTEGRATION=1",
)
def test_phase4_controlled_docker_integration():
    image_reference = os.getenv("REDOPS_DOCKER_INTEGRATION_IMAGE", "").strip()
    if not image_reference:
        pytest.skip("Set REDOPS_DOCKER_INTEGRATION_IMAGE to an imported approved test image.")
    if not image_reference.startswith("redops.local/redops-labs/") or "@sha256:" not in image_reference:
        pytest.fail("Controlled test image must use an approved pinned redops.local reference.")

    digest = "sha256:" + ("e" * 64)
    if "@sha256:" in image_reference:
        digest = "sha256:" + image_reference.rsplit("@sha256:", 1)[1]
    target = TargetProvisionSpec(
        service_key="web",
        image_reference=image_reference,
        image_digest=digest,
        internal_ports=(8080,),
        health_check={
            "protocol": "tcp",
            "port": 8080,
            "path": "/",
            "interval_seconds": 10,
            "timeout_seconds": 2,
            "failures_before_unhealthy": 3,
        },
    )
    provider = DockerRuntimeProvider(
        base_url=os.getenv("REDOPS_DOCKER_BASE_URL") or None,
        max_concurrent_envs=1,
        max_user_envs=1,
        read_only_rootfs=True,
    )
    request = ProvisionRequest(
        session_id=987654,
        release_id=987654,
        release_digest="sha256:" + ("f" * 64),
        target_service_keys=("web",),
        resource_limits={
            "cpu_millis": 250,
            "memory_mb": 128,
            "storage_mb": 128,
            "pids": 32,
            "container_count": 1,
            "egress_allowed": False,
        },
        target_specs=(target,),
        user_id=987654,
    )
    provisioned = provider.provision(request)
    try:
        assert provisioned.owned_by_session_id == 987654
        provider.health_check(
            HealthCheckRequest(provisioned.provider_id, 987654)
        )
    finally:
        provider.destroy(
            EnvironmentRequest(provisioned.provider_id, 987654)
        )
