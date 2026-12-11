# RedOps Arena - Web VAPT Phase 3 Implementation Report

**Report date:** 2026-12-11

## Status

Phase 3 secure lifecycle reliability work was implemented and tested.

The implementation hardens authorization, idempotency, provider ownership, transactions, concurrency, retries, reconciliation and lease extension behavior while preserving the existing Phase 1 and Phase 2 architecture.

## 1. Files inspected

- `backend/app.py`
- `backend/database.py`
- `backend/config.py`
- `backend/security.py`
- `backend/api/lab_routes.py`
- `backend/api/schemas.py`
- `backend/models/lab.py`
- `backend/models/user.py`
- `backend/models/auth_session.py`
- `backend/models/__init__.py`
- `backend/lab_engine/manifest.py`
- `backend/lab_engine/validator_registry.py`
- `backend/lab_engine/runtime/provider.py`
- `backend/lab_engine/runtime/fake_provider.py`
- `backend/lab_engine/runtime/__init__.py`
- `backend/lab_engine/services/lifecycle_service.py`
- `backend/lab_engine/services/lab_service.py`
- `backend/lab_engine/services/exceptions.py`
- Alembic migration files
- Existing and Phase 1/2 test files

The original database is `database/redops.db`.

## 2. Files modified

- `backend/models/lab.py`
- `backend/api/lab_routes.py`
- `backend/lab_engine/runtime/provider.py`
- `backend/lab_engine/runtime/fake_provider.py`
- `backend/lab_engine/services/lifecycle_service.py`
- `backend/lab_engine/services/exceptions.py`

## 3. Files created

- `backend/migrations/versions/20261211_0004_phase3_environment_extension_count.py`
- `documentation/WEB_VAPT_PHASE_3_IMPLEMENTATION_REPORT.md`

No unrelated existing workspace edits were reverted.

## 4. Security issues fixed

### Authorization

- Lifecycle session reads and mutations authorize by authenticated session owner.
- Administrator requests are the only allowed cross-owner lifecycle access.
- Unauthorized IDs return generic session-not-found errors.
- Environment operations verify that the provider result belongs to the authenticated session.
- Operation retry verifies operation session ownership before execution.
- API mutation paths retain existing CSRF protection.
- No request body or query parameter is accepted as proof of another user identity.

### IDOR and idempotency

- Idempotency keys are internally scoped by:
  - operation type
  - authenticated user
  - session ID
  - supplied client key or stable start identity
- Keys for different operation types cannot be reused.
- Keys for different sessions cannot be reused.
- `_create_operation` verifies session, environment and operation type on existing keys.
- Conflicting idempotency reuse raises `LifecycleIdempotencyConflict`.
- Duplicate start requests reuse the existing active/released session.
- Running/queued operations return their existing state instead of starting duplicate work.
- Repeated stop/destroy/cleanup calls remain idempotent.

### Provider ownership

- Provision validates both provider ID and `owned_by_session_id`.
- Stop validates provider ID and session ownership.
- Reset validates provider ID and session ownership.
- Destroy validates cleaned status and session ownership.
- Reconciliation never destroys unknown provider resources.

## 5. Transaction and retry fixes

- Operation state is persisted before provider calls.
- Provider calls occur after database commits and outside the persisted transaction.
- Provider responses are validated before marking success.
- Provider exceptions and timeouts are persisted as safe failed-operation codes.
- `RuntimeProviderTimeoutError` is distinguished from ordinary provider failures.
- Failed operations can be retried only through bounded retry paths.
- Provision, stop, reset and destroy failures remain observable in `LabOperation`.
- Stuck operations are detected and failed by reconciliation.

No background distributed job runner was introduced.

## 6. Concurrency fixes

- In-process start serialization uses a lifecycle start lock.
- SQLite has the existing partial unique index for one active released session.
- In-process lease extension serialization uses a lifecycle lease lock.
- Environment lease extension count is persisted in `LabEnvironment`.
- Duplicate running operations return existing operation state.
- Session start has re-query handling for unique-index conflicts.

The implementation claims only local/in-process SQLite concurrency safety. It does not claim distributed multi-worker or PostgreSQL concurrency safety.

## 7. Lease management

Added `LabEnvironment.lease_extension_count`.

Lease behavior includes:

- Release-defined lease duration
- Release-defined per-extension duration
- Release-defined maximum extension count
- Atomic in-process extension locking
- Persistent extension count
- Timezone-aware lease calculations
- Expiration and cleanup paths
- Rejection of extensions beyond configured limits
- Zeroed extension count for successful provisioning/lease creation

SQLite rows are not assumed to provide the full distributed locking behavior of PostgreSQL.

## 8. Reconciliation improvements

Reconciliation now detects and reports:

- Database environment missing provider resource
- Unknown provider resource
- Expired environment still active
- Stuck provisioning
- Stuck stopping
- Stuck resetting
- Stuck destruction/cleaning
- Interrupted running operations

Safe recovery behavior includes:

- Missing provider resources become failed environments with safe codes.
- Stopped provider state reconciles to stopped database state.
- Stuck environment states become failed.
- Matching interrupted operations become failed.
- Unknown provider resources are reported but never destroyed.

The provider interface now includes `list_environments()` for provider-neutral reconciliation.

## 9. Audit logging

Lifecycle events continue to use `LabSessionEvent` and include:

- Actor type and actor ID
- Session ID
- Environment ID
- Operation correlation ID
- Event type
- UTC timestamp
- Sanitized payload/error code

Provider and lifecycle failures remain free of passwords, auth tokens, CSRF secrets and evidence contents.

## 10. Database changes

Added migration:

- `20261211_0004_phase3_environment_extension_count.py`

The migration is additive and forward-only:

- Adds `lab_environments.lease_extension_count`
- Defaults the count to zero
- Adds a non-negative check constraint

No migration was run against `database/redops.db`.

The migration was applied only to disposable copies and tested through the existing migration test.

Existing user, lab, session and submission tuples were compared and preserved across disposable migration tests.

Foreign-key integrity passed.

## 11. Tests added

Phase 3 regressions added to `tests/test_phase2_lifecycle.py` include:

- Cross-user lifecycle authorization
- IDOR prevention across inspect, health, stop, reset, destroy and extend
- Idempotency type/session scoping
- Idempotency conflicts
- Concurrent duplicate start handling
- Concurrent lease extension bounds
- Provider timeout persistence
- Retry exhaustion
- Stuck stopping/resetting/cleaning reconciliation
- Existing fake-provider failures

Existing Phase 1/Phase 2 tests remain preserved.

## 12. Actual test execution

Final full suite:

```text
55 passed, 3 warnings
```

Test scope includes:

- Existing authentication and lab API regressions
- Phase 1 manifest, model and migration tests
- Phase 2 fake provider and lifecycle tests
- Phase 3 authorization, timeout, retry and reconciliation tests

Warnings are existing Starlette/Alembic deprecation warnings.

## 13. Remaining issues

- Distributed multi-worker lifecycle locking is not implemented.
- PostgreSQL production behavior is not claimed or tested.
- Timeout handling is bounded by provider exceptions, not enforced with a real network timeout implementation.
- External provider calls do not yet use an asynchronous worker/outbox.
- No real Docker provider exists.
- No target gateway exists.
- Evidence binary storage remains out of scope.
- Public anonymous sessions remain out of scope.
- No background lease expiration scheduler exists.
- No real external network or container test environment exists.
- Windows Docker/Burp compatibility remains unverified.

## 14. Database and application safety

Confirmed:

- Original database SHA-256 remained unchanged:

`B53CA8AFFF9FBD257392C682EE89C5D1AF381F0B49DD04FEA6072C1B440BFFA5`

- No migration was run against `database/redops.db`.
- Existing credentials and roles were not modified.
- Existing users, labs, sessions and submissions were not reset.
- Docker was not installed or used.
- No real lab target was started.
- The application on port 8000 was not restarted or changed.

## 15. Phase 3 completion status

Phase 3 acceptance criteria implemented and tested:

- Authorization and IDOR protections
- Scoped idempotency
- Transaction boundaries for provider calls
- In-process concurrency protection
- Lease extension persistence and bounds
- Bounded retries and timeout recording
- Expanded reconciliation
- Sanitized lifecycle audit events

Phase 3 is complete for the existing local SQLite/fake-provider architecture. Distributed worker safety and real provider execution remain explicit future-work boundaries.
