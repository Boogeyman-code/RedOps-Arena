# RedOps Arena — Dashboard and Web VAPT Lab Catalogue Audit Report

**Date:** 2026-06-12
**Scope:** Read-only audit of the dashboard, Web VAPT lab catalogue, backend API, and frontend rendering.
**Constraint:** No files modified, no migrations run, no database records changed.

---

## 1. Why Does the Dashboard Display Exactly Four Published Labs?

**Root cause: `seed.py` only seeds 3 labs, but the database already had 1 lab from a prior seed run.**

`backend/seed.py` seeds exactly 3 slugs: `sql-injection-basics`, `xss-reflected`, `idor-lab`. The `GET /api/labs/` route in `backend/api/lab_routes.py` (`get_all_labs`) hard-forces `status_filter = "published"` for non-admin users. The database therefore returns only rows with `status = 'published'`. The count of 4 means one additional lab was inserted into the database outside of the current seed file — likely from an earlier manual insert or a prior version of the seed.

**Expected vs actual:**

| Source | Count |
|---|---|
| Manifests on disk (`labs/web/*/manifest.json`) | 5 |
| Seed file (`backend/seed.py`) seeds | 3 |
| Database published rows | 4 |
| Catalogue API (`GET /api/labs/`) returns | 4 |

The seed and the manifests are **completely disconnected** — the seed creates plain `Lab` rows with no `LabRelease`, while the manifest system uses `LabRelease` rows. The dashboard is showing seed-sourced rows, not manifest-sourced rows.

---

## 2. File-Upload Lab Status

**File:** `labs/web/file-upload/manifest.json` — manifest exists and is structurally valid.
**File:** `labs/web/catalog.py` — `load_phase5_catalog()` lists `file-upload` in `LAB_DIRECTORY_NAMES` and would load it successfully.

**However:** `load_phase5_catalog()` is **never called anywhere in the backend**. It is defined in `labs/web/catalog.py` but has no import or invocation in `app.py`, `lab_service.py`, or any route.

The file-upload lab is therefore:
- ✅ Present on disk with a valid manifest
- ✅ Registered in `labs/web/catalog.py`
- ❌ Never imported, never inserted into the database
- ❌ Not published, not visible in the API or dashboard

---

## 3. Why Are There Two SQL Injection Entries?

There are **two separate, unrelated SQL Injection records** with different origins:

| Source | Slug | Title | How created |
|---|---|---|---|
| `backend/seed.py` | `sql-injection-basics` | SQL Injection Basics | Seeded directly as a `Lab` row, no `LabRelease` |
| `labs/web/sql-injection/manifest.json` | `sql-injection-basics` | SQL Injection Basics | Manifest on disk, never imported |

The slugs are identical (`sql-injection-basics`), but the seed row has no `LabRelease` attached. If the manifest were ever imported via `create_draft_release()` in `lab_service.py`, it would attempt to create a `Lab` + `LabRelease` for the same slug, which would either conflict on the unique constraint or create a second row. The two entries visible in the dashboard are the seed row plus a duplicate inserted by a prior seed run.

---

## 4. Catalogue Flow Trace

```
labs/web/*/manifest.json          ← 5 manifests exist on disk
        ↓
labs/web/catalog.py               ← load_phase5_catalog() defined but NEVER CALLED
        ↓ (broken — no connection to the running application)
backend/seed.py                   ← inserts plain Lab rows directly, bypasses manifest system
        ↓
database: labs table              ← 4 published rows (seed-sourced, no LabRelease)
        ↓
GET /api/labs/                    ← lab_routes.py → get_all_labs()
  → lab_service.list_labs()       ← queries Lab table, filters status='published'
        ↓
frontend: script.js → loadLabs()  ← fetches /api/labs/, renders lab cards
        ↓
index.html #lab-grid              ← renders cards with title, description, difficulty, status badge
```

The `LabRelease` system (`create_draft_release`, `publish_release` in `lab_service.py`) is fully implemented but **never exercised** — no admin CLI, no import route, and no seed path calls it.

---

## 5. "Create Session" Button — API Call Analysis

**File:** `frontend/statics/js/script.js` → `startLab()` function

The button calls `POST /api/labs/{lab.id}/start` with the CSRF token header. This maps to `start_student_lab()` in `backend/api/lab_routes.py`, which calls `lab_service.start_lab_session()`. The session service creates a `LabSession` row with `release_id = NULL` (since seed labs have no release).

**Current issue:** The `lab_sessions` table in the database was created before `release_id` was added to the `LabSession` model. `Base.metadata.create_all()` does not alter existing tables, so the column is missing from the live database. This causes a `500 Internal Server Error` (`table lab_sessions has no column named release_id`) when the button is clicked.

