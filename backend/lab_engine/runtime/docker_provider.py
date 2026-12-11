import re
from typing import Any, Iterable, Mapping

from backend.lab_engine.runtime.provider import (
    EnvironmentRequest,
    EnvironmentStatus,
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


APPROVED_IMAGE_PREFIX = "redops.local/redops-labs/"
PINNED_DIGEST_RE = re.compile(r"^sha256:[0-9a-f]{64}$")
MANAGED_LABEL = "redops.managed"


class DockerRuntimeProvider(RuntimeProvider):
    """Docker provider for one owned container bundle per lab session."""

    def __init__(
        self,
        client: Any | None = None,
        base_url: str | None = None,
        max_concurrent_envs: int = 1,
        max_user_envs: int = 1,
        read_only_rootfs: bool = True,
        default_user: str = "65532:65532",
    ) -> None:
        if max_concurrent_envs < 1 or max_user_envs < 1:
            raise RuntimeProviderError("INVALID_DOCKER_QUOTA")
        self.max_concurrent_envs = max_concurrent_envs
        self.max_user_envs = max_user_envs
        self.read_only_rootfs = read_only_rootfs
        self.default_user = default_user

        if client is not None:
            self.client = client
        else:
            try:
                import docker

                self.client = (
                    docker.DockerClient(base_url=base_url, timeout=30)
                    if base_url
                    else docker.from_env(timeout=30)
                )
                self.client.ping()
            except Exception as error:
                raise RuntimeProviderError("DOCKER_DAEMON_UNAVAILABLE") from error

    @staticmethod
    def _network_name(session_id: int) -> str:
        return f"redops-session-{session_id}"

    @staticmethod
    def _container_name(session_id: int, service_key: str) -> str:
        safe_service = re.sub(r"[^a-z0-9_-]", "-", service_key.lower())
        return f"redops-{session_id}-{safe_service}"

    @staticmethod
    def _validate_image(image_reference: str, image_digest: str) -> str:
        if (
            not image_reference.startswith(APPROVED_IMAGE_PREFIX)
            or not PINNED_DIGEST_RE.fullmatch(image_digest)
            or "://" in image_reference
            or any(character.isspace() for character in image_reference)
        ):
            raise RuntimeProviderError("UNAPPROVED_LAB_IMAGE")
        if f"@{image_digest}" not in image_reference:
            raise RuntimeProviderError("UNPINNED_LAB_IMAGE")
        return image_reference

    def _labels(
        self,
        session_id: int,
        release_id: int,
        user_id: int,
        service_key: str,
    ) -> dict[str, str]:
        return {
            MANAGED_LABEL: "true",
            "redops.session_id": str(session_id),
            "redops.release_id": str(release_id),
            "redops.owner_user_id": str(user_id),
            "redops.service_key": service_key,
            "redops.provider": "docker",
        }

    def _container_labels(self, container: Any) -> Mapping[str, str]:
        labels = getattr(container, "labels", None)
        if isinstance(labels, dict):
            return labels
        attrs = getattr(container, "attrs", {}) or {}
        return attrs.get("Config", {}).get("Labels", {}) or {}

    def _find_containers(self, session_id: int) -> list[Any]:
        try:
            return list(
                self.client.containers.list(
                    all=True,
                    filters={
                        "label": [
                            f"{MANAGED_LABEL}=true",
                            f"redops.session_id={session_id}",
                        ]
                    },
                )
            )
        except Exception as error:
            raise RuntimeProviderError("DOCKER_INSPECTION_FAILED") from error

    def _find_primary_container(self, request: EnvironmentRequest) -> Any:
        containers = self._find_containers(request.session_id)
        if request.provider_id:
            for container in containers:
                if container.id == request.provider_id:
                    return container
            try:
                container = self.client.containers.get(request.provider_id)
            except Exception as error:
                raise RuntimeEnvironmentNotFoundError("PROVIDER_ENVIRONMENT_NOT_FOUND") from error
            if str(getattr(container, "status", "")).lower() == "removed":
                raise RuntimeEnvironmentNotFoundError("PROVIDER_ENVIRONMENT_NOT_FOUND")
            labels = self._container_labels(container)
            if (
                labels.get("redops.session_id") != str(request.session_id)
                or labels.get(MANAGED_LABEL) != "true"
            ):
                raise RuntimeProviderError("PROVIDER_OWNERSHIP_MISMATCH")
            return container
        if not containers:
            raise RuntimeEnvironmentNotFoundError("PROVIDER_ENVIRONMENT_NOT_FOUND")
        return sorted(containers, key=lambda item: item.name)[0]

    def _validate_container_ownership(self, container: Any, session_id: int) -> None:
        labels = self._container_labels(container)
        if (
            labels.get(MANAGED_LABEL) != "true"
            or labels.get("redops.session_id") != str(session_id)
        ):
            raise RuntimeProviderError("PROVIDER_OWNERSHIP_MISMATCH")

    def _count_managed_sessions(self) -> tuple[int, dict[int, int]]:
        try:
            containers = self.client.containers.list(
                all=True,
                filters={"label": f"{MANAGED_LABEL}=true"},
            )
        except Exception as error:
            raise RuntimeProviderError("DOCKER_INSPECTION_FAILED") from error
        sessions: set[str] = set()
        owners: dict[int, set[str]] = {}
        for container in containers:
            labels = self._container_labels(container)
            session_id = labels.get("redops.session_id")
            owner_id = labels.get("redops.owner_user_id")
            if session_id:
                sessions.add(session_id)
            if owner_id:
                owner = int(owner_id)
                owners.setdefault(owner, set()).add(session_id)
        return len(sessions), {owner: len(owner_sessions) for owner, owner_sessions in owners.items()}

    def _ensure_quotas(self, session_id: int, user_id: int) -> None:
        active_sessions, owners = self._count_managed_sessions()
        if active_sessions >= self.max_concurrent_envs:
            raise RuntimeProviderError("DOCKER_MAX_CONCURRENT_ENVS")
        if owners.get(user_id, 0) >= self.max_user_envs:
            raise RuntimeProviderError("DOCKER_MAX_USER_ENVS")

    def _create_or_get_network(self, session_id: int, user_id: int, release_id: int) -> Any:
        name = self._network_name(session_id)
        labels = {
            MANAGED_LABEL: "true",
            "redops.session_id": str(session_id),
            "redops.release_id": str(release_id),
            "redops.owner_user_id": str(user_id),
            "redops.provider": "docker",
        }
        try:
            network = self.client.networks.get(name)
            network_labels = getattr(network, "labels", {}) or {}
            if (
                network_labels.get(MANAGED_LABEL) != "true"
                or network_labels.get("redops.session_id") != str(session_id)
            ):
                raise RuntimeProviderError("DOCKER_NETWORK_OWNERSHIP_MISMATCH")
            return network
        except RuntimeProviderError:
            raise
        except Exception:
            try:
                return self.client.networks.create(
                    name=name,
                    driver="bridge",
                    internal=True,
                    check_duplicate=True,
                    labels=labels,
                )
            except Exception as error:
                raise RuntimeProviderError("DOCKER_NETWORK_CREATE_FAILED") from error

    def _healthcheck(self, target: Any) -> dict[str, Any]:
        health = target.health_check
        protocol = str(health.get("protocol", "tcp"))
        port = int(health["port"])
        path = str(health.get("path", "/"))
        interval = max(1, int(health["interval_seconds"]))
        timeout = max(1, int(health["timeout_seconds"]))
        retries = max(1, int(health["failures_before_unhealthy"]))
        if protocol == "http":
            test = [
                "CMD-SHELL",
                f"wget -q --spider http://127.0.0.1:{port}{path} "
                f"|| curl -fsS http://127.0.0.1:{port}{path} >/dev/null",
            ]
        else:
            test = [
                "CMD-SHELL",
                "python3 -c \"import socket; "
                f"s=socket.create_connection(('127.0.0.1',{port}),1); s.close()\"",
            ]
        return {
            "test": test,
            "interval": interval * 1_000_000_000,
            "timeout": timeout * 1_000_000_000,
            "retries": retries,
        }

    def _container_kwargs(
        self,
        request: ProvisionRequest,
        target: Any,
        network: Any,
    ) -> dict[str, Any]:
        limits = request.resource_limits
        memory_mb = int(limits.get("memory_mb", 1024))
        cpu_millis = int(limits.get("cpu_millis", 1000))
        pids = int(limits.get("pids", 128))
        storage_mb = int(limits.get("storage_mb", 1024))
        network_name = getattr(network, "name", self._network_name(request.session_id))
        return {
            "name": self._container_name(request.session_id, target.service_key),
            "detach": True,
            "network": network_name,
            "ports": None,
            "user": self.default_user,
            "cap_drop": ["ALL"],
            "security_opt": ["no-new-privileges:true"],
            "privileged": False,
            "read_only": self.read_only_rootfs,
            "tmpfs": {"/tmp": "rw,noexec,nosuid,size=67108864"},
            "mem_limit": f"{memory_mb}m",
            "nano_cpus": cpu_millis * 1_000_000,
            "pids_limit": pids,
            "storage_opt": {"size": f"{storage_mb}m"},
            "labels": self._labels(
                request.session_id,
                request.release_id,
                request.user_id,
                target.service_key,
            ),
            "healthcheck": self._healthcheck(target),
        }

    def _get_network_ip(self, container: Any, network_name: str) -> str | None:
        attrs = getattr(container, "attrs", {}) or {}
        networks = attrs.get("NetworkSettings", {}).get("Networks", {}) or {}
        network = networks.get(network_name)
        if isinstance(network, dict):
            return network.get("IPAddress") or None
        return None

    def provision(self, request: ProvisionRequest) -> ProviderResult:
        if not request.target_specs:
            raise RuntimeProviderError("DOCKER_TARGET_SPECS_MISSING")
        existing = self._find_containers(request.session_id)
        if existing:
            return self.inspect(
                EnvironmentRequest(
                    provider_id=sorted(existing, key=lambda item: item.name)[0].id,
                    session_id=request.session_id,
                    user_id=request.user_id,
                )
            )
        self._ensure_quotas(request.session_id, request.user_id)

        network = self._create_or_get_network(
            request.session_id,
            request.user_id,
            request.release_id,
        )
        containers: list[Any] = []
        try:
            for target in request.target_specs:
                image_reference = self._validate_image(
                    target.image_reference,
                    target.image_digest,
                )
                try:
                    self.client.images.get(image_reference)
                except Exception as error:
                    raise RuntimeProviderError("DOCKER_IMAGE_NOT_LOCAL") from error
                container_name = self._container_name(
                    request.session_id,
                    target.service_key,
                )
                try:
                    container = self.client.containers.get(container_name)
                    self._validate_container_ownership(
                        container,
                        request.session_id,
                    )
                except RuntimeProviderError:
                    raise
                except Exception:
                    kwargs = self._container_kwargs(request, target, network)
                    container = self.client.containers.run(
                        image_reference,
                        **kwargs,
                    )
                container.start()
                containers.append(container)
        except RuntimeProviderError:
            for container in containers:
                try:
                    container.remove(force=True)
                except Exception:
                    pass
            raise
        except Exception as error:
            for container in containers:
                try:
                    container.remove(force=True)
                except Exception:
                    pass
            raise RuntimeProviderError("DOCKER_PROVISION_FAILED") from error

        primary = sorted(containers, key=lambda item: item.name)[0]
        primary.reload()
        network_name = getattr(network, "name", self._network_name(request.session_id))
        endpoints: dict[str, str] = {}
        for target, container in zip(request.target_specs, containers):
            container.reload()
            ip = self._get_network_ip(container, network_name)
            if ip:
                endpoints[target.service_key] = f"http://{ip}:{target.internal_ports[0]}"
        return ProviderResult(
            provider_id=primary.id,
            status="running",
            healthy=bool(containers),
            owned_by_session_id=request.session_id,
            fake_target_url=None,
            internal_endpoints=endpoints,
            detail_code="DOCKER_PROVISIONED",
        )

    def start(self, request: EnvironmentRequest) -> ProviderResult:
        containers = self._find_containers(request.session_id)
        if not containers:
            raise RuntimeEnvironmentNotFoundError("PROVIDER_ENVIRONMENT_NOT_FOUND")
        primary = None
        for container in containers:
            self._validate_container_ownership(container, request.session_id)
            container.reload()
            if container.status != "running":
                container.start()
            if primary is None or container.name < primary.name:
                primary = container
        primary.reload()
        return ProviderResult(
            provider_id=primary.id,
            status="running",
            healthy=True,
            owned_by_session_id=request.session_id,
            fake_target_url=None,
            detail_code="DOCKER_STARTED",
        )

    def inspect(self, request: EnvironmentRequest) -> ProviderResult:
        container = self._find_primary_container(request)
        self._validate_container_ownership(container, request.session_id)
        container.reload()
        status = str(getattr(container, "status", "unknown")).lower()
        if status == "running":
            lifecycle_status: EnvironmentStatus = "running"
        elif status in {"exited", "dead"}:
            lifecycle_status = "stopped"
        elif status in {"created", "restarting"}:
            lifecycle_status = "provisioning"
        else:
            lifecycle_status = "failed"
        endpoints: dict[str, str] = {}
        network_name = self._network_name(request.session_id)
        containers = self._find_containers(request.session_id)
        for target in request.target_specs:
            matching = [
                item
                for item in containers
                if self._container_labels(item).get("redops.service_key")
                == target.service_key
            ]
            if not matching:
                continue
            matching[0].reload()
            ip = self._get_network_ip(matching[0], network_name)
            if ip:
                endpoints[target.service_key] = (
                    f"http://{ip}:{target.internal_ports[0]}"
                )
        return ProviderResult(
            provider_id=container.id,
            status=lifecycle_status,
            healthy=status == "running",
            owned_by_session_id=request.session_id,
            fake_target_url=None,
            internal_endpoints=endpoints,
            detail_code=f"DOCKER_{status.upper()}",
        )

    def health_check(self, request: HealthCheckRequest) -> HealthCheckResult:
        environment_request = EnvironmentRequest(
            request.provider_id,
            request.session_id,
            timeout_seconds=request.timeout_seconds,
        )
        container = self._find_primary_container(environment_request)
        self._validate_container_ownership(container, request.session_id)
        container.reload()
        attrs = getattr(container, "attrs", {}) or {}
        state = attrs.get("State", {}) or {}
        health = state.get("Health", {}) or {}
        health_status = str(health.get("Status", "")).lower()
        container_status = str(getattr(container, "status", "")).lower()
        healthy = container_status == "running" and (
            not health_status or health_status == "healthy"
        )
        status: EnvironmentStatus = "running" if container_status == "running" else "stopped"
        detail_code = "HEALTHY" if healthy else "UNHEALTHY"
        return HealthCheckResult(
            provider_id=container.id,
            healthy=healthy,
            status=status,
            detail_code=detail_code,
        )

    def stop(self, request: EnvironmentRequest) -> ProviderResult:
        containers = self._find_containers(request.session_id)
        if not containers:
            raise RuntimeEnvironmentNotFoundError("PROVIDER_ENVIRONMENT_NOT_FOUND")
        primary = None
        for container in containers:
            self._validate_container_ownership(container, request.session_id)
            container.stop(timeout=10)
            if primary is None or container.name < primary.name:
                primary = container
        primary.reload()
        return ProviderResult(
            provider_id=primary.id,
            status="stopped",
            healthy=False,
            owned_by_session_id=request.session_id,
            fake_target_url=None,
            detail_code="DOCKER_STOPPED",
        )

    def reset(self, request: EnvironmentRequest) -> ProviderResult:
        containers = self._find_containers(request.session_id)
        for container in containers:
            self._validate_container_ownership(container, request.session_id)
            try:
                container.remove(force=True)
            except Exception as error:
                raise RuntimeProviderError("DOCKER_RESET_REMOVE_FAILED") from error
        network_name = self._network_name(request.session_id)
        try:
            network = self.client.networks.get(network_name)
            network.remove()
        except Exception:
            pass

        if not request.target_specs:
            raise RuntimeProviderError("DOCKER_RESET_SPECS_MISSING")
        provision_request = ProvisionRequest(
            session_id=request.session_id,
            release_id=request.release_id,
            release_digest=request.release_digest,
            target_service_keys=tuple(
                target.service_key for target in request.target_specs
            ),
            resource_limits=request.resource_limits,
            target_specs=request.target_specs,
            timeout_seconds=request.timeout_seconds,
            user_id=request.user_id,
        )
        return self.provision(provision_request)

    def destroy(self, request: EnvironmentRequest) -> ProviderResult:
        containers = self._find_containers(request.session_id)
        if not containers:
            raise RuntimeEnvironmentNotFoundError("PROVIDER_ENVIRONMENT_NOT_FOUND")
        primary = None
        for container in containers:
            self._validate_container_ownership(container, request.session_id)
            if primary is None or container.name < primary.name:
                primary = container
            try:
                container.remove(force=True)
            except Exception as error:
                raise RuntimeProviderError("DOCKER_DESTROY_FAILED") from error
        try:
            network = self.client.networks.get(self._network_name(request.session_id))
            network.remove()
        except Exception:
            pass
        return ProviderResult(
            provider_id=primary.id,
            status="cleaned",
            healthy=False,
            owned_by_session_id=request.session_id,
            fake_target_url=None,
            detail_code="DOCKER_CLEANED",
        )

    def inspect_resource_usage(self, request: EnvironmentRequest) -> ResourceUsage:
        container = self._find_primary_container(request)
        self._validate_container_ownership(container, request.session_id)
        try:
            stats = container.stats(stream=False)
        except Exception as error:
            raise RuntimeProviderError("DOCKER_STATS_FAILED") from error
        if not isinstance(stats, dict):
            raise RuntimeProviderError("DOCKER_STATS_UNAVAILABLE")

        cpu_delta = 0.0
        cpu_stats = stats.get("cpu_stats", {}) or {}
        precpu_stats = stats.get("precpu_stats", {}) or {}
        cpu_usage = cpu_stats.get("cpu_usage", {}) or {}
        precpu_usage = precpu_stats.get("cpu_usage", {}) or {}
        cpu_delta = (
            float(cpu_usage.get("total_usage", 0))
            - float(precpu_usage.get("total_usage", 0))
        )
        system_delta = (
            float(cpu_stats.get("system_cpu_usage", 0))
            - float(precpu_stats.get("system_cpu_usage", 0))
        )
        online_cpus = float(cpu_stats.get("online_cpus", 1) or 1)
        cpu_percent = (
            (cpu_delta / system_delta) * online_cpus * 100.0
            if system_delta > 0 and cpu_delta >= 0
            else 0.0
        )
        memory = stats.get("memory_stats", {}) or {}
        pids = stats.get("pids_stats", {}) or {}
        container.reload()
        status = str(getattr(container, "status", "unknown")).lower()
        return ResourceUsage(
            provider_id=container.id,
            cpu_percent=round(cpu_percent, 2),
            memory_usage_bytes=int(memory.get("usage", 0) or 0),
            memory_limit_bytes=int(memory.get("limit", 0) or 0),
            pids=int(pids.get("current", 0) or 0),
            status=status,
        )

    def list_environments(self) -> tuple[ProviderSnapshot, ...]:
        try:
            containers = self.client.containers.list(
                all=True,
                filters={"label": f"{MANAGED_LABEL}=true"},
            )
        except Exception as error:
            raise RuntimeProviderError("DOCKER_INSPECTION_FAILED") from error
        snapshots: list[ProviderSnapshot] = []
        seen_sessions: set[str] = set()
        for container in containers:
            labels = self._container_labels(container)
            session_id = labels.get("redops.session_id")
            owner_id = labels.get("redops.owner_user_id")
            if not session_id or session_id in seen_sessions:
                continue
            seen_sessions.add(session_id)
            container.reload()
            status = str(getattr(container, "status", "unknown")).lower()
            snapshots.append(
                ProviderSnapshot(
                    provider_id=container.id,
                    owned_by_session_id=int(session_id),
                    status="running" if status == "running" else "stopped",
                    healthy=status == "running",
                    fake_target_url="",
                )
            )
        return tuple(snapshots)
