# RedOps Arena - Web VAPT Phase 4 Implementation Report

**Report date:** 2026-12-11

## Status

Phase 4 Docker runtime implementation is implemented behind the existing `RuntimeProvider` abstraction.

The fake provider remains the default and continues to pass automated tests. Docker mode is opt-in through configuration.

Mocked Docker integration and gateway authorization tests pass. A live Docker daemon and Docker Desktop are not available in this environment, so live container isolation and network behavior remain unverified.

## 1. Architecture changes

Added:

- `DockerRuntimeProvider`
- Docker-specific provider configuration
- Provider resource usage result type
- Provider start and resource usage interface methods
- Docker target provisioning specifications
- Authenticated lab gateway proxy
- Gateway scope and lease validation
- Gateway rate limiting
- Provider-neutral environment snapshot reconciliation support

Existing lifecycle business state remains in `LifecycleService`. Docker provider code creates, inspects and destroys provider resources only.

## 2. New files

- `backend/lab_engine/runtime/docker_provider.py`
- `backend/lab_engine/gateway.py`
- `tests/test_phase4_docker_runtime.py`
- `documentation/WEB_VAPT_PHASE_4_IMPLEMENTATION_REPORT.md`

## 3. Modified files

- `backend/lab_engine/runtime/provider.py`
- `backend/lab_engine/runtime/fake_provider.py`
- `backend/lab_engine/runtime/__init__.py`
- `backend/lab_engine/services/lifecycle_service.py`
- `backend/api/lab_routes.py`
- `backend/api/schemas.py`
- `backend/app.py`
- `backend/config.py`
- `.env.example`
- `requirements.txt`

## 4. Docker provider behavior

`DockerRuntimeProvider` supports:

- Provision
- Start
- Inspect
- Health check
- Stop
- Reset
- Destroy
- Resource usage
- Managed environment listing

Provisioning uses only release-derived target specifications.

Provider identifiers are Docker container IDs or names. Provider IDs are not returned to ordinary learners.

Docker client initialization uses:

- `REDOPS_DOCKER_BASE_URL` when set
- Docker SDK environment discovery otherwise

Missing Docker daemon availability fails closed with `DOCKER_DAEMON_UNAVAILABLE`.

## 5. Container security controls

Provisioning uses:

- Approved `redops.local/redops-labs/*` images
- Required pinned `sha256` digests
- Numeric non-root UID/GID default `65532:65532`
- `cap_drop=["ALL"]`
- `no-new-privileges:true`
- `privileged=False`
- Read-only root filesystem, enabled by default
- `/tmp` bounded tmpfs
- Memory limits
- CPU limits
- PID limits
- Storage size limits
- Docker health checks
- No published host ports
- No Docker socket mount
- No host bind mounts
- No arbitrary container commands
- No learner-supplied Docker images

The target health check is generated from the strict manifest protocol, port and path.

## 6. Ownership labels

Every container and network receives:

- `redops.managed=true`
- `redops.session_id`
- `redops.release_id`
- `redops.owner_user_id`
- `redops.service_key` for containers
- `redops.provider=docker`

The provider validates container and network session ownership before lifecycle operations.

## 7. Student isolation and network design

Each session receives a named internal bridge network:

```text
redops-session-{session_id}
```

The network uses Docker `internal=True`.

The network prevents normal external routing by Docker and does not publish target container ports. Cross-session routing is prevented by separate session networks.

The lab gateway is the authenticated application proxy between the platform and an in-network target IP.

The gateway:

- Requires current authentication
- Enforces session owner or administrator access
- Enforces environment running state
- Enforces lease expiry
- Validates target identifiers
- Validates target key against release scope entries
- Validates allowed target paths
- Validates that upstream endpoints are private container addresses
- Rejects loopback, link-local, multicast and public addresses
- Strips authorization/cookies and hop-by-hop headers
- Returns no redirect or `Set-Cookie` header
- Uses a 120-request-per-60-second in-memory session/user rate limit
- Records sanitized audit events

An HTTP redirect or cookie response is not relayed to the learner, reducing cross-origin credential and gateway-boundary leakage.

## 8. Network threat model

Protected boundaries:

- Students cannot select target containers or host ports.
- Students cannot communicate with another session's dedicated network.
- Platform databases and management services are not member targets.
- The Docker socket is not mounted.
- Docker internal networks block normal external egress.
- The gateway proxy does not accept arbitrary upstream URLs.
- Only private Docker-network endpoints derived from provider metadata are allowed.
- Unknown provider resources are not deleted during reconciliation.

Remaining risks:

