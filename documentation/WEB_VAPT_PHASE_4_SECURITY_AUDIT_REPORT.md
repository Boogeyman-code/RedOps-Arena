# RedOps Arena - Phase 4 Security and Readiness Audit

**Audit date:** 2026-12-11
**Scope:** Docker runtime provider, lab gateway, lifecycle integration and existing Phase 4 tests

## Executive Summary

The Phase 4 implementation was reviewed against gateway authorization, upstream routing, Docker ownership, network isolation, lifecycle cleanup and rate-limiting requirements.

Two medium-severity gateway weaknesses were confirmed and fixed:

1. Dot-segment and encoded traversal could reach a target path outside the manifest scope.
2. Request and response bodies had no application-level size enforcement.

Live Docker isolation and Docker Desktop/WSL2 behavior remain unverified because Docker is unavailable in this environment.

## Security Findings

| # | Severity | File | Lines | Vulnerability | Confidence |
|---|----------|------|-------|---------------|------------|
| 1 | 🟡 MEDIUM | backend/lab_engine/gateway.py | 95-105, 175, 217-235 | Dot-segment or encoded traversal could bypass permitted target paths. | 9/10 |
| 2 | 🟡 MEDIUM | backend/lab_engine/gateway.py | 201-235 | Request and response bodies had no application-level size limits. | 8/10 |
| 3 | ⚪ LOW | backend/lab_engine/gateway.py | 54-75 | In-memory rate limiting is process-local and resets on restart. | 9/10 |
| 4 | ⚪ LOW | backend/lab_engine/runtime/docker_provider.py | 141-151, 420-424 | Host-to-container isolation through Docker Desktop/WSL2 remains unverified. | 8/10 |
| 5 | ⚪ LOW | backend/lab_engine/runtime/docker_provider.py | 174-182, 556-606 | Live Docker quotas, storage limits, networks, health checks and cleanup remain unverified. | 9/10 |

## Confirmed Vulnerabilities

### 1. Gateway path traversal

The gateway compared the raw target path against the manifest scope before HTTP client normalization. Encoded or literal dot segments could allow an upstream path outside the allowed scope.

Corrective change:

- Decode repeated percent encoding only for validation.
- Reject null characters, backslashes and any `.` or `..` path segment.
- Normalize the path with POSIX rules.
- Use the canonical path for scope validation and upstream routing.

### 2. Unbounded gateway bodies

The gateway did not reject oversized inbound requests or large upstream responses.

Corrective change:

- Enforce a 1 MiB request body limit.
- Reject invalid or oversized `Content-Length`.
- Enforce a 1 MiB response body limit based on `Content-Length` or loaded response size.
- Audit oversized upstream responses with a sanitized error code.

## Other Security Review Results

### Target resolution

- Learner requests cannot supply upstream URLs.
- Target key must match a manifest service key.
- Target ports and protocol are derived from provider/manifest state.
- Redirect responses are not followed.
- `Location` and `Set-Cookie` are removed.
- Authorization and cookie headers are stripped.
- Hop-by-hop headers are stripped.

Remaining risks:

- Private-IP validation only validates the provider-derived endpoint. A future provider must not return arbitrary endpoint IPs.
- Hostnames should not be accepted for Docker container endpoints because container IP identity must remain provider-derived.

### Docker isolation

Confirmed in source:

- Dedicated network name per session.
- Docker internal network creation.
- No host port publishing.
- No Docker socket mount.
- No host bind mounts.
- No privileged containers.
- `ALL` capabilities dropped.
- `no-new-privileges` enabled.
- Non-root numeric UID/GID default.
- Read-only root by default.
- Memory, CPU, PID and storage limits.
- Ownership labels on containers and networks.

Not live-verified:

- Docker Desktop/WSL2 host and metadata reachability.
- Container-to-container reachability across session networks.
- Storage-opt support.
- Read-only filesystem compatibility.
- Health-check behavior.
- Internal-network routing.

