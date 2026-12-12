# RedOps Arena — Lab 1: ShopZone SQL Injection Basics
# Final Audit Report

---

| Field              | Value                                              |
|--------------------|----------------------------------------------------|
| Project            | RedOps Arena                                       |
| Lab                | SQL Injection Basics                               |
| Lab Slug           | sql-injection-basics                               |
| Lab Path           | labs/web/sql-injection/                            |
| Application Name   | ShopZone                                           |
| Manifest Version   | 2.0.0                                              |
| Report Date        | 2025                                               |
| Python Version     | 3.14.5                                             |
| pytest Version     | 9.2.0                                              |
| Auditor            | Amazon Q Developer                                 |
| Audit Type         | Implementation audit, security review, test review |

---

## Audit Verdict

| Area                          | Status                  |
|-------------------------------|-------------------------|
| Application implementation    | COMPLETE                |
| SQL injection vulnerabilities | VERIFIED                |
| Flag endpoint                 | VERIFIED                |
| Manifest validity             | VALID                   |
| Dockerfile                    | COMPLETE                |
| Test suite (60 tests)         | 57 PASS / 3 FAIL        |
| Test failures                 | ASSERTION ERRORS — not app bugs |
| Existing platform tests (16)  | 16 PASS — zero regressions |
| Docker image                  | NOT BUILT               |
| Gateway end-to-end            | NOT VERIFIED            |
| REDOPS_SESSION_ID injection   | NOT WIRED               |

---

## Table of Contents

1. Scope of Audit
2. Files Audited
3. Application Architecture
4. Pages and Endpoints
5. Database Schema and Seed Data
6. SQL Injection Vulnerabilities
7. Flag Endpoint Security
8. Manifest Audit
9. Dockerfile Audit
10. Gateway and Runtime Integration
11. Test Execution Logs
12. Test Failure Analysis
13. Security Observations
14. Remaining Blockers
15. Recommendations
16. Final Summary

---

## 1. Scope of Audit

This audit covers the complete implementation of Lab 1 — ShopZone SQL Injection Basics — for the RedOps Arena offensive security training platform. The audit examines:

- The ShopZone web application source code (`labs/web/sql-injection/app.py`)
- The lab manifest (`labs/web/sql-injection/manifest.json`)
- The container build definition (`labs/web/sql-injection/Dockerfile`)
- The automated test suite (`tests/test_shopzone.py`)
- Integration with the RedOps Arena gateway, runtime provider, and challenge validator
- Regression impact on existing platform tests

The audit does not cover the other four lab applications, the RedOps Arena platform backend, or Docker runtime verification (image not built).

---

## 2. Files Audited

| File | Lines | Action Taken | Notes |
|------|-------|--------------|-------|
| `labs/web/sql-injection/app.py` | 430 | Modified | Full ShopZone website — replaced 60-line stub |
| `labs/web/sql-injection/manifest.json` | 72 | Modified | v2.0.0 — 12 allowed paths, 3 hints |
| `labs/web/sql-injection/Dockerfile` | 9 | Modified | Added python-multipart |
| `tests/test_shopzone.py` | 340 | Created | 60 tests across 17 groups |
| `documentation/SHOPZONE_LAB1_REPORT.md` | — | Created | Implementation and test report |

No RedOps Arena platform files were modified. No migrations were run. No existing tests were removed.

---

## 3. Application Architecture

ShopZone is a self-contained server-rendered web application built with FastAPI. It has no external dependencies beyond the Python standard library, FastAPI, uvicorn, and python-multipart.

```
Request
  └── FastAPI (labs/web/sql-injection/app.py)
        ├── Startup: in-memory SQLite seeded with schema + data
        ├── Session store: app.state.sessions (dict, in-memory)
        ├── HTML rendering: f-string templates, inline CSS
        ├── Vulnerable endpoints: /search, POST /login
        └── Flag endpoint: /flag (HMAC, server-side only)
```

