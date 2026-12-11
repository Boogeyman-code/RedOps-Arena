from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Literal, Mapping


EnvironmentStatus = Literal[
    "requested",
    "queued",
    "provisioning",
    "ready",
    "running",
    "resetting",
    "stopping",
    "stopped",
    "expired",
    "cleaning",
    "cleaned",
    "failed",
]


@dataclass(frozen=True)
class TargetProvisionSpec:
    service_key: str
    image_reference: str
    image_digest: str
    internal_ports: tuple[int, ...]
    health_check: Mapping[str, str | int]


@dataclass(frozen=True)
class ProvisionRequest:
    session_id: int
    release_id: int
    release_digest: str
    target_service_keys: tuple[str, ...]
    resource_limits: Mapping[str, int | bool]
    target_specs: tuple[TargetProvisionSpec, ...] = field(default_factory=tuple)
    timeout_seconds: int = 30
    user_id: int = 0


@dataclass(frozen=True)
class EnvironmentRequest:
    provider_id: str
    session_id: int
    timeout_seconds: int = 30
    target_specs: tuple[TargetProvisionSpec, ...] = field(default_factory=tuple)
    resource_limits: Mapping[str, int | bool] = field(default_factory=dict)
    release_id: int = 0
    release_digest: str = ""
    user_id: int = 0


@dataclass(frozen=True)
class HealthCheckRequest:
    provider_id: str
    session_id: int
    timeout_seconds: int = 30


@dataclass(frozen=True)
class ProviderResult:
    provider_id: str
    status: EnvironmentStatus
    healthy: bool = False
    owned_by_session_id: int | None = None
    fake_target_url: str | None = None
    detail_code: str | None = None
    internal_endpoints: Mapping[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class HealthCheckResult:
    provider_id: str
    healthy: bool
    status: EnvironmentStatus
    detail_code: str


@dataclass(frozen=True)
class ResourceUsage:
    provider_id: str
    cpu_percent: float
    memory_usage_bytes: int
    memory_limit_bytes: int
    pids: int
    status: str


@dataclass(frozen=True)
class ProviderSnapshot:
    provider_id: str
    owned_by_session_id: int
    status: EnvironmentStatus
    healthy: bool
    fake_target_url: str


class RuntimeProvider(ABC):
    @abstractmethod
    def provision(self, request: ProvisionRequest) -> ProviderResult:
        raise NotImplementedError

    @abstractmethod
    def inspect(self, request: EnvironmentRequest) -> ProviderResult:
        raise NotImplementedError

    @abstractmethod
    def health_check(self, request: HealthCheckRequest) -> HealthCheckResult:
        raise NotImplementedError

    @abstractmethod
    def stop(self, request: EnvironmentRequest) -> ProviderResult:
        raise NotImplementedError

    @abstractmethod
    def reset(self, request: EnvironmentRequest) -> ProviderResult:
        raise NotImplementedError

    @abstractmethod
    def destroy(self, request: EnvironmentRequest) -> ProviderResult:
        raise NotImplementedError

    @abstractmethod
    def list_environments(self) -> tuple[ProviderSnapshot, ...]:
        raise NotImplementedError

    @abstractmethod
    def start(self, request: EnvironmentRequest) -> ProviderResult:
        raise NotImplementedError

    @abstractmethod
    def inspect_resource_usage(self, request: EnvironmentRequest) -> ResourceUsage:
        raise NotImplementedError