- Docker Desktop and WSL2 host isolation has not been verified on this workstation.
- Docker internal-network behavior is platform and daemon dependent.
- Container escape remains a host risk.
- The current gateway does not implement distributed rate limiting.
- The in-memory rate limiter is process-local.
- The platform database and Docker daemon security should be isolated on a dedicated host for stronger production isolation.
- Storage quota support depends on Docker storage-driver support.
- Read-only root filesystem compatibility depends on individual lab image behavior.

## 9. Resource management

Configuration:

- `REDOPS_DOCKER_MAX_CONCURRENT_ENVS`
- `REDOPS_DOCKER_MAX_USER_ENVS`
- `REDOPS_DOCKER_READ_ONLY_ROOTFS`
- `REDOPS_DOCKER_DEFAULT_USER`

The provider enforces:

- Maximum concurrent sessions
- Maximum sessions per user
- Container memory
- Container CPU
- Container process count
- Container storage size

Reconciliation lists only containers and networks carrying RedOps ownership labels.

## 10. Reset and cleanup

Reset removes session-owned containers and their dedicated network, then recreates containers from immutable release target specifications.

Destroy removes only containers found with matching managed/session labels and then removes the matching dedicated network.

Stop stops every container in the session bundle.

Orphan reconciliation reports unknown provider resources but never destroys resources that cannot be proven owned by a matching database session.

## 11. Docker configuration

Required dependencies:

- `docker>=7.1,<8`
- `httpx>=0.28,<1`

Environment:

```text
REDOPS_RUNTIME_PROVIDER=fake
REDOPS_DOCKER_BASE_URL=
REDOPS_DOCKER_MAX_CONCURRENT_ENVS=1
REDOPS_DOCKER_MAX_USER_ENVS=1
REDOPS_DOCKER_READ_ONLY_ROOTFS=true
REDOPS_DOCKER_DEFAULT_USER=65532:65532
```

To enable Docker mode:

```text
REDOPS_RUNTIME_PROVIDER=docker
```

Docker mode should remain disabled until the daemon and approved images are available.

## 12. Windows setup

Prerequisites:

1. Install Docker Desktop for Windows.
2. Enable the Linux container/WSL2 backend.
3. Start Docker Desktop.
4. Configure Docker Desktop firewall and file-sharing settings conservatively.
5. Confirm the Docker daemon:

```powershell
docker version
docker info
```

6. Import or build only reviewed lab images under `redops.local/redops-labs/`.
7. Install Python dependencies:

```powershell
python -m pip install -r requirements.txt
```

8. Configure development environment variables in `.env`.
9. Start RedOps Arena normally on loopback only.

Do not expose Docker Desktop TCP on `2375`.
Do not mount the Docker socket into FastAPI.
Do not publish target ports.

Linux production differences:

- Docker storage drivers and `storage_opt` support vary.
- AppArmor/SELinux differs from Windows containers.
- Read-only and tmpfs behavior requires image-specific validation.
- Internal Docker network behavior must be validated on the deployment platform.

## 13. Testing

Ordinary automated tests use mocked Docker objects and do not require a Docker daemon.

Mocked tests cover:

- Provider initialization abstraction
- Secure provision configuration
- Resource limits
- Ownership labels
- Health checks
- Stop
- Reset
- Destroy
- Resource usage
- Unapproved image rejection
- Cross-session ownership rejection
- Managed-resource listing
- Gateway in-scope routing
- Gateway out-of-scope denial
- Gateway cross-user denial
- Gateway lease expiry

Full test result:

```text
61 passed, 1 skipped, 3 warnings
```

The Docker CLI command was attempted and not found. Docker SDK dependency installation succeeded.

The controlled live Docker integration test is present but skipped because `REDOPS_DOCKER_INTEGRATION` is unset. No live Docker integration test was executed because Docker and a daemon are unavailable in this environment.

## 14. Database and application safety

No Phase 4 migration was required.

No migration was run against `database/redops.db`.

The original database hash remained unchanged:

`B53CA8AFFF9FBD257392C682EE89C5D1AF381F0B49DD04FEA6072C1B440BFFA5`

No Docker provider mode was enabled in the running application.

No Docker resources were created or destroyed.

The application on port 8000 was not restarted or changed.

Existing credentials and roles were not modified.

## 15. Remaining Phase 4 verification

Before claiming live Docker isolation verification:

- Install Docker Desktop or Docker Engine.
- Start an isolated Docker daemon.
- Import a minimal approved test image.
- Verify non-root execution.
- Verify read-only root filesystem.
- Verify internal network egress denial.
- Verify session-to-session network isolation.
- Verify gateway can reach container IPs on the deployment host.
- Verify no target ports are published.
- Verify host and cloud metadata routes are inaccessible.
- Verify Docker Desktop reset and destroy behavior.
- Verify orphan reconciliation against only labeled resources.
- Verify storage-size support on the selected storage driver.
- Run controlled Docker integration tests without unrelated container access.
