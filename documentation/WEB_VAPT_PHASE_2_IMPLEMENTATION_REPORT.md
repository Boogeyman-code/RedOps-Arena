# RedOps Arena - Web VAPT Phase 2 Implementation Report

**Report date:** 2026-12-11

## Status

Phase 2 fake runtime provider and lifecycle engine implementation is implemented and tested. The implementation uses typed provider abstractions, explicit environment and operation state transitions, idempotent lifecycle operations, release-based leases, reconciliation, authenticated API routes and a separate fake target marker.

Docker, real containers, target gateways, public anonymous sessions and Windows/Burp verification are not implemented.

## 1. Files created

- `backend/lab_engine/runtime/provider.py`
- `backend/lab_engine/runtime/fake_provider.py`
- `backend/lab_engine/services/lifecycle_service.py`
- `backend/migrations/versions/20261211_0003_phase2_active_release_session_index.py`
- `tests/test_phase2_lifecycle.py`
- `documentation/WEB_VAPT_PHASE_2_IMPLEMENTATION_REPORT.md`

## 2. Files modified

- `backend/lab_engine/runtime/__init__.py`
- `backend/lab_engine/services/exceptions.py`
- `backend/models/lab.py`
- `backend/api/schemas.py`
- `backend/api/lab_routes.py`
- `backend/app.py`

No unrelated pre-existing workspace changes were modified or reverted.

## 3. Runtime provider interface

The provider contract is in `backend/lab_engine/runtime/provider.py`.

Typed request objects:

- `ProvisionRequest`
- `EnvironmentRequest`
- `HealthCheckRequest`

Typed result objects:

- `ProviderResult`
- `HealthCheckResult`
- `ProviderSnapshot`

The `RuntimeProvider` interface supports:

- `provision`
- `inspect`
- `health_check`
- `stop`
- `reset`
- `destroy`

Requests contain only server-selected session/release identifiers, target service keys and typed resource/lease data. The interface does not accept host paths, shell commands, Docker arguments, arbitrary image names, arbitrary URLs or learner-controlled ports.

## 4. Fake runtime provider behavior

`backend/lab_engine/runtime/fake_provider.py` implements `FakeRuntimeProvider` as an in-memory provider.

It provides deterministic provider identifiers:

```text
fake-env-{session_id}-{release_id}
```

Provisioning, inspection, health checks, stop, reset and destroy are simulated in memory only.

The provider has no Docker calls, network listener, host mount, real application or external network access. Its placeholder target is always:

```text
fake://nonfunctional.invalid/session/{session_id}
```

It does not expose this placeholder through lifecycle API environment details as a usable target.

Controlled failure injection is available for:

- provision
- inspect
- health_check
- stop
- reset
- destroy

## 5. Lifecycle state machine

The lifecycle service is in `backend/lab_engine/services/lifecycle_service.py`.

Environment states include:

- `not_created`
- `requested`
- `queued`
- `provisioning`
- `ready`
- `running`
- `resetting`
- `stopping`
- `stopped`
- `expired`
- `cleaning`
- `cleaned`
- `failed`

Arbitrary transitions are rejected. Operation states are:

- `pending`
- `queued`
- `running`
- `succeeded`
- `failed`
- `cancelled`

Session, environment and operation state are tracked separately. Stop does not complete or expire the learning session.

Reset only reinitializes the fake provider environment. It does not delete findings or evidence metadata, and tests verify preservation.

## 6. Idempotency and retry behavior

Lifecycle operations use `LabOperation.idempotency_key` and the existing uniqueness constraint.

Protected behavior includes:

- Repeated start requests return the existing active session/environment.
- Repeated stop requests are idempotent.
- Repeated destroy/cleanup requests are idempotent.
- Duplicate operation keys return existing operation state.
- Stop, reset, destroy and provisioning failures create observable failed operations.
- Retries are bounded by a service maximum of 3 to 10 retries.

SQLite currently has a partial unique index for one active session per:

- user
- lab
- release

The index permits completed, expired and historical sessions without a release to coexist without false uniqueness conflicts.

Distributed or multi-worker safety is not claimed.

## 7. Lease management

Lease duration and extension boundaries come from the validated release snapshot:

- Duration is set on successful provisioning.
- `lease_expires_at` is created on successful fake provisioning.
- Lease expiry can be checked through `expire_if_due`.
- Manual and reconciliation cleanup paths use existing environment and operation records.
- Lease extension must be at least 1 minute.
- An extension cannot exceed the manifest-defined per-extension limit.
- Repeated extensions cannot exceed the manifest-defined maximum.
- Extension counts are derived from existing `lease_extended` session events, avoiding an unnecessary schema change.