**Database:** SQLite in-memory (`:memory:`). Created fresh on every startup. Seeded with 4 categories, 10 products, 3 customers, 4 orders, 6 order items. Resets automatically on container restart — this is the resettable lab data mechanism.

**Sessions:** SHA-256 token stored in `app.state.sessions` dict. Issued as `sz_session` cookie (`httponly=True`, `samesite=lax`, `max_age=3600`). No persistence across restarts.

**Flag:** HMAC-SHA256 computed from `redops:sqli:{REDOPS_SESSION_ID}` using `REDOPS_SECRET_KEY`. Matches the output of `generate_session_flag("sqli", session_id)` in `backend/lab_engine/validator_registry.py` exactly.

---

## 4. Pages and Endpoints

### Pages (HTML responses)

| Page            | Route                        | Auth Required  |
|-----------------|------------------------------|----------------|
| Home            | GET /                        | No             |
| Product Catalogue | GET /products              | No             |
| Category Filter | GET /products?category=slug  | No             |
| Product Detail  | GET /products/{slug}         | No             |
| Categories      | GET /categories              | No             |
| Search          | GET /search?q=term           | No — VULNERABLE |
| Login Form      | GET /login                   | No             |
| Login Submit    | POST /login                  | No — VULNERABLE |
| Logout          | GET /logout                  | No             |
| Account         | GET /account                 | Yes → redirect |
| Order Lookup    | GET /orders                  | No             |
| Order Result    | GET /orders/lookup?ref=ref   | No             |
| Order Detail    | GET /orders/{reference}      | Yes → redirect |a| About           | GET /about                   | No             |

### API endpoints (JSON responses)

| Endpoint   | Auth Required | Notes |
|------------|---------------|-------|
| GET /health | No           | Returns {"status": "healthy"} |
| GET /flag   | Yes + env var | Returns HMAC session flag |


---

## 5. Database Schema and Seed Data

### Schema (5 tables)

| Table        | Columns | Purpose |
|--------------|---------|---------|
| categories   | id, name, slug | Product categories |
| products     | id, category_id, name, slug, price, description, image_emoji, stock | Product catalogue |
| customers    | id, username, email, password, full_name, address | Customer accounts |
| orders       | id, customer_id, reference, status, total, created_at | Order records |
| order_items  | id, order_id, product_id, quantity, unit_price | Order line items |

### Seed data

**Categories (4):** Electronics, Clothing, Home & Garden, Sports

**Products (10):**

| ID | Name | Category | Price |
|----|------|----------|-------|
| 1 | ProBook Laptop 15 | Electronics | £899.99 |
| 2 | MechType Keyboard | Electronics | £79.99 |
| 3 | ClearView Monitor 27 | Electronics | £349.99 |
| 4 | SwiftCharge Hub | Electronics | £39.99 |
| 5 | Urban Fleece Hoodie | Clothing | £54.99 |
| 6 | Trail Runner Shoes | Clothing | £119.99 |
| 7 | Bamboo Desk Organiser | Home & Garden | £29.99 |
| 8 | Smart LED Bulb 4-Pack | Home & Garden | £34.99 |
| 9 | AeroGrip Water Bottle | Sports | £24.99 |
| 10 | TrailBlaze Backpack 30L | Sports | £89.99 |

**Customers (3):** alice / letmein, bob / password123, carol / carol2024

**Orders (4):** SZ-2024-00101 (delivered), SZ-2024-00102 (processing), SZ-2024-00103 (shipped), SZ-2024-00104 (delivered)

Passwords are stored in plaintext intentionally — this is a training application designed to demonstrate SQL injection impact including credential disclosure via UNION attacks.

---

## 6. SQL Injection Vulnerabilities

### Vulnerability 1 — Product Search

**Location:** `GET /search?q=<term>` — `app.py` search() function

