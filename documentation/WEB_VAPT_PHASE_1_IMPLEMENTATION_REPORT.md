# RedOps Arena - Web VAPT Phase 1 Implementation Report

**Report date:** 2026-12-11

## Status

Phase 1 implementation work for domain models, strict manifest validation, the validator registry foundation, release services, and disposable-copy migration testing was implemented.

The full Web VAPT Phase 1 acceptance scope is not complete. Runtime lifecycle implementation, public anonymous sessions, evidence authorization/storage, gateway behavior, Docker integration, and Windows/Burp compatibility remain pending.

## 1. Files created

- `backend/lab_engine/manifest.py`
- `backend/lab_engine/validator_registry.py`
- `backend/migrations/versions/20261211_0002_phase1_lab_releases_and_runtime_domain.py`
- `tests/test_phase1_lab_engine.py`
- `documentation/WEB_VAPT_PHASE_1_IMPLEMENTATION_REPORT.md`

## 2. Files modified

- `backend/models/lab.py`
- `backend/models/__init__.py`
- `backend/lab_engine/services/lab_service.py`

Pre-existing modified and untracked workspace files were preserved.

## 3. Database models and relationships

Added domain models:

- `LabRelease`
- `LabTargetSpec`
- `LabScopeEntry`
- `LabObjective`
- `LabHint`
- `LabEnvironment`
- `LabOperation`
- `LabObjectiveProgress`
- `LabFinding`
- `LabEvidence`
- `LabSessionEvent`

The existing `LabSession` model now has an optional `release_id` foreign key. Historical sessions can retain `release_id=None`, preserving compatibility with existing session records.

Relationship and retention behavior includes:

- Lab to LabRelease: one-to-many
- LabRelease to targets, scope entries, objectives and hints: one-to-many
- LabSession to LabRelease: optional many-to-one
- LabSession to LabEnvironment: one-to-one
- LabSession to operations, progress, findings and audit events
- Finding to evidence: one-to-many
- Release deletion restricted by session history
- Evidence storage keys are opaque private references, not public paths

## 4. Manifest schema

The strict manifest schema is in `backend/lab_engine/manifest.py` and uses Pydantic strict model configuration.

Supported content:

- Manifest schema version
- Lab identity and semantic release version
- Experience modes:
  - `individual`
  - `full_application`
  - `blind_bounty`
- Release access policy:
  - `authenticated`
  - `public_anonymous`
- Target service keys
- Approved image references
- Immutable SHA-256 image digests
- Internal ports
- HTTP or TCP health checks
- Host aliases, ports and literal allowed paths
- Visible and hidden objectives
- Registered validator identities and versions
- Typed validator configuration
- Hint tiers and hint costs
- CPU, memory, storage, PID and container limits
- Session duration, extensions and extension limits

Validation rejects:

- Unknown or unsupported fields
- Invalid ports
- Invalid resource limits
- Malformed scope entries
- Public target ports
- Host mounts or host paths
- Arbitrary image references
- Unpinned images
- Duplicate targets
- Duplicate objectives
- Duplicate hints
- Duplicate scope entries
- Unknown target references
- Unknown validator identities or versions
- Invalid typed validator configuration
- Manifest egress permissions

Canonical manifest JSON is used for snapshot storage and SHA-256 digest generation.

## 5. Validator registry

The registry foundation is in `backend/lab_engine/validator_registry.py`.

Registry keys are the `(validator_id, validator_version)` pair. Registered implementations are trusted server-side callables. Registration rejects duplicate keys and unknown declarations are rejected.

The harmless example validator is:

- ID: `harmless_marker`
- Version: `1`
- Configuration: `marker`
- Behavior: returns `pass` or `inconclusive` based only on a typed server-side test context

No manifest-supplied expression, plugin, SQL, command, Python code or executable content is evaluated or executed.

## 6. Release services

The service foundation in `backend/lab_engine/services/lab_service.py` provides:

- Strict manifest validation
- Target and scope validation
- Canonical manifest digest calculation
- Immutable draft release creation
- Release snapshot creation
- Release publication
- Release archiving
- Release listing and retrieval
- Modification prevention for published releases
- Learner-safe release projection that removes hidden objectives and validator details

Published releases cannot change their lab, version, snapshot, digest, experience mode or access policy. Revisions must use a new release record and version.

## 7. Database migration safety

Migration:

- `20261211_0001_safe_baseline_and_auth_sessions.py` remains the baseline.
- `20261211_0002_phase1_lab_releases_and_runtime_domain.py` is an additive, forward-only migration.
- The migration has no downgrade implementation and refuses to destructively downgrade data.

Migration testing used a disposable copy of `database/redops.db` and a temporary SQLite database.

Tested copy:

- Applied the Alembic migration chain to `head`.
- Recorded `users`, `labs`, `lab_sessions`, and `lab_submissions` tuples before migration.
- Compared those tuples after migration.
- Verified the new `lab_sessions.release_id` column exists.
- Ran `PRAGMA foreign_key_check`.
- Verified no foreign-key violations were reported.

The original database was not opened for migration. The original database hash was unchanged:

`B53CA8AFFF9FBD257392C682EE89C5D1AF381F0B49DD04FEA6072C1B440BFFA5`

## 8. Test coverage

Added tests cover:

- Valid manifest validation
- Canonical release snapshots and digests
- Unknown and unsupported manifest fields
- Duplicate target identifiers
- Duplicate objective identifiers
- Duplicate hint tiers
- Duplicate scope entries
- Invalid ports
- Invalid resource limits
- Malformed scope paths
- Unapproved image references
- Unknown validator identifiers
- Invalid validator configuration
- Hidden objective filtering
- Published-release immutability
- Historical session compatibility
- One-to-one environment relationships
- Operation idempotency constraints
- Evidence private storage references
- Validator registry registration and unknown-validator rejection
- Disposable-copy Alembic migration preservation

## 9. Test results

- Phase 1 focused tests: `13 passed`
- Full project suite: `28 passed`
- Existing authentication and lab API regression suite: `15 passed`
- Two Starlette/Alembic deprecation warnings were reported.

The full project test run was:

```text
28 passed, 2 warnings
```

## 10. Original database and running application

Confirmed:

- The original `database/redops.db` was not migrated.
- Existing database records were not reset or modified.
- No Docker runtime was installed.
- No application container or target was started.
- The application running on port 8000 was not restarted or changed.
- Existing authentication and lab APIs remain available.

## 11. Unresolved security concerns

- Public anonymous sessions and capability cookies are not implemented.
- Evidence content storage, quota limits and evidence deletion/retention enforcement require implementation.
- Docker host isolation and image trust enforcement remain future runtime work.
- Loopback gateway binding, credential stripping and scope enforcement remain unverified.
- Windows Docker Desktop/WSL2 networking and egress isolation remain unverified.
- Windows loopback, Burp proxy and local certificate trust compatibility remain unverified.
- Public deployment remains intentionally out of scope.

## 12. Remaining Phase 1 work

The following acceptance areas remain incomplete:

- Fake runtime provider lifecycle implementation
- Provision, start, stop, reset, destroy and health operation state machines
- Idempotent operation and retry behavior
- Session lease enforcement
- Evidence private storage and learner authorization
- Anonymous session capability protection
- Public individual-release authorization
- Gateway implementation
- CSRF and cross-session evidence protections
- Docker-compatible Windows testing
- Final documentation for Windows, Burp and certificate trust
- Running migration against the original database (not performed and not authorized)