Expired, stopped and cleaned environments can be cleaned safely. Cleanup is idempotent.

No background scheduler is used. Expiry is invoked through service/API/manual reconciliation paths.

## 8. Reconciliation behavior

`ReconciliationService` compares database environments with the fake provider.

It reports:

- Database environment missing from the provider
- Provider environment missing from the database
- Environment stuck in provisioning
- Expired environment still active
- Stopped provider state incorrectly marked running

Recovery behavior:

- Missing provider environment is marked failed with a safe code.
- Stopped provider state can be reconciled to stopped.
- Stuck provisioning can be marked failed as `PROVISIONING_STUCK`.
- Unknown provider environments are reported only.
- Unknown provider environments are never automatically destroyed.
- Reconciliation does not infer ownership solely from a provider identifier; ownership must match the database session binding.

## 9. API integration

The existing `/api/labs` authentication conventions remain unchanged.

Added lifecycle routes:

- `POST /api/labs/{lab_id}/releases/{release_id}/start`
- `GET /api/labs/sessions/{session_id}/lifecycle`
- `POST /api/labs/sessions/{session_id}/lifecycle/health`
- `POST /api/labs/sessions/{session_id}/lifecycle/stop`
- `POST /api/labs/sessions/{session_id}/lifecycle/reset`
- `POST /api/labs/sessions/{session_id}/lifecycle/destroy`
- `POST /api/labs/sessions/{session_id}/lifecycle/expire`
- `POST /api/labs/sessions/{session_id}/lifecycle/extend`
- `POST /api/labs/lifecycle/reconcile`

Session reads and mutations verify:

- Authenticated owner for learner requests
- Administrator role for administrator access
- CSRF token for mutations

No request body or query parameter can supply the identity used for authorization. Release start derives identity from the authenticated user.

Ordinary lifecycle responses do not expose provider IDs or a usable fake URL. The API explicitly marks the environment's fake target status as nonfunctional.

## 10. Audit events

Lifecycle events are written to `LabSessionEvent`, including:

- `session_start_requested`
- `provisioning_started`
- `environment_ready`
- `health_check_result`
- `reset_requested`
- `reset_completed`
- `stop_requested`
- `stop_completed`
- `lease_expired`
- `lease_extended`
- `cleanup_completed`
- `operation_failed`

Event payloads contain lifecycle metadata and safe error codes only. Passwords, auth tokens, CSRF secrets and evidence contents are not logged.

## 11. Migration safety

An additive migration was created:

- `20261211_0003_phase2_active_release_session_index.py`

It adds a partial unique SQLite index:

```text
uq_active_lab_session_release
```

Migration testing used a disposable copy of `database/redops.db`.

Verified:

- Existing `users`, `labs`, `lab_sessions` and `lab_submissions` rows remain preserved.
- Legacy session tuple values remain intact.
- The additive Phase 2 index was created.
- `PRAGMA foreign_key_check` returned no violations.
- The original database file hash remained unchanged.

The original database hash remained:

`B53CA8AFFF9FBD257392C682EE89C5D1AF381F0B49DD04FEA6072C1B440BFFA5`

No migration was run against the original database.

## 12. Test results

Phase 2 focused tests:

- `20 passed`

Full project suite:

- `48 passed`

Test coverage includes:

- Fake provider provision, inspect, health, stop, reset and destroy
- Injected provision, inspect, health, stop, reset and destroy failures
- Invalid environment transitions
- Start idempotency
- Duplicate operation keys
- Active released-session uniqueness
- Session ownership authorization
- Reset preservation of findings and evidence metadata
- Lease expiry
- Lease extension upper and count boundaries
- Cleanup idempotency
- Bounded retry behavior
- Reconciliation cases
- Lifecycle API start/status/stop behavior
- Existing authentication and lab API regressions
- Disposable-copy migration preservation

No timing-sensitive sleep-based tests are used.

## 13. Known limitations and unresolved risks

Not implemented or verified:

- Real Docker provider
- Docker Desktop or WSL2 runtime
- Vulnerable applications
- Target gateway
- Real target URLs
- Burp Suite integration
- Anonymous public sessions
- Evidence binary storage
- Background lease cleanup scheduling
- Distributed worker leasing
- Distributed multi-worker reconciliation
- Network egress enforcement
- Container resource enforcement
- Windows loopback and certificate trust

The fake provider creates no real lab and must not be interpreted as a usable environment.

## 14. Safety confirmation

Confirmed:

- Docker was not installed or used.
- No Docker provider or real target was created.
- No application container or target was started.
- The original `database/redops.db` was not migrated or modified.
- Existing credentials and roles were not modified.
- Existing historical sessions were not reset or backfilled.
- The application currently running on port 8000 was not restarted or changed.