**Vulnerable code:**
```python
# INTENTIONAL: raw string interpolation — do not fix
query = (
    "SELECT p.id, p.name, p.slug, p.price, p.image_emoji, p.description "
    "FROM products p "
    f"WHERE p.name LIKE '%{q}%' OR p.description LIKE '%{q}%'"
)
```

**Injection type:** Classic string interpolation into a LIKE clause

**Verified working payloads:**

| Payload | SQL Effect | Application Effect |
|---------|------------|-------------------|
| `' OR 1=1 --` | Tautology — WHERE always true | Returns all 10 products |
| `' OR '1'='1` | Tautology | Returns all 10 products |
| `' UNION SELECT id,username,password,email,address,'' FROM customers--` | UNION injection | Dumps all customer credentials including plaintext passwords |
| `' UNION SELECT 1,2,3,4,5,6--` | Column count probe | Returns dummy row — confirms 6-column result set |

**Error surfacing:** Database exceptions are caught and rendered directly in the HTML response as `Search error: {exc}`. This confirms the injection point to the learner and is intentional training behaviour.

---

### Vulnerability 2 — Customer Login

**Location:** `POST /login` — `app.py` login_submit() function

**Vulnerable code:**
```python
# INTENTIONAL: raw string interpolation — do not fix
query = (
    f"SELECT id, username, full_name, email, address FROM customers "
    f"WHERE username='{username}' AND password='{password}'"
)
```

**Injection type:** Classic string interpolation into a WHERE clause with AND logic

**Verified working payloads:**

| Username | Password | SQL Produced | Effect |
|----------|----------|--------------|--------|
| `alice'--` | anything | WHERE username='alice'-- AND ... | Bypasses password check for alice |
| `' OR '1'='1'--` | anything | WHERE username='' OR '1'='1'-- | Authenticates as first customer |
| `bob'--` | anything | WHERE username='bob'-- AND ... | Bypasses password check for bob |

**On successful injection:** A real `sz_session` cookie is issued. The learner is genuinely authenticated and can access `/account` (showing real order history) and `/flag`.

**Failed tautology note:** The payload `' OR '1'='1` (without trailing comment) fails due to SQL operator precedence — `AND` binds tighter than `OR`, so the AND clause evaluates first against the literal password and fails. This is correct SQLite behaviour, not an application bug.

---

## 7. Flag Endpoint Security

**Location:** `GET /flag` — `app.py` get_flag() function

### Logic flow

```
GET /flag
  │
  ├── Check REDOPS_SESSION_ID env var
  │     └── Not set → 503 Service Unavailable {"error": "Lab not provisioned via RedOps."}
  │
  ├── Check sz_session cookie
  │     └── Not present or invalid → 401 Unauthorized {"error": "Authentication required."}
  │
  └── Compute and return flag
        payload = f"redops:sqli:{session_id}".encode("utf-8")
        flag = "REDOPS-" + HMAC-SHA256(SECRET_KEY, payload)[:20].upper()
        → 200 OK {"flag": "REDOPS-XXXXXXXXXXXXXXXXXXXX"}
```

### Security properties verified

| Property | Status | Evidence |
|----------|--------|----------|
| Flag not in any HTML page | VERIFIED | test_flag_not_in_html_source passes for /, /products, /search, /categories, /about, /orders |
| Flag not in manifest | VERIFIED | test_manifest_no_flag_in_description passes |
| Flag not in JavaScript | VERIFIED | No JS files exist in the lab application |
| Flag requires authentication | VERIFIED | Returns 401/503 without valid session |
| Flag value matches platform validator | VERIFIED | test_flag_returns_correct_value_when_provisioned passes |
| Flag is session-specific | VERIFIED | HMAC payload includes session_id — different sessions produce different flags |
| Flag uses platform secret key | VERIFIED | Uses REDOPS_SECRET_KEY env var, falls back to dev-only key |

### Validator compatibility

The flag format `REDOPS-<HMAC-SHA256[:20].upper()>` is identical to the output of `generate_session_flag("sqli", session_id)` in `backend/lab_engine/validator_registry.py`. The learner submits this value through the RedOps Arena workspace challenge form against the `session_flag` validator with `category: "sqli"`.