The button logic itself is correct — the frontend accurately communicates the limitation with:
> *"Session #N is recorded. An interactive lab runtime is not connected yet."*

---

## 6. Dashboard Statistics — Real API Support vs Placeholders

| Stat Card | Backend Support | Verdict |
|---|---|---|
| Published Labs (`#available-labs-count`) | ✅ Real — count derived from `GET /api/labs/` in `loadLabs()` | **Live** |
| Completed Labs | ❌ No API endpoint for completion history | **Placeholder** — hardcoded "Not available" in `index.html` |
| Active Sessions | ❌ No `GET /api/labs/sessions/` list endpoint | **Placeholder** — hardcoded "Not available" in `index.html` |
| Learning Progress | ❌ No progress aggregation endpoint | **Placeholder** — hardcoded "Not available" in `index.html` |

---

## 7. Tracking Session vs Interactive Lab Environment

The frontend **does** communicate the distinction, but only after a session is created. In `startLab()` in `script.js`:

```js
setFeedback(`Session #${result.id} is recorded. An interactive lab runtime is not connected yet.`, "success");
```

And in `index.html` the lab catalogue subtitle reads:
> *"Published entries can create a tracking session. Interactive targets and guided instructions are not available yet."*

However, the button label **"Create session"** does not distinguish between a tracking session and a live environment session before the user clicks it. A learner could reasonably expect clicking it launches an interactive lab.

---

## 8. Frontend Errors, Missing API Integrations, and Misleading Labels

| # | File | Issue |
|---|---|---|
| 1 | `script.js` → `initializeAuthentication()` | Auth dialog auto-opens on every unauthenticated page load — aggressive UX. |
| 2 | `index.html` — Training categories section | Lists 6 categories as static HTML with no connection to actual lab data. Category 06 "Advanced Web Exploitation" has no corresponding lab or manifest. |
| 3 | `script.js` → `startLab()` | Button label "Create session" is misleading — implies an interactive environment. |
| 4 | `index.html` — Notifications panel | Hardcoded "Notifications are not available yet." — no backend support. |
| 5 | `backend/seed.py` | Seeds slugs `xss-reflected` and `idor-lab`, but manifests use `xss-reflected-stored` and `idor-broken-access-control`. Permanently mismatched. |
| 6 | `labs/web/catalog.py` → `load_phase5_catalog()` | Defined but never called — the entire Phase 5 manifest system is unreachable from the running application. |
| 7 | `backend/app.py` | No admin CLI or import route exists to call `create_draft_release()` or `publish_release()` — the release pipeline is fully implemented but has no entry point. |
| 8 | `database/redops.db` | `lab_sessions` table is missing the `release_id` column — schema is stale relative to the current `LabSession` model. Causes 500 on `POST /api/labs/{id}/start`. |

---

## Prioritized Recommended Fixes

### P1 — Critical (breaks expected functionality)

1. **Migrate the stale database schema** — add the missing `release_id` column to `lab_sessions` and any other columns added since the table was first created. Use Alembic (`backend/migrations/`) which is already configured.
2. **Connect `load_phase5_catalog()` to an import path** — call it from a seed or CLI command so manifest labs reach the database via `create_draft_release()` + `publish_release()`.
3. **Fix slug mismatches** — align `seed.py` slugs (`xss-reflected`, `idor-lab`) with manifest slugs (`xss-reflected-stored`, `idor-broken-access-control`), or remove the seed rows and replace them with manifest-sourced rows.
4. **Remove the duplicate `sql-injection-basics` seed row** that has no `LabRelease`.

### P2 — High (misleading to users)

5. **Rename "Create session" button** to "Start tracking session" to accurately reflect that no interactive environment is launched.
6. **Add an admin CLI entry point** (e.g. in `backend/cli.py`) to call `create_draft_release()` and `publish_release()` so the manifest pipeline is actually usable.

### P3 — Medium (incomplete features)

7. **Implement `GET /api/labs/sessions/`** (list user sessions) to back the "Active Sessions" stat card.
8. **Implement a completion/progress aggregation endpoint** to back the "Completed Labs" and "Learning Progress" stat cards.

### P4 — Low (polish)

9. **Make the auth dialog opt-in** — trigger on "Sign in" click rather than auto-opening on every unauthenticated page load.
10. **Make the Training Categories section data-driven** from the actual lab catalogue rather than static HTML.
11. **Remove or implement the Notifications feature** — currently a dead UI element with no backend support.

---

*This report was produced by a read-only audit. No files were modified, no migrations were run, and no database records were changed.*
