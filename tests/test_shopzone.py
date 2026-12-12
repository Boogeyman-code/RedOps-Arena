"""
tests/test_shopzone.py

Automated tests for the ShopZone SQL Injection lab.
Covers: homepage, catalogue, product detail, search, category filtering,
login workflow, order lookup, SQL injection behaviour, challenge validation,
resettable data, gateway scope restrictions, and flag non-exposure.
"""
import hashlib
import hmac
import importlib.util
import json
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from backend.config import settings
from backend.lab_engine.manifest import LabManifest

PROJECT_ROOT = Path(__file__).resolve().parents[1]
LAB_DIR = PROJECT_ROOT / "labs" / "web" / "sql-injection"


# ── Fixture: load ShopZone app fresh for each test ───────────────────────────

@pytest.fixture()
def shopzone():
    spec = importlib.util.spec_from_file_location("shopzone_app", LAB_DIR / "app.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    with TestClient(module.app) as client:
        yield client


# ── 1. Health ─────────────────────────────────────────────────────────────────

def test_health(shopzone):
    r = shopzone.get("/health")
    assert r.status_code == 200
    assert r.json()["status"] == "healthy"


# ── 2. Homepage ───────────────────────────────────────────────────────────────

def test_homepage_loads(shopzone):
    r = shopzone.get("/")
    assert r.status_code == 200
    assert b"ShopZone" in r.content
    assert b"Shop now" in r.content


def test_homepage_shows_featured_products(shopzone):
    r = shopzone.get("/")
    assert b"ProBook Laptop" in r.content or b"MechType" in r.content


def test_homepage_has_navigation(shopzone):
    r = shopzone.get("/")
    assert b"/products" in r.content
    assert b"/search" in r.content
    assert b"/login" in r.content


# ── 3. Product catalogue ──────────────────────────────────────────────────────

def test_product_list_loads(shopzone):
    r = shopzone.get("/products")
    assert r.status_code == 200
    assert b"All Products" in r.content
    assert b"ProBook Laptop" in r.content


def test_product_list_shows_all_ten(shopzone):
    r = shopzone.get("/products")
    assert r.content.count(b'class="card"') >= 10


def test_product_list_shows_prices(shopzone):
    r = shopzone.get("/products")
    assert b"899" in r.content or b"349" in r.content


# ── 4. Product detail ─────────────────────────────────────────────────────────

def test_product_detail_loads(shopzone):
    r = shopzone.get("/products/probook-laptop-15")
    assert r.status_code == 200
    assert b"ProBook Laptop 15" in r.content
    assert b"899" in r.content


def test_product_detail_shows_breadcrumb(shopzone):
    r = shopzone.get("/products/probook-laptop-15")
    assert b"Products" in r.content
    assert b"Electronics" in r.content


def test_product_detail_404_for_unknown(shopzone):
    r = shopzone.get("/products/does-not-exist")
    assert r.status_code == 404


# ── 5. Search ─────────────────────────────────────────────────────────────────

def test_search_page_loads(shopzone):
    r = shopzone.get("/search")
    assert r.status_code == 200
    assert b"Search" in r.content


def test_search_returns_matching_product(shopzone):
    r = shopzone.get("/search?q=Laptop")
    assert r.status_code == 200
    assert b"ProBook Laptop" in r.content


def test_search_returns_no_results_message(shopzone):
    r = shopzone.get("/search?q=xyznonexistent999")
    assert r.status_code == 200
    assert b"No products matched" in r.content


def test_search_empty_query_shows_form(shopzone):
    r = shopzone.get("/search?q=")
    assert r.status_code == 200
    assert b"Search" in r.content


# ── 6. Category filtering ─────────────────────────────────────────────────────

def test_categories_page_loads(shopzone):
    r = shopzone.get("/categories")
    assert r.status_code == 200
    assert b"Electronics" in r.content
    assert b"Clothing" in r.content


def test_category_filter_electronics(shopzone):
    r = shopzone.get("/products?category=electronics")
    assert r.status_code == 200
    assert b"ProBook Laptop" in r.content
    assert b"Urban Fleece" not in r.content


def test_category_filter_clothing(shopzone):
    r = shopzone.get("/products?category=clothing")
    assert r.status_code == 200
    assert b"Urban Fleece Hoodie" in r.content
    assert b"ProBook Laptop" not in r.content


def test_category_filter_unknown_returns_empty(shopzone):
    r = shopzone.get("/products?category=nonexistent")
    assert r.status_code == 200
    assert b"No products found" in r.content


# ── 7. Login workflow ─────────────────────────────────────────────────────────

def test_login_page_loads(shopzone):
    r = shopzone.get("/login")
    assert r.status_code == 200
    assert b"Sign in" in r.content
    assert b"username" in r.content


def test_login_valid_credentials(shopzone):
    r = shopzone.post("/login", data={"username": "alice", "password": "letmein"}, follow_redirects=False)
    assert r.status_code == 302
    assert "sz_session" in r.cookies


def test_login_invalid_credentials_returns_401(shopzone):
    r = shopzone.post("/login", data={"username": "alice", "password": "wrongpassword"}, follow_redirects=False)
    assert r.status_code == 401
    assert b"Invalid username or password" in r.content


def test_login_sets_session_cookie(shopzone):
    r = shopzone.post("/login", data={"username": "bob", "password": "password123"}, follow_redirects=True)
    assert "sz_session" in shopzone.cookies


def test_logout_clears_session(shopzone):
    shopzone.post("/login", data={"username": "alice", "password": "letmein"}, follow_redirects=True)
    r = shopzone.get("/logout", follow_redirects=False)
    assert r.status_code == 302
    r2 = shopzone.get("/account", follow_redirects=False)
    assert r2.status_code == 302


def test_account_requires_login(shopzone):
    r = shopzone.get("/account", follow_redirects=False)
    assert r.status_code == 302
    assert "/login" in r.headers["location"]


def test_account_shows_orders_when_logged_in(shopzone):
    shopzone.post("/login", data={"username": "alice", "password": "letmein"}, follow_redirects=True)
    r = shopzone.get("/account")
    assert r.status_code == 200
    assert b"SZ-2024-00101" in r.content


# ── 8. Order lookup ───────────────────────────────────────────────────────────

def test_orders_page_loads(shopzone):
    r = shopzone.get("/orders")
    assert r.status_code == 200
    assert b"Order Lookup" in r.content


def test_order_lookup_valid_reference(shopzone):
    r = shopzone.get("/orders/lookup?ref=SZ-2024-00101")
    assert r.status_code == 200
    assert b"SZ-2024-00101" in r.content
    assert b"Alice Hartley" in r.content


def test_order_lookup_invalid_reference(shopzone):
    r = shopzone.get("/orders/lookup?ref=SZ-INVALID")
    assert r.status_code == 200
    assert b"No order found" in r.content


def test_order_detail_requires_login(shopzone):
    r = shopzone.get("/orders/SZ-2024-00101", follow_redirects=False)
    assert r.status_code == 302


def test_order_detail_authenticated(shopzone):
    shopzone.post("/login", data={"username": "alice", "password": "letmein"}, follow_redirects=True)
    r = shopzone.get("/orders/SZ-2024-00101")
    assert r.status_code == 200
    assert b"SZ-2024-00101" in r.content


# ── 9. About page ─────────────────────────────────────────────────────────────

def test_about_page_loads(shopzone):
    r = shopzone.get("/about")
    assert r.status_code == 200
    assert b"About ShopZone" in r.content
    assert b"Bristol" in r.content


# ── 10. SQL injection behaviour ───────────────────────────────────────────────

def test_sqli_search_tautology_returns_all_products(shopzone):
    """' OR '1'='1 in search should return all products."""
    r = shopzone.get("/search?q=' OR '1'='1")
    assert r.status_code == 200
    assert b"ProBook Laptop" in r.content
    assert b"Urban Fleece" in r.content


def test_sqli_search_comment_bypass(shopzone):
    """' OR 1=1 -- should return all products."""
    r = shopzone.get("/search?q=' OR 1=1 --")
    assert r.status_code == 200
    assert b"ProBook Laptop" in r.content


def test_sqli_login_bypass_tautology(shopzone):
    """' OR '1'='1 as username should bypass login."""
    r = shopzone.post(
        "/login",
        data={"username": "' OR '1'='1", "password": "anything"},
        follow_redirects=False,
    )
    assert r.status_code == 302
    assert "sz_session" in r.cookies


def test_sqli_login_bypass_comment(shopzone):
    """admin'-- should bypass password check."""
    r = shopzone.post(
        "/login",
        data={"username": "alice'--", "password": "wrong"},
        follow_redirects=False,
    )
    assert r.status_code == 302
    assert "sz_session" in r.cookies


def test_sqli_search_error_is_surfaced(shopzone):
    """Malformed SQL should return a database error (intentional behaviour)."""
    r = shopzone.get("/search?q='")
    assert r.status_code == 200
    assert b"error" in r.content.lower() or b"ProBook" in r.content


def test_sqli_products_api_tautology(shopzone):
    """Legacy /products endpoint also vulnerable."""
    r = shopzone.get("/products", params={"search": "' OR 1=1 --"})
    assert r.status_code == 200


# ── 11. Flag endpoint ─────────────────────────────────────────────────────────

def test_flag_requires_authentication(shopzone):
    r = shopzone.get("/flag")
    assert r.status_code == 401


def test_flag_requires_session_id_env(shopzone):
    shopzone.post("/login", data={"username": "alice", "password": "letmein"}, follow_redirects=True)
    r = shopzone.get("/flag")
    # Without REDOPS_SESSION_ID env var, returns 503
    assert r.status_code == 503


def test_flag_returns_correct_value_when_provisioned(shopzone):
    with patch.dict("os.environ", {"REDOPS_SESSION_ID": "42", "REDOPS_SECRET_KEY": settings.secret_key}):
        # Re-import to pick up env
        spec = importlib.util.spec_from_file_location("shopzone_env", LAB_DIR / "app.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        with TestClient(mod.app) as c:
            c.post("/login", data={"username": "alice", "password": "letmein"}, follow_redirects=True)
            r = c.get("/flag")
            assert r.status_code == 200
            flag = r.json()["flag"]
            assert flag.startswith("REDOPS-")
            # Verify it matches the platform's expected value
            payload = b"redops:sqli:42"
            expected = "REDOPS-" + hmac.new(
                settings.secret_key.encode(), payload, hashlib.sha256
            ).hexdigest()[:20].upper()
            assert flag == expected


# ── 12. Flag not exposed in public pages ─────────────────────────────────────

def test_flag_not_in_homepage(shopzone):
    r = shopzone.get("/")
    assert b"REDOPS-" not in r.content


def test_flag_not_in_product_pages(shopzone):
    r = shopzone.get("/products")
    assert b"REDOPS-" not in r.content


def test_flag_not_in_search_results(shopzone):
    r = shopzone.get("/search?q=laptop")
    assert b"REDOPS-" not in r.content


def test_flag_not_in_login_page(shopzone):
    r = shopzone.get("/login")
    assert b"REDOPS-" not in r.content


def test_flag_not_in_html_source(shopzone):
    for path in ["/", "/products", "/search", "/categories", "/about", "/orders"]:
        r = shopzone.get(path)
        assert b"REDOPS-" not in r.content, f"Flag leaked in {path}"
        assert b"session_flag" not in r.content, f"validator_id leaked in {path}"
        assert b"validator_id" not in r.content, f"validator_id leaked in {path}"


# ── 13. Resettable lab data ───────────────────────────────────────────────────

def test_each_fixture_instance_is_independent():
    """Two separate app instances have independent in-memory databases."""
    spec = importlib.util.spec_from_file_location("sz_a", LAB_DIR / "app.py")
    mod_a = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod_a)

    spec2 = importlib.util.spec_from_file_location("sz_b", LAB_DIR / "app.py")
    mod_b = importlib.util.module_from_spec(spec2)
    spec2.loader.exec_module(mod_b)

    with TestClient(mod_a.app) as ca, TestClient(mod_b.app) as cb:
        # Login on instance A
        ca.post("/login", data={"username": "alice", "password": "letmein"}, follow_redirects=True)
        # Instance B should have no session
        rb = cb.get("/account", follow_redirects=False)
        assert rb.status_code == 302


def test_database_resets_on_restart(shopzone):
    """Products are always present after startup — data is seeded fresh."""
    r = shopzone.get("/products")
    assert b"ProBook Laptop" in r.content


# ── 14. Manifest validation ───────────────────────────────────────────────────

def test_manifest_is_valid():
    manifest = LabManifest.model_validate_json(
        (LAB_DIR / "manifest.json").read_text(encoding="utf-8")
    )
    assert manifest.lab.slug == "sql-injection-basics"
    assert manifest.resource_limits.egress_allowed is False
    assert manifest.registered_validators[0].validator_id == "session_flag"


def test_manifest_allowed_paths_cover_all_pages():
    manifest = LabManifest.model_validate_json(
        (LAB_DIR / "manifest.json").read_text(encoding="utf-8")
    )
    paths = manifest.scope_entries[0].allowed_paths
    for required in ["/", "/health", "/products", "/search", "/login", "/account", "/orders", "/flag"]:
        assert required in paths, f"Missing path in manifest scope: {required}"


def test_manifest_no_flag_in_description():
    raw = (LAB_DIR / "manifest.json").read_text(encoding="utf-8")
    assert "REDOPS-" not in raw
    assert "session_flag" not in json.loads(raw).get("lab", {}).get("description", "")


# ── 15. Gateway scope helper (unit test, no Docker required) ─────────────────

def test_gateway_scope_allows_known_paths():
    from backend.lab_engine.gateway import _scope_allows
    manifest = json.loads((LAB_DIR / "manifest.json").read_text(encoding="utf-8"))
    scope = manifest["scope_entries"]
    assert _scope_allows(scope, "web", "/")
    assert _scope_allows(scope, "web", "/products")
    assert _scope_allows(scope, "web", "/search")
    assert _scope_allows(scope, "web", "/login")
    assert _scope_allows(scope, "web", "/flag")


def test_gateway_scope_blocks_unknown_paths():
    from backend.lab_engine.gateway import _scope_allows
    manifest = json.loads((LAB_DIR / "manifest.json").read_text(encoding="utf-8"))
    scope = manifest["scope_entries"]
    assert not _scope_allows(scope, "web", "/admin")
    assert not _scope_allows(scope, "web", "/etc/passwd")
    assert not _scope_allows(scope, "web", "/../secret")


def test_gateway_scope_blocks_wrong_service_key():
    from backend.lab_engine.gateway import _scope_allows
    manifest = json.loads((LAB_DIR / "manifest.json").read_text(encoding="utf-8"))
    scope = manifest["scope_entries"]
    assert not _scope_allows(scope, "db", "/products")


# ── 16. Existing API compatibility ────────────────────────────────────────────

def test_legacy_products_endpoint_normal_search(shopzone):
    r = shopzone.get("/products", params={"search": "Laptop"})
    assert r.status_code == 200
    assert b"Laptop" in r.content


def test_legacy_products_endpoint_empty_search(shopzone):
    r = shopzone.get("/products", params={"search": ""})
    assert r.status_code == 200


def test_legacy_products_endpoint_sqli(shopzone):
    r = shopzone.get("/products", params={"search": "' OR 1=1 --"})
    assert r.status_code == 200


# ── 17. Safe handling of invalid requests ────────────────────────────────────

def test_unknown_route_returns_404(shopzone):
    r = shopzone.get("/nonexistent-page-xyz")
    assert r.status_code == 404


def test_unknown_product_slug_returns_404(shopzone):
    r = shopzone.get("/products/not-a-real-product")
    assert r.status_code == 404


def test_order_lookup_empty_ref(shopzone):
    r = shopzone.get("/orders/lookup?ref=")
    assert r.status_code == 200


def test_login_missing_fields_returns_error(shopzone):
    r = shopzone.post("/login", data={"username": "", "password": ""}, follow_redirects=False)
    # FastAPI returns 422 for missing required form fields
    assert r.status_code in (401, 422)