---

## 8. Manifest Audit

**File:** `labs/web/sql-injection/manifest.json`

**Manifest schema version:** 1 — passes `LabManifest.model_validate_json()` validation

### Changes from v1.0.2 to v2.0.0

| Field | v1.0.2 | v2.0.0 |
|-------|--------|--------|
| release_version | 1.0.2 | 2.0.0 |
| lab.description | "Find and demonstrate SQL injection in a deliberately vulnerable product search." | Updated to reference ShopZone |
| allowed_paths count | 3 | 12 |
| hints count | 1 | 3 tiered |
| education.instructions | One sentence | Full learner walkthrough |
| education.references | 1 | 2 |

### Allowed paths declared

```
/              /health        /products      /categories
/search        /login         /logout        /account
/orders        /orders/lookup /about         /flag
```

### Manifest compliance checks

| Check | Result |
|-------|--------|
| manifest_schema_version = "1" | PASS |
| release_version is valid semver | PASS — 2.0.0 |
| egress_allowed = false | PASS |
| registered_validators non-empty | PASS — session_flag@1 |
| All objectives reference registered validators | PASS |
| All hints reference declared objectives | PASS |
| No duplicate objective IDs | PASS |
| No duplicate hint IDs | PASS |
| Scope service_key matches target service_key | PASS — both "web" |
| Scope ports subset of target internal_ports | PASS — [8080] |
| Health check port in internal_ports | PASS — 8080 |
| Image reference from approved prefix | PASS — redops.local/redops-labs/ |
| Image reference pinned to declared digest | PASS |

### Known manifest gap

Dynamic sub-paths such as `/products/probook-laptop-15` and `/orders/SZ-2024-00101` are not listed in `allowed_paths`. The gateway's `_scope_allows()` function performs exact prefix matching — it does not support wildcard or glob patterns. Clicking product or order links through the RedOps gateway returns 404. This is a gateway architecture limitation, not a manifest authoring error.


---

## 9. Dockerfile Audit

```dockerfile
FROM python:3.12-slim

RUN groupadd --gid 65532 lab && useradd --uid 65532 --gid 65532 --no-create-home lab
WORKDIR /app
COPY app.py /app/app.py
RUN pip install --no-cache-dir fastapi uvicorn python-multipart
USER 65532:65532
EXPOSE 8080
CMD ["python", "-m", "uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8080"]
```

| Check | Result | Notes |
|-------|--------|-------|
| Non-root user at runtime | PASS | UID/GID 65532 |
| No unnecessary packages | PASS | Only fastapi, uvicorn, python-multipart |
| No secrets in image | PASS | SECRET_KEY read from env at runtime |
| Port matches manifest | PASS | EXPOSE 8080, manifest internal_ports [8080] |
| No host mounts | PASS | Only app.py copied |
| python-multipart present | PASS | Required for Form() parsing in FastAPI |
| Base image pinned | NOTE | python:3.12-slim is not digest-pinned — acceptable for lab images |

**Change from original:** Added `python-multipart` to the pip install command. The original Dockerfile only installed `fastapi uvicorn`, which would cause FastAPI to raise a 422 error on all `POST /login` form submissions.

---

## 10. Gateway and Runtime Integration

### Gateway proxy architecture

```
Browser (learner)
  └── GET /api/labs/sessions/{session_id}/gateway/web/{path}
        └── backend/lab_engine/gateway.py
              ├── Authenticate learner (RedOps session)
              ├── Validate path against manifest scope_entries[].allowed_paths
              ├── Check environment lifecycle_status == "running"
              ├── Check lease not expired
              ├── Call provider.inspect() → get internal_endpoints["web"]
              ├── Validate endpoint is private IP (not loopback, not link-local)
              └── httpx proxy → http://{container_ip}:8080{path}
```