### Ownership and cleanup

Confirmed source behavior:

- Container operations require matching managed and session labels.
- Network operations require matching managed and session labels.
- Destroy removes only containers returned for the matching session.
- Unknown provider resources are reported but not automatically destroyed.
- Reconciliation validates provider resources before state recovery.

The reconciliation implementation still depends on daemon availability and real container metadata.

### Windows and WSL2

No live behavior can be claimed until Docker Desktop is available.

Verification procedure:

1. Install Docker Desktop for Windows with WSL2/Linux containers.
2. Start Docker Desktop and confirm `docker version`.
3. Use only loopback-bound RedOps services.
4. Enable Docker mode with `REDOPS_RUNTIME_PROVIDER=docker`.
5. Provision one approved test image.
6. Verify no target port is published.
7. Verify a second session has a separate network.
8. Verify the host can or cannot reach container IPs after dedicated network creation.
9. Verify containers cannot reach metadata or host management endpoints.
10. Verify cross-session traffic is blocked.
11. Verify read-only root, tmpfs, memory, CPU, PID and health behavior.
12. Verify reset removes old writable state and recreates from the approved image.
13. Verify destroy removes only labeled session containers and networks.
14. Verify reconciliation does not destroy unrelated unlabeled resources.

## Rate Limiting

The gateway still uses a process-local in-memory limiter.

Limitations:

- Restart resets counters.
- Multiple workers do not share counters.
- It does not provide distributed production throttling.
- It may allow a burst to exceed global limits across workers.

The existing architecture does not require Redis; no dependency was added. A distributed limiter should be selected only when multi-worker or hosted deployment is approved.

## Regression Tests

Added:

- Literal dot-segment traversal rejection
- Percent-encoded traversal rejection
- Double-encoded traversal rejection
- Backslash traversal rejection
- Canonical in-scope path acceptance
- Oversized request rejection
- Oversized upstream response rejection

Existing Phase 4 tests continue covering:

- Mock Docker provision
- Secure Docker arguments
- Ownership labels
- Health, stop, reset, destroy
- Resource usage
- Cross-session ownership
- Gateway owner authorization
- Scope validation
- Lease expiry
- Managed reconciliation

## Test Execution

Focused Phase 4 tests:

```text
12 passed, 1 skipped
```

Full suite:

```text
82 passed, 1 skipped, 6 warnings
```

Skipped test:

- Controlled live Docker integration test

Warnings are existing deprecation and configuration warnings.

## Remaining Limitations

- Docker CLI and daemon are unavailable.
- Live Docker Desktop/WSL2 behavior is unverified.
- Live container networking is unverified.
- Live host isolation is unverified.
- Live storage limits are unverified.
- Live image health checks are unverified.
- Real approved lab images with immutable digests are unavailable.
- Distributed gateway rate limiting is not implemented.

## Live Docker Verification Checklist

- [ ] Docker Desktop or Docker Engine installed
- [ ] Docker daemon responsive
- [ ] Approved pinned test image imported
- [ ] Container runs with numeric non-root UID/GID
- [ ] Root filesystem read-only
- [ ] No host port published
- [ ] No Docker socket mount
- [ ] No privileged container
- [ ] Capabilities dropped
- [ ] Dedicated session network created
- [ ] Internal network blocks external egress
- [ ] Cross-session traffic blocked
- [ ] Host/metadata routes blocked
- [ ] Gateway reaches only in-network target
- [ ] Gateway scope rejects traversal
- [ ] Gateway rejects oversized bodies
- [ ] Reset recreates clean state
- [ ] Destroy removes only owned resources
- [ ] Reconciliation preserves unlabeled resources

## Readiness Recommendation

The source implementation and mocked security regressions are improved and the gateway path/size weaknesses are fixed.

**Phase 4 is not ready for live Docker or production deployment** until the live Docker verification checklist is executed on an isolated Windows/Docker Desktop or Linux Docker host.
