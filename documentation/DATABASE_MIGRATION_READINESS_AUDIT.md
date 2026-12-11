# RedOps Arena - Database Migration Readiness Audit

**Audit date:** 2026-12-12
**Mode:** Read-only
**Scope:** SQLite migration and schema readiness

## Status

The audit found that the existing database is marked at repository head but does not contain the complete schema declared by the SQLAlchemy models and migration chain.

The known application error is reproducible from the schema mismatch:

```text
sqlite3.OperationalError: table lab_sessions has no column named release_id
```

No database records, migration state, files or user accounts were changed during this audit.

## 1. Running application database

The application loads configuration through `backend/config.py`.

- It loads `D:\RedOps Arena\.env` if the file exists.
- No `.env` file currently exists.
- `REDOPS_DATABASE_URL` is not set.
- The application fallback database URL is:

```text
sqlite:///D:/RedOps Arena/database/redops.db
```

The running uvicorn process is started with:

```text
uvicorn backend.app:app --reload
```

No process-specific database override was observed.

## 2. Alembic database

Alembic configuration:

- `alembic.ini` declares `sqlite:///./database/redops.db`.
- `backend/migrations/env.py` overrides this setting with `settings.database_url`.
- The effective database is therefore:

```text
D:\RedOps Arena\database\redops.db
```

## 3. Path comparison

Both the application configuration and Alembic resolve to the same absolute database file:

```text
D:\RedOps Arena\database\redops.db
```

## 4. Current Alembic revision

The live database contains:

```text
20261211_0005
```

This value is present in the `alembic_version` table.

## 5. Repository migration head

The repository migration graph has one head:

```text
20261211_0005
```

## 6. Migration chain

The complete repository chain is:

```text
20261211_0001_safe_baseline_and_auth_sessions
  -> 20261211_0002_phase1_lab_releases_and_runtime_domain
  -> 20261211_0003_phase2_active_release_session_index
  -> 20261211_0004_phase3_environment_extension_count
  -> 20261211_0005_phase5_private_evidence_content
```

Alembic has no pending migration from the recorded revision to repository head.

## 7. Release reference migration

[20261211_0002_phase1_lab_releases_and_runtime_domain.py](/d:/RedOps%20Arena/backend/migrations/versions/20261211_0002_phase1_lab_releases_and_runtime_domain.py:40) introduces `lab_sessions.release_id`.

The live database lacks:

- `lab_sessions.release_id`
- `ix_lab_sessions_release_id`
- `fk_lab_sessions_release_id`
- `uq_active_lab_session_release`
- The release foreign-key relationship on `lab_sessions`

This means the database is marked at migration head even though an earlier additive column is missing.

## 8. Live `lab_sessions` schema

The live `lab_sessions` table contains:

```text
id
user_id
lab_id
status
started_at
completed_at
```

The current SQLAlchemy `LabSession` model requires:

```text
id
user_id
lab_id
release_id
status
started_at
completed_at
```

Missing model column:

```text
release_id
```

The live table has four rows.

Live indexes include:

- `ix_lab_sessions_id`
- `ix_lab_sessions_lab_id`
- `ix_lab_sessions_user_id`

Missing indexes include:

- `ix_lab_sessions_release_id`
- `uq_active_lab_session_release`

## 9. Other model and database differences

All model tables exist in the live database.

Columns for the other Phase 1 through Phase 5 models match the SQLAlchemy metadata.

Additional inconsistencies observed:

- `lab_environments.lease_extension_count` exists and has server default `0`.
- `lab_evidence.content_text` exists.
- `lab_findings.reproduction_steps` exists.
- The live `lab_evidence` table does not include the named `ck_lab_evidence_byte_size` check constraint.
- The live `lab_sessions` table does not include the Phase 2 active-session partial unique index.
- The live `lab_sessions` table does not include a release foreign key.

The exact reason for the inconsistent revision/schema state could not be determined from read-only metadata. Likely possibilities include manual stamping, partial migration execution or database creation from models before migrations were completed. This audit does not determine intent or assign blame.

## 10. Record counts

Read-only record counts:

```text
users:             2
labs:              5
lab_sessions:      4
lab_submissions:   1
lab_releases:      0
lab_environments:  0
lab_evidence:      0
```

`PRAGMA foreign_key_check` returned no violations.

## 11. Migration safety assessment

### Migration 0001

- Creates missing baseline tables.
- Validates existing required columns.
- Creates auth-session indexes.
- Does not delete or reset existing data.

### Migration 0002

- Creates Phase 1 release/runtime tables.
- Recreates `lab_sessions` through SQLite batch alteration.
- Adds `release_id` as nullable.
- Adds the release foreign key and release index.
- Adds many additive tables and indexes.

This migration is not currently pending, so normal `alembic upgrade` does not repair the live database.

### Migration 0003

- Creates a partial unique index for active released sessions.
- Has no table recreation or row deletion.

### Migration 0004

- Adds `lease_extension_count`.
- Uses server default `0`.
- Backfills SQLite existing rows through the non-null default.
- Adds a non-negative check constraint through batch alteration.

### Migration 0005

- Adds nullable `content_text`.
- Adds nullable `reproduction_steps`.
- Adds a byte-size check constraint through batch alteration.

### Destructive operations

No repository migration:

- Deletes database rows
- Drops or recreates the entire database
- Truncates users
- Truncates labs
- Truncates sessions
- Truncates submissions
- Requires a non-null existing column without a default

Migration 0002 does recreate a table rather than changing it in place. It must be validated against an exact copy because SQLite implementation and foreign-key state can affect existing rows.

Migration 0004 adds a non-null column with a zero default, providing automatic value population.

Migration 0005 adds nullable columns, requiring no backfill.

## 12. Safe upgrade recommendation

A normal `alembic upgrade head` is not sufficient because the database is already stamped at head.

Recommended repair sequence:

1. Stop the uvicorn reloader and application process.
2. Stop any additional workers or processes using the database.
3. Create a timestamped backup copy of `database/redops.db`.
4. Store the backup outside `database/`.
5. Verify the backup with:

```sql
PRAGMA integrity_check;
PRAGMA foreign_key_check;
```

6. Copy the database to a disposable test directory.
7. Create a new forward repair migration that:
   - Detects whether `lab_sessions.release_id` exists.
   - Adds `release_id` only if missing.
   - Adds the named release foreign key.
   - Creates `ix_lab_sessions.release_id` if missing.
   - Creates `uq_active_lab_session_release` if missing.
   - Verifies the evidence byte-size constraint if needed.
8. Test the repair migration against the disposable copy.
9. Compare legacy tuples for:
   - `users`
   - `labs`
   - `lab_sessions`
   - `lab_submissions`
10. Verify foreign-key integrity and required columns on the copy.
11. Optionally correct the Alembic revision state only if the new repair migration is intended to become the next canonical revision.
12. Apply the validated repair migration to the backed-up working database only after review.
13. Restart the application.
14. Verify:
   - Existing lab/session records remain available.
   - `LabSession.release_id` reads return `NULL` for historical rows.
   - Historical session rows do not receive runtime environments.
   - Existing authentication and lab API regressions pass.

## Read-only conclusion

The known release-column error is a real schema inconsistency:

- Alembic claims revision `20261211_0005`.
- `lab_sessions.release_id` is absent.
- Normal migration upgrade has no pending repair step.

The database is not safe to "repair" by blindly upgrading or recreating it.

Use a backup, disposable-copy migration test and a new forward repair migration.

No migration, database edit or application modification was performed during this audit.