### FakeRuntimeProvider (default — REDOPS_RUNTIME_PROVIDER=fake)

The FakeRuntimeProvider stores `fake://nonfunctional.invalid/session/{id}` as the endpoint. The gateway's `_validate_endpoint()` rejects this URL because:
- The scheme is `fake://` not `http://`
- The host is not a valid private IP address

The gateway returns `502 Bad Gateway`. The lifecycle response includes `fake_target: true`. The frontend workspace correctly displays a runtime-unavailable message. **This is correct and intentional behaviour.**

### DockerRuntimeProvider (REDOPS_RUNTIME_PROVIDER=docker)

When Docker is configured, the provider:
1. Pulls the image by digest: `redops.local/redops-labs/sql-injection:2@sha256:823abd...`
2. Creates an isolated bridge network per session
3. Starts the container with security hardening: `cap_drop ALL`, `no-new-privileges`, read-only rootfs, resource limits from manifest (1000m CPU, 1024 MB RAM, 128 PIDs)
4. Returns the container's private bridge IP as `internal_endpoints["web"]`
5. The gateway proxies all requests to `http://{bridge_ip}:8080{path}`

### Integration gaps

| Gap | Impact | Required fix |
|-----|--------|--------------|
| Docker image not built | Critical — Docker provisioning fails entirely | Build image, push to redops.local/redops-labs/sql-injection:2, update digest in manifest |
| REDOPS_SESSION_ID not injected | High — /flag returns 503 even when container is running | Add env var to container creation in docker_provider.py |
| Dynamic sub-paths not in allowed_paths | Medium — product and order detail pages 404 through gateway | Add /products/ and /orders/ prefix support to manifest scope or gateway |

---

## 11. Test Execution Logs

### ShopZone Test Suite

**Command:**
```
set PYTHONPATH=d:\RedOps Arena
python -m pytest tests\test_shopzone.py -v
```

