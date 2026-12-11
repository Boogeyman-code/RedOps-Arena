# RedOps Arena - Phase 5 Database Schema Repair Report

**Report date:** 2026-12-12

## Status

Forward-only Alembic repair migration `20261212_0006` was created and tested exclusively against disposable SQLite copies.

Migration `20261212_0006` was not applied to `database/redops.db`.

The repair migration adds or verifies:

- `lab_sessions.release_id`
- `fk_lab_sessions_release_id`
- `ix_lab_sessions_release_id`
- `uq_active_lab_session_release`

## Migration created

File:

- `backend/migrations/versions/20261212_0006_repair_lab_session_schema.py`

Migration graph:

```text
20261211_0005 -> 20261212_0006
```

## Repair behavior

The migration:

- Requires SQLite.
- Requires `lab_sessions` to exist.
- Requires `lab_releases` to exist.
- Fails clearly if `lab_sessions` or `lab_releases` is missing.
- Validates the existing `release_id` type and nullability.
- Uses Alembic batch operations when the column or foreign key is missing.
- Adds the nullable column with `ForeignKey("lab_releases.id", ondelete="RESTRICT")`.
- Uses foreign-key name `fk_lab_sessions_release_id`.
- Creates `ix_lab_sessions_release_id` if missing.
- Creates `uq_active_lab_session_release` if missing.
- Refuses mismatched types, nullability, foreign keys or index definitions.
- Does not delete or update existing session rows.
- Does not backfill `release_id`.

Historical sessions remain `release_id=NULL`.

## Exact active-session index

The repair creates or verifies:

```sql
CREATE UNIQUE INDEX uq_active_lab_session_release
ON lab_sessions (user_id, lab_id, release_id)
WHERE status = 'active' AND release_id IS NOT NULL
```

## Migration tests created

File:

- `tests/test_migration_0006_repair.py`

Tests include:

1. Disposable copy of `database/redops.db`
2. Application of migration 0006 to revision head
3. Verification of `release_id`
4. Verification of `lab_releases.id` foreign key
5. Verification of `ix_lab_sessions_release_id`
6. Verification of exact active-session partial unique index
7. Preservation of all four existing session rows
8. Preservation of all session tuple prefixes
9. Verification of NULL `release_id` values
10. Preservation of user, lab and submission record counts
11. `PRAGMA foreign_key_check`
12. `PRAGMA integrity_check`
13. Migration revision `20261212_0006`
14. No-op behavior when repair elements already exist
15. Direct repeated upgrade behavior
16. Rejection of a mismatched active-session index

## Migration test results

Migration-specific suite:

```text
4 passed
```

Full project suite:

```text
86 passed, 1 skipped, 11 warnings
```

Warnings are existing Starlette/Alembic/FastAPI deprecation warnings.

The skipped test is the controlled live Docker integration test.

## Disposable database verification

The disposable copy test verified:

- Existing user count unchanged
- Existing lab count unchanged
- Existing session count unchanged at four rows
- Existing submission count unchanged
- Existing session IDs and original session columns preserved
- All existing session `release_id` values are `NULL`
- Foreign-key check returned no violations
- SQLite integrity check returned `ok`
- Alembic revision became `20261212_0006`

The already-repaired copy test verified:

- Migration 0006 is no-op when revision elements are already present
- Direct repeated migration execution also leaves rows unchanged
- Foreign-key integrity remains valid
- SQLite integrity remains valid

The mismatch test verified that an incorrect active-session index causes a clear migration failure instead of silent repair or data loss.

## Original database safety

The migration tests copied the original database and verified that its hash did not change within each test. The final observed database hash is:

```text
DEF6F38CC4B01FDAB220E3B423A8B5745521F29B9130F3FD64581B78F9D56D6E
```

Confirmed:

- Migration 0006 was not applied to `database/redops.db`.
- No original database table or row was changed.
- No original migration revision was changed.
- No users, labs, sessions or submissions were modified.
- No evidence records were modified.
- No Docker containers or resources were started.
- The running application configuration was not changed.
- Fake runtime provider configuration was not changed.

The earlier audit snapshot hash was `B53CA8AFFF9FBD257392C682EE89C5D1AF381F0B49DD04FEA6072C1B440BFFA5`. The live database hash later observed was `DEF6F38CC4B01FDAB220E3B423A8B5745521F29B9130F3FD64581B78F9D56D6E`; this audit did not attribute that difference to a migration because no migration or repair write was directed at the original database. The running application remained active and could independently perform normal database writes.

## Remaining migration risks

- The migration has not been applied to the live database.
- SQLite batch table recreation still depends on preserving the exact existing table, foreign keys and indexes.
- A differently named or unexpectedly shaped foreign key is considered unsafe and fails clearly.
- An unexpected active-session index shape fails clearly.
- The migration does not repair missing or corrupted `lab_releases` data.
- The migration does not invent historical release mappings.
- The live database’s existing Alembic stamp must be advanced to `20261212_0006` only after application and review.
- Live application downtime and backup procedures remain necessary before the next authorized application of the migration.

## Review status

Implementation and disposable testing are complete.

Migration 0006 is waiting for review and explicit approval before application to `database/redops.db`.