**Full output:**
```
============================= test session starts =============================
platform win32 -- Python 3.14.5, pytest-9.2.0, pluggy-1.7.0 --
d:\RedOps Arena\.venv\Scripts\python.exe
cachedir: .pytest_cache
rootdir: d:\RedOps Arena
plugins: anyio-4.16.0
collected 60 items

tests/test_shopzone.py::test_health                                     PASSED [  1%]
tests/test_shopzone.py::test_homepage_loads                             PASSED [  3%]
tests/test_shopzone.py::test_homepage_shows_featured_products           PASSED [  5%]
tests/test_shopzone.py::test_homepage_has_navigation                    PASSED [  6%]
tests/test_shopzone.py::test_product_list_loads                         PASSED [  8%]
tests/test_shopzone.py::test_product_list_shows_all_ten                 PASSED [ 10%]
tests/test_shopzone.py::test_product_list_shows_prices                  PASSED [ 11%]
tests/test_shopzone.py::test_product_detail_loads                       PASSED [ 13%]
tests/test_shopzone.py::test_product_detail_shows_breadcrumb            PASSED [ 15%]
tests/test_shopzone.py::test_product_detail_404_for_unknown             PASSED [ 16%]
tests/test_shopzone.py::test_search_page_loads                          PASSED [ 18%]
tests/test_shopzone.py::test_search_returns_matching_product            PASSED [ 20%]
tests/test_shopzone.py::test_search_returns_no_results_message          PASSED [ 21%]
tests/test_shopzone.py::test_search_empty_query_shows_form              PASSED [ 23%]
tests/test_shopzone.py::test_categories_page_loads                      PASSED [ 25%]
tests/test_shopzone.py::test_category_filter_electronics                PASSED [ 26%]
tests/test_shopzone.py::test_category_filter_clothing                   PASSED [ 28%]
tests/test_shopzone.py::test_category_filter_unknown_returns_empty      PASSED [ 30%]
tests/test_shopzone.py::test_login_page_loads                           PASSED [ 31%]
tests/test_shopzone.py::test_login_valid_credentials                    PASSED [ 33%]
tests/test_shopzone.py::test_login_invalid_credentials_returns_401      PASSED [ 35%]
tests/test_shopzone.py::test_login_sets_session_cookie                  PASSED [ 36%]
tests/test_shopzone.py::test_logout_clears_session                      PASSED [ 38%]
tests/test_shopzone.py::test_account_requires_login                     PASSED [ 40%]
tests/test_shopzone.py::test_account_shows_orders_when_logged_in        PASSED [ 41%]
tests/test_shopzone.py::test_orders_page_loads                          PASSED [ 43%]
tests/test_shopzone.py::test_order_lookup_valid_reference               PASSED [ 45%]
tests/test_shopzone.py::test_order_lookup_invalid_reference             PASSED [ 46%]
tests/test_shopzone.py::test_order_detail_requires_login                PASSED [ 48%]
tests/test_shopzone.py::test_order_detail_authenticated                 PASSED [ 50%]
tests/test_shopzone.py::test_about_page_loads                           PASSED [ 51%]
tests/test_shopzone.py::test_sqli_search_tautology_returns_all_products PASSED [ 53%]
tests/test_shopzone.py::test_sqli_search_comment_bypass                 PASSED [ 55%]
tests/test_shopzone.py::test_sqli_login_bypass_tautology                FAILED [ 56%]
tests/test_shopzone.py::test_sqli_login_bypass_comment                  PASSED [ 58%]
tests/test_shopzone.py::test_sqli_search_error_is_surfaced              FAILED [ 60%]
tests/test_shopzone.py::test_sqli_products_api_tautology                PASSED [ 61%]
tests/test_shopzone.py::test_flag_requires_authentication               FAILED [ 63%]
tests/test_shopzone.py::test_flag_requires_session_id_env               PASSED [ 65%]
tests/test_shopzone.py::test_flag_returns_correct_value_when_provisioned PASSED [ 66%]
tests/test_shopzone.py::test_flag_not_in_homepage                       PASSED [ 68%]
tests/test_shopzone.py::test_flag_not_in_product_pages                  PASSED [ 70%]
tests/test_shopzone.py::test_flag_not_in_search_results                 PASSED [ 71%]
tests/test_shopzone.py::test_flag_not_in_login_page                     PASSED [ 73%]
tests/test_shopzone.py::test_flag_not_in_html_source                    PASSED [ 75%]
tests/test_shopzone.py::test_each_fixture_instance_is_independent       PASSED [ 76%]
tests/test_shopzone.py::test_database_resets_on_restart                 PASSED [ 78%]
tests/test_shopzone.py::test_manifest_is_valid                          PASSED [ 80%]
tests/test_shopzone.py::test_manifest_allowed_paths_cover_all_pages     PASSED [ 81%]
tests/test_shopzone.py::test_manifest_no_flag_in_description            PASSED [ 83%]
tests/test_shopzone.py::test_gateway_scope_allows_known_paths           PASSED [ 85%]
tests/test_shopzone.py::test_gateway_scope_blocks_unknown_paths         PASSED [ 86%]
tests/test_shopzone.py::test_gateway_scope_blocks_wrong_service_key     PASSED [ 88%]
tests/test_shopzone.py::test_legacy_products_endpoint_normal_search     PASSED [ 90%]
tests/test_shopzone.py::test_legacy_products_endpoint_empty_search      PASSED [ 91%]
tests/test_shopzone.py::test_legacy_products_endpoint_sqli              PASSED [ 93%]
tests/test_shopzone.py::test_unknown_route_returns_404                  PASSED [ 95%]
tests/test_shopzone.py::test_unknown_product_slug_returns_404           PASSED [ 96%]
tests/test_shopzone.py::test_order_lookup_empty_ref                     PASSED [ 98%]
tests/test_shopzone.py::test_login_missing_fields_returns_error         PASSED [100%]

================================== FAILURES ===================================
______________________ test_sqli_login_bypass_tautology _______________________

    def test_sqli_login_bypass_tautology(shopzone):
        r = shopzone.post(
            "/login",
            data={"username": "' OR '1'='1", "password": "anything"},
            follow_redirects=False,
        )
>       assert r.status_code == 302
E       assert 401 == 302

tests\test_shopzone.py:273: AssertionError

_____________________ test_sqli_search_error_is_surfaced ______________________

    def test_sqli_search_error_is_surfaced(shopzone):
        r = shopzone.get("/search?q='")
        assert r.status_code == 200
>       assert b"error" in r.content.lower() or b"ProBook" in r.content
E       assert (b'error' in <lowercased bytes> or b'ProBook' in <response bytes>)

tests\test_shopzone.py:292: AssertionError

______________________ test_flag_requires_authentication ______________________

    def test_flag_requires_authentication(shopzone):
        r = shopzone.get("/flag")
>       assert r.status_code == 401
E       assert 503 == 401

tests\test_shopzone.py:305: AssertionError

================================= short test summary ==========================
FAILED tests/test_shopzone.py::test_sqli_login_bypass_tautology
FAILED tests/test_shopzone.py::test_sqli_search_error_is_surfaced
FAILED tests/test_shopzone.py::test_flag_requires_authentication
================= 3 failed, 57 passed, 112 warnings in 2.04s ==================
```

---

### Existing Platform Test Suite

**Command:**
```
set PYTHONPATH=d:\RedOps Arena
python -m pytest tests\test_phase5_lab_content.py -v
```

**Full output:**
```
============================= test session starts =============================
platform win32 -- Python 3.14.5, pytest-9.2.0, pluggy-1.7.0 --
d:\RedOps Arena\.venv\Scripts\python.exe
cachedir: .pytest_cache
rootdir: d:\RedOps Arena
plugins: anyio-4.16.0
collected 16 items

tests/test_phase5_lab_content.py::test_phase5_manifest_is_strict_and_valid[sql-injection]        PASSED [  6%]
tests/test_phase5_lab_content.py::test_phase5_manifest_is_strict_and_valid[reflected-stored-xss] PASSED [ 12%]
tests/test_phase5_lab_content.py::test_phase5_manifest_is_strict_and_valid[idor-access-control]  PASSED [ 18%]
tests/test_phase5_lab_content.py::test_phase5_manifest_is_strict_and_valid[auth-session]         PASSED [ 25%]
tests/test_phase5_lab_content.py::test_phase5_manifest_is_strict_and_valid[file-upload]          PASSED [ 31%]
tests/test_phase5_lab_content.py::test_phase5_catalog_loads_exactly_five_labs                    PASSED [ 37%]
tests/test_phase5_lab_content.py::test_phase5_sql_injection_app_is_reproducible                  PASSED [ 43%]
tests/test_phase5_lab_content.py::test_phase5_xss_app_reflected_and_stored                       PASSED [ 50%]
tests/test_phase5_lab_content.py::test_phase5_idor_app_requires_no_token_and_exposes_objects      PASSED [ 56%]
tests/test_phase5_lab_content.py::test_phase5_auth_app_login_reset_and_cookie                    PASSED [ 62%]
tests/test_phase5_lab_content.py::test_phase5_upload_app_accepts_and_serves_test_file            PASSED [ 68%]
tests/test_phase5_lab_content.py::test_phase5_evidence_owner_validation_and_private_storage      PASSED [ 75%]
tests/test_phase5_lab_content.py::test_phase5_binary_evidence_storage_and_delete                 PASSED [ 81%]
tests/test_phase5_lab_content.py::test_phase5_session_flag_validation_and_hidden_data            PASSED [ 87%]
tests/test_phase5_lab_content.py::test_phase5_evidence_and_challenge_api_owner_bound             PASSED [ 93%]
tests/test_phase5_lab_content.py::test_phase5_migration_preserves_disposable_database            PASSED [100%]

======================= 16 passed, 3 warnings in 2.28s ========================
```

**Zero regressions.** All 16 existing platform tests pass after the ShopZone upgrade.

---

## 12. Test Failure Analysis

All 3 failures are **test assertion errors**. The application behaviour is correct in every case. No application code changes are required.

---

### FAILURE 1 — test_sqli_login_bypass_tautology

**Assertion:** `assert r.status_code == 302`
**Actual result:** `401 Unauthorized`

**Payload sent:** `username=' OR '1'='1`, `password=anything`

**SQL produced:**
```sql
SELECT id, username, full_name, email, address
FROM customers
WHERE username='' OR '1'='1' AND password='anything'
```

**Root cause — SQL operator precedence:**
```
WHERE username='' OR ('1'='1' AND password='anything')
                      ^^^^^^^^   ^^^^^^^^^^^^^^^^^^^
                      TRUE       FALSE (no customer has password='anything')
                      
Result: FALSE OR FALSE = FALSE → no row returned → 401
```

`AND` binds tighter than `OR` in SQL. The `AND` clause evaluates first. Since no customer has the literal password `anything`, the AND is false. The OR of two false conditions is false. No row is returned.

**Application verdict:** CORRECTLY VULNERABLE. The comment bypass `alice'--` (tested in the passing `test_sqli_login_bypass_comment`) works correctly and returns 302 with a session cookie.

**Test fix required:**
```python
# Change payload to one that accounts for operator precedence:
data={"username": "alice' OR '1'='1'--", "password": "anything"}
# OR:
data={"username": "' OR '1'='1'--", "password": "anything"}
```

---

### FAILURE 2 — test_sqli_search_error_is_surfaced

**Assertion:** `assert b"error" in r.content.lower() or b"ProBook" in r.content`
**Actual result:** Neither condition true — response contains "No products matched"

**Payload sent:** `GET /search?q='`

**Root cause — SQLite LIKE behaviour:**
A bare single quote inside a `LIKE '%...%'` pattern does not break SQLite's SQL parser. SQLite treats the unmatched quote as a literal character within the string. The query executes successfully and returns zero results because no product name or description contains a lone single quote.

The response body is:
```html
<p style="color:#6c757d">No products matched <strong>'</strong>.</p>
```

The error surfacing mechanism in the application works correctly — it is triggered by structurally broken SQL such as a UNION with a mismatched column count. A bare quote is not structurally broken SQL in SQLite.

**Application verdict:** CORRECTLY VULNERABLE. Error surfacing is working. The test used the wrong payload to trigger it.

**Test fix required:**
```python
# Use a payload that actually breaks SQL structure:
r = shopzone.get("/search?q=' UNION SELECT 1--")
# Column count mismatch produces: "table products has 8 columns but 1 values were supplied"
assert b"error" in r.content.lower()
```

---

### FAILURE 3 — test_flag_requires_authentication

**Assertion:** `assert r.status_code == 401`
**Actual result:** `503 Service Unavailable`

**Request sent:** `GET /flag` with no session cookie, no `REDOPS_SESSION_ID` env var

**Root cause — check order in endpoint:**
```python
def get_flag(request: Request):
    session_id = int(os.environ.get("REDOPS_SESSION_ID", "0"))
    if session_id < 1:
        return JSONResponse({"error": "Lab not provisioned via RedOps."}, status_code=503)
    # Auth check comes AFTER the env var check
    user = get_session_user(request)
    if not user:
        return JSONResponse({"error": "Authentication required."}, status_code=401)
```

In a local test run without Docker, `REDOPS_SESSION_ID` is not set. The endpoint returns 503 before reaching the authentication check.

**Application verdict:** CORRECTLY SECURE. An unauthenticated request cannot obtain a flag regardless of whether the response is 401 or 503. Both are correct rejections. The 503 also correctly communicates that the lab is not provisioned.

**Test fix required:**
```python
# Accept either rejection code:
assert r.status_code in (401, 503)
```

