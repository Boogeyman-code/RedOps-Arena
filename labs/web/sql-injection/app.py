import hashlib
import hmac
import os
import sqlite3

from fastapi import FastAPI, Form, Query, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse

app = FastAPI(title="ShopZone")

SECRET_KEY = os.environ.get("REDOPS_SECRET_KEY", "dev-only-insecure-key")

SCHEMA = """
CREATE TABLE IF NOT EXISTS categories (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    slug TEXT NOT NULL UNIQUE
);
CREATE TABLE IF NOT EXISTS products (
    id INTEGER PRIMARY KEY,
    category_id INTEGER REFERENCES categories(id),
    name TEXT NOT NULL,
    slug TEXT NOT NULL UNIQUE,
    price REAL NOT NULL,
    description TEXT NOT NULL,
    image_emoji TEXT NOT NULL DEFAULT '📦',
    stock INTEGER NOT NULL DEFAULT 10
);
CREATE TABLE IF NOT EXISTS customers (
    id INTEGER PRIMARY KEY,
    username TEXT NOT NULL UNIQUE,
    email TEXT NOT NULL UNIQUE,
    password TEXT NOT NULL,
    full_name TEXT NOT NULL,
    address TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS orders (
    id INTEGER PRIMARY KEY,
    customer_id INTEGER REFERENCES customers(id),
    reference TEXT NOT NULL UNIQUE,
    status TEXT NOT NULL DEFAULT 'processing',
    total REAL NOT NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS order_items (
    id INTEGER PRIMARY KEY,
    order_id INTEGER REFERENCES orders(id),
    product_id INTEGER REFERENCES products(id),
    quantity INTEGER NOT NULL,
    unit_price REAL NOT NULL
);
"""

SEED = """
INSERT OR IGNORE INTO categories VALUES
    (1,'Electronics','electronics'),
    (2,'Clothing','clothing'),
    (3,'Home & Garden','home-garden'),
    (4,'Sports','sports');

INSERT OR IGNORE INTO products VALUES
    (1,1,'ProBook Laptop 15','probook-laptop-15',899.99,'14-core processor, 16 GB RAM, 512 GB SSD. Ideal for professionals.','💻',8),
    (2,1,'MechType Keyboard','mechtype-keyboard',79.99,'Tactile mechanical switches, RGB backlight, USB-C.','⌨️',24),
    (3,1,'ClearView Monitor 27','clearview-monitor-27',349.99,'4K IPS panel, 144 Hz, HDR400, USB-C hub.','🖥️',5),
    (4,1,'SwiftCharge Hub','swiftcharge-hub',39.99,'65 W GaN charger with 4 USB ports.','🔌',50),
    (5,2,'Urban Fleece Hoodie','urban-fleece-hoodie',54.99,'Heavyweight 380 gsm fleece, kangaroo pocket, unisex fit.','👕',30),
    (6,2,'Trail Runner Shoes','trail-runner-shoes',119.99,'Waterproof membrane, Vibram outsole, sizes 6–13.','👟',18),
    (7,3,'Bamboo Desk Organiser','bamboo-desk-organiser',29.99,'Sustainable bamboo, 6 compartments, pen holder.','🗂️',40),
    (8,3,'Smart LED Bulb 4-Pack','smart-led-bulb-4pack',34.99,'RGBW, 800 lm, works with voice assistants.','💡',60),
    (9,4,'AeroGrip Water Bottle','aerogrip-water-bottle',24.99,'1 L insulated stainless steel, leak-proof lid.','🍶',45),
    (10,4,'TrailBlaze Backpack 30L','trailblaze-backpack-30l',89.99,'Hydration compatible, rain cover included, 30 L.','🎒',12);

INSERT OR IGNORE INTO customers VALUES
    (1,'alice','alice@shopzone.example','letmein','Alice Hartley','12 Maple Street, Bristol, BS1 4QR'),
    (2,'bob','bob@shopzone.example','password123','Bob Nguyen','7 Oak Avenue, Leeds, LS2 9JT'),
    (3,'carol','carol@shopzone.example','carol2024','Carol Osei','3 Pine Road, Manchester, M1 5FG');

INSERT OR IGNORE INTO orders VALUES
    (101,1,'SZ-2024-00101','delivered',929.98,'2024-11-03 09:14:22'),
    (102,2,'SZ-2024-00102','processing',119.99,'2024-12-01 14:30:00'),
    (103,1,'SZ-2024-00103','shipped',74.98,'2024-12-10 11:05:44'),
    (104,3,'SZ-2024-00104','delivered',34.99,'2024-12-12 16:20:10');

INSERT OR IGNORE INTO order_items VALUES
    (1,101,1,1,899.99),(2,101,2,1,79.99),
    (3,102,6,1,119.99),
    (4,103,5,1,54.99),(5,103,9,1,24.99),
    (6,104,8,1,34.99);
"""


def get_db() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:", check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    conn.executescript(SEED)
    return conn


@app.on_event("startup")
def startup() -> None:
    app.state.db = get_db()
    app.state.sessions = {}


NAV = """
<nav class="nav">
  <div class="nav-inner">
    <a class="brand" href="/">🛒 ShopZone</a>
    <ul class="nav-links">
      <li><a href="/products">Products</a></li>
      <li><a href="/categories">Categories</a></li>
      <li><a href="/search">Search</a></li>
      <li><a href="/orders">Orders</a></li>
      <li><a href="/about">About</a></li>
    </ul>
    <div class="nav-auth" id="nav-auth">
      <a href="/login" class="btn btn-outline">Sign in</a>
    </div>
  </div>
</nav>
"""

CSS = """
*{box-sizing:border-box;margin:0;padding:0}
body{font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif;background:#f8f9fa;color:#212529;min-height:100vh}
a{color:#0066cc;text-decoration:none}a:hover{text-decoration:underline}
.nav{background:#fff;border-bottom:1px solid #dee2e6;position:sticky;top:0;z-index:100}
.nav-inner{max-width:1200px;margin:0 auto;padding:0 1.5rem;display:flex;align-items:center;gap:2rem;height:60px}
.brand{font-size:1.25rem;font-weight:700;color:#212529;white-space:nowrap}
.nav-links{display:flex;gap:1.5rem;list-style:none}
.nav-links a{color:#495057;font-size:.95rem}
.nav-auth{margin-left:auto}
.btn{display:inline-block;padding:.45rem 1.1rem;border-radius:6px;font-size:.9rem;cursor:pointer;border:none;font-family:inherit}
.btn-primary{background:#0066cc;color:#fff}.btn-primary:hover{background:#0052a3;text-decoration:none}
.btn-outline{border:1px solid #0066cc;color:#0066cc;background:transparent}.btn-outline:hover{background:#e8f0fe;text-decoration:none}
.btn-sm{padding:.3rem .75rem;font-size:.85rem}
.container{max-width:1200px;margin:0 auto;padding:2rem 1.5rem}
.hero{background:linear-gradient(135deg,#0066cc 0%,#004499 100%);color:#fff;padding:4rem 1.5rem;text-align:center}
.hero h1{font-size:2.5rem;margin-bottom:.75rem}
.hero p{font-size:1.15rem;opacity:.9;margin-bottom:1.5rem}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(260px,1fr));gap:1.5rem}
.card{background:#fff;border:1px solid #dee2e6;border-radius:10px;overflow:hidden;transition:box-shadow .2s}
.card:hover{box-shadow:0 4px 16px rgba(0,0,0,.1)}
.card-img{font-size:4rem;text-align:center;padding:1.5rem;background:#f1f3f5}
.card-body{padding:1rem}
.card-title{font-size:1rem;font-weight:600;margin-bottom:.35rem}
.card-text{font-size:.875rem;color:#6c757d;margin-bottom:.75rem}
.price{font-size:1.1rem;font-weight:700;color:#0066cc}
.badge{display:inline-block;padding:.2rem .6rem;border-radius:20px;font-size:.75rem;font-weight:600}
.badge-success{background:#d1fae5;color:#065f46}
.badge-warning{background:#fef3c7;color:#92400e}
.badge-info{background:#dbeafe;color:#1e40af}
.form-group{margin-bottom:1rem}
.form-group label{display:block;font-size:.9rem;font-weight:500;margin-bottom:.35rem;color:#495057}
.form-control{width:100%;padding:.55rem .85rem;border:1px solid #ced4da;border-radius:6px;font-size:.95rem;font-family:inherit}
.form-control:focus{outline:none;border-color:#0066cc;box-shadow:0 0 0 3px rgba(0,102,204,.15)}
.alert{padding:.85rem 1rem;border-radius:6px;margin-bottom:1rem;font-size:.9rem}
.alert-danger{background:#fee2e2;color:#991b1b;border:1px solid #fca5a5}
.alert-success{background:#d1fae5;color:#065f46;border:1px solid #6ee7b7}
.alert-info{background:#dbeafe;color:#1e40af;border:1px solid #93c5fd}
.page-title{font-size:1.75rem;font-weight:700;margin-bottom:.5rem}
.page-sub{color:#6c757d;margin-bottom:2rem}
.table{width:100%;border-collapse:collapse;background:#fff;border-radius:8px;overflow:hidden;border:1px solid #dee2e6}
.table th{background:#f8f9fa;padding:.75rem 1rem;text-align:left;font-size:.85rem;color:#6c757d;text-transform:uppercase;letter-spacing:.05em}
.table td{padding:.85rem 1rem;border-top:1px solid #f1f3f5;font-size:.9rem}
.search-bar{display:flex;gap:.5rem;margin-bottom:2rem}
.search-bar .form-control{flex:1}
.product-detail{display:grid;grid-template-columns:1fr 1fr;gap:3rem;align-items:start}
.product-emoji{font-size:8rem;text-align:center;padding:2rem;background:#f1f3f5;border-radius:12px}
.product-price{font-size:2rem;font-weight:700;color:#0066cc;margin:1rem 0}
.breadcrumb{font-size:.875rem;color:#6c757d;margin-bottom:1.5rem}
.breadcrumb a{color:#6c757d}
.footer{background:#212529;color:#adb5bd;text-align:center;padding:2rem;margin-top:4rem;font-size:.875rem}
.login-wrap{max-width:420px;margin:3rem auto}
.login-card{background:#fff;border:1px solid #dee2e6;border-radius:12px;padding:2rem}
.login-card h2{margin-bottom:1.5rem;font-size:1.4rem}
.section-title{font-size:1.25rem;font-weight:600;margin-bottom:1rem}
@media(max-width:768px){.product-detail{grid-template-columns:1fr}.nav-links{display:none}}
"""


def page(title: str, body: str, user: dict | None = None) -> str:
    auth_html = (
        f'<span style="font-size:.9rem;color:#495057">Hi, {user["full_name"].split()[0]}</span>'
        f'&nbsp;<a href="/logout" class="btn btn-outline btn-sm">Sign out</a>'
        if user else '<a href="/login" class="btn btn-outline btn-sm">Sign in</a>'
    )
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{title} — ShopZone</title>
<style>{CSS}</style>
</head>
<body>
<nav class="nav">
  <div class="nav-inner">
    <a class="brand" href="/">🛒 ShopZone</a>
    <ul class="nav-links">
      <li><a href="/products">Products</a></li>
      <li><a href="/categories">Categories</a></li>
      <li><a href="/search">Search</a></li>
      <li><a href="/orders">Orders</a></li>
      <li><a href="/about">About</a></li>
    </ul>
    <div class="nav-auth">{auth_html}</div>
  </div>
</nav>
{body}
<footer class="footer">
  &copy; 2024 ShopZone Ltd &middot; Registered in England &middot; All prices include VAT
</footer>
</body>
</html>"""


def get_session_user(request: Request) -> dict | None:
    token = request.cookies.get("sz_session")
    if not token:
        return None
    return app.state.sessions.get(token)


# ── Health ────────────────────────────────────────────────────────────────────

@app.get("/health")
def health() -> dict:
    return {"status": "healthy"}


# ── Home ──────────────────────────────────────────────────────────────────────

@app.get("/", response_class=HTMLResponse)
def home(request: Request):
    user = get_session_user(request)
    db = app.state.db
    featured = db.execute(
        "SELECT id, name, slug, price, image_emoji, description FROM products ORDER BY id LIMIT 4"
    ).fetchall()
    cards = "".join(
        f'<a href="/products/{r["slug"]}" style="text-decoration:none;color:inherit">'
        f'<div class="card">'
        f'<div class="card-img">{r["image_emoji"]}</div>'
        f'<div class="card-body">'
        f'<div class="card-title">{r["name"]}</div>'
        f'<div class="card-text">{r["description"][:60]}…</div>'
        f'<div class="price">£{r["price"]:.2f}</div>'
        f'</div></div></a>'
        for r in featured
    )
    body = f"""
<div class="hero">
  <h1>Welcome to ShopZone</h1>
  <p>Quality products delivered to your door. Free shipping on orders over £50.</p>
  <a href="/products" class="btn btn-primary" style="font-size:1rem;padding:.65rem 1.75rem">Shop now</a>
</div>
<div class="container">
  <h2 class="section-title" style="margin-top:2rem">Featured products</h2>
  <div class="grid">{cards}</div>
  <div style="text-align:center;margin-top:2rem">
    <a href="/products" class="btn btn-outline">View all products</a>
  </div>
</div>"""
    return page("Home", body, user)


# ── Product catalogue ─────────────────────────────────────────────────────────

@app.get("/products", response_class=HTMLResponse)
def product_list(request: Request, category: str = Query(default="")):
    user = get_session_user(request)
    db = app.state.db
    cats = db.execute("SELECT id, name, slug FROM categories ORDER BY name").fetchall()
    if category:
        rows = db.execute(
            "SELECT p.id, p.name, p.slug, p.price, p.image_emoji, p.description, p.stock "
            "FROM products p JOIN categories c ON p.category_id=c.id WHERE c.slug=? ORDER BY p.name",
            (category,),
        ).fetchall()
        active_cat = next((c for c in cats if c["slug"] == category), None)
        heading = f"Products — {active_cat['name'] if active_cat else category}"
    else:
        rows = db.execute(
            "SELECT id, name, slug, price, image_emoji, description, stock FROM products ORDER BY name"
        ).fetchall()
        heading = "All Products"

    cat_links = '<a href="/products" class="btn btn-sm ' + (
        'btn-primary' if not category else 'btn-outline') + '" style="margin-right:.5rem">All</a>'
    for c in cats:
        active = "btn-primary" if c["slug"] == category else "btn-outline"
        cat_links += f'<a href="/products?category={c["slug"]}" class="btn btn-sm {active}" style="margin-right:.5rem">{c["name"]}</a>'

    cards = "".join(
        f'<a href="/products/{r["slug"]}" style="text-decoration:none;color:inherit">'
        f'<div class="card">'
        f'<div class="card-img">{r["image_emoji"]}</div>'
        f'<div class="card-body">'
        f'<div class="card-title">{r["name"]}</div>'
        f'<div class="card-text">{r["description"][:70]}…</div>'
        f'<div style="display:flex;justify-content:space-between;align-items:center;margin-top:.5rem">'
        f'<span class="price">£{r["price"]:.2f}</span>'
        f'<span class="badge {"badge-success" if r["stock"] > 5 else "badge-warning"}">'
        f'{"In stock" if r["stock"] > 0 else "Out of stock"}</span>'
        f'</div></div></div></a>'
        for r in rows
    ) or '<p style="color:#6c757d">No products found in this category.</p>'

    body = f"""
<div class="container">
  <h1 class="page-title">{heading}</h1>
  <p class="page-sub">{len(rows)} product{"s" if len(rows) != 1 else ""} available</p>
  <div style="margin-bottom:1.5rem">{cat_links}</div>
  <div class="grid">{cards}</div>
</div>"""
    return page(heading, body, user)


# ── Categories page ───────────────────────────────────────────────────────────

@app.get("/categories", response_class=HTMLResponse)
def categories(request: Request):
    user = get_session_user(request)
    db = app.state.db
    cats = db.execute(
        "SELECT c.id, c.name, c.slug, COUNT(p.id) as cnt "
        "FROM categories c LEFT JOIN products p ON p.category_id=c.id "
        "GROUP BY c.id ORDER BY c.name"
    ).fetchall()
    EMOJIS = {"electronics": "💻", "clothing": "👕", "home-garden": "🏡", "sports": "🏃"}
    cards = "".join(
        f'<a href="/products?category={c["slug"]}" style="text-decoration:none;color:inherit">'
        f'<div class="card" style="text-align:center">'
        f'<div class="card-img" style="font-size:3rem">{EMOJIS.get(c["slug"], "📦")}</div>'
        f'<div class="card-body">'
        f'<div class="card-title">{c["name"]}</div>'
        f'<div class="card-text">{c["cnt"]} product{"s" if c["cnt"] != 1 else ""}</div>'
        f'</div></div></a>'
        for c in cats
    )
    body = f"""
<div class="container">
  <h1 class="page-title">Categories</h1>
  <p class="page-sub">Browse our product range by category</p>
  <div class="grid">{cards}</div>
</div>"""
    return page("Categories", body, user)


# ── Product detail ────────────────────────────────────────────────────────────

@app.get("/products/{slug}", response_class=HTMLResponse)
def product_detail(slug: str, request: Request):
    user = get_session_user(request)
    db = app.state.db
    row = db.execute(
        "SELECT p.*, c.name as cat_name, c.slug as cat_slug "
        "FROM products p JOIN categories c ON p.category_id=c.id WHERE p.slug=?",
        (slug,),
    ).fetchone()
    if not row:
        return HTMLResponse(page("Not found", '<div class="container"><p>Product not found.</p></div>', user), status_code=404)
    stock_badge = (
        '<span class="badge badge-success">In stock</span>' if row["stock"] > 5
        else '<span class="badge badge-warning">Low stock</span>' if row["stock"] > 0
        else '<span class="badge" style="background:#fee2e2;color:#991b1b">Out of stock</span>'
    )
    body = f"""
<div class="container">
  <div class="breadcrumb">
    <a href="/">Home</a> &rsaquo; <a href="/products">Products</a> &rsaquo;
    <a href="/products?category={row['cat_slug']}">{row['cat_name']}</a> &rsaquo; {row['name']}
  </div>
  <div class="product-detail">
    <div class="product-emoji">{row['image_emoji']}</div>
    <div>
      <h1 style="font-size:1.75rem;margin-bottom:.5rem">{row['name']}</h1>
      <p style="color:#6c757d;margin-bottom:1rem">{row['cat_name']}</p>
      <div class="product-price">£{row['price']:.2f}</div>
      {stock_badge}
      <p style="margin:1.25rem 0;line-height:1.7">{row['description']}</p>
      <p style="font-size:.875rem;color:#6c757d">Stock: {row['stock']} units</p>
      <div style="margin-top:1.5rem">
        <a href="/products" class="btn btn-outline">← Back to products</a>
      </div>
    </div>
  </div>
</div>"""
    return page(row["name"], body, user)


# ── Search (INTENTIONALLY VULNERABLE to SQL injection) ────────────────────────

@app.get("/search", response_class=HTMLResponse)
def search(request: Request, q: str = Query(default="")):
    user = get_session_user(request)
    db = app.state.db
    results_html = ""
    error_html = ""
    if q:
        # INTENTIONAL: raw string interpolation — do not fix
        query = (
            "SELECT p.id, p.name, p.slug, p.price, p.image_emoji, p.description "
            "FROM products p "
            f"WHERE p.name LIKE '%{q}%' OR p.description LIKE '%{q}%'"
        )
        try:
            rows = db.execute(query).fetchall()
            if rows:
                results_html = "<div class='grid'>" + "".join(
                    f'<a href="/products/{r["slug"]}" style="text-decoration:none;color:inherit">'
                    f'<div class="card">'
                    f'<div class="card-img">{r["image_emoji"]}</div>'
                    f'<div class="card-body">'
                    f'<div class="card-title">{r["name"]}</div>'
                    f'<div class="card-text">{r["description"][:70]}…</div>'
                    f'<div class="price">£{r["price"]:.2f}</div>'
                    f'</div></div></a>'
                    for r in rows
                ) + "</div>"
            else:
                results_html = f'<p style="color:#6c757d">No products matched <strong>{q}</strong>.</p>'
        except Exception as exc:
            error_html = f'<div class="alert alert-danger">Search error: {exc}</div>'

    body = f"""
<div class="container">
  <h1 class="page-title">Search</h1>
  <p class="page-sub">Find products by name or description</p>
  <form method="get" action="/search" class="search-bar">
    <input class="form-control" name="q" value="{q}" placeholder="Search products…" autocomplete="off">
    <button type="submit" class="btn btn-primary">Search</button>
  </form>
  {error_html}
  {results_html}
</div>"""
    return page("Search", body, user)


# ── Login (INTENTIONALLY VULNERABLE to SQL injection) ─────────────────────────

@app.get("/login", response_class=HTMLResponse)
def login_page(request: Request, next: str = "/account"):
    user = get_session_user(request)
    if user:
        return RedirectResponse("/account", status_code=302)
    body = f"""
<div class="login-wrap">
  <div class="login-card">
    <h2>Sign in to ShopZone</h2>
    <form method="post" action="/login">
      <input type="hidden" name="next" value="{next}">
      <div class="form-group">
        <label for="username">Username</label>
        <input class="form-control" id="username" name="username" type="text" required autocomplete="username">
      </div>
      <div class="form-group">
        <label for="password">Password</label>
        <input class="form-control" id="password" name="password" type="password" required autocomplete="current-password">
      </div>
      <button type="submit" class="btn btn-primary" style="width:100%">Sign in</button>
    </form>
    <p style="margin-top:1rem;font-size:.875rem;color:#6c757d;text-align:center">
      New customer? <a href="/about">Learn more about ShopZone</a>
    </p>
  </div>
</div>"""
    return page("Sign in", body)


@app.post("/login", response_class=HTMLResponse)
def login_submit(
    request: Request,
    username: str = Form(...),
    password: str = Form(...),
    next: str = Form(default="/account"),
):
    db = app.state.db
    # INTENTIONAL: raw string interpolation — do not fix
    query = (
        f"SELECT id, username, full_name, email, address FROM customers "
        f"WHERE username='{username}' AND password='{password}'"
    )
    try:
        row = db.execute(query).fetchone()
    except Exception as exc:
        body = f"""
<div class="login-wrap">
  <div class="login-card">
    <h2>Sign in to ShopZone</h2>
    <div class="alert alert-danger">Database error: {exc}</div>
    <a href="/login" class="btn btn-outline">Try again</a>
  </div>
</div>"""
        return HTMLResponse(page("Sign in", body), status_code=400)

    if not row:
        body = f"""
<div class="login-wrap">
  <div class="login-card">
    <h2>Sign in to ShopZone</h2>
    <div class="alert alert-danger">Invalid username or password.</div>
    <form method="post" action="/login">
      <input type="hidden" name="next" value="{next}">
      <div class="form-group">
        <label>Username</label>
        <input class="form-control" name="username" type="text" value="{username}" required>
      </div>
      <div class="form-group">
        <label>Password</label>
        <input class="form-control" name="password" type="password" required>
      </div>
      <button type="submit" class="btn btn-primary" style="width:100%">Sign in</button>
    </form>
  </div>
</div>"""
        return HTMLResponse(page("Sign in", body), status_code=401)

    token = hashlib.sha256(f"{row['id']}:{row['username']}:{os.urandom(16).hex()}".encode()).hexdigest()
    app.state.sessions[token] = dict(row)
    response = RedirectResponse(next if next.startswith("/") else "/account", status_code=302)
    response.set_cookie("sz_session", token, httponly=True, samesite="lax", max_age=3600)
    return response


@app.get("/logout")
def logout(request: Request):
    token = request.cookies.get("sz_session")
    if token:
        app.state.sessions.pop(token, None)
    response = RedirectResponse("/", status_code=302)
    response.delete_cookie("sz_session")
    return response


# ── Account ───────────────────────────────────────────────────────────────────

@app.get("/account", response_class=HTMLResponse)
def account(request: Request):
    user = get_session_user(request)
    if not user:
        return RedirectResponse("/login?next=/account", status_code=302)
    db = app.state.db
    orders = db.execute(
        "SELECT id, reference, status, total, created_at FROM orders WHERE customer_id=? ORDER BY created_at DESC",
        (user["id"],),
    ).fetchall()
    STATUS_BADGE = {"delivered": "badge-success", "shipped": "badge-info", "processing": "badge-warning"}
    order_rows = "".join(
        f'<tr><td><a href="/orders/{o["reference"]}">{o["reference"]}</a></td>'
        f'<td><span class="badge {STATUS_BADGE.get(o["status"], "badge-info")}">{o["status"]}</span></td>'
        f'<td>£{o["total"]:.2f}</td><td>{o["created_at"][:10]}</td></tr>'
        for o in orders
    ) or '<tr><td colspan="4" style="color:#6c757d">No orders yet.</td></tr>'
    body = f"""
<div class="container">
  <h1 class="page-title">My Account</h1>
  <div style="display:grid;grid-template-columns:1fr 2fr;gap:2rem;align-items:start">
    <div class="card" style="padding:1.5rem">
      <h3 style="margin-bottom:1rem">Profile</h3>
      <p><strong>{user['full_name']}</strong></p>
      <p style="color:#6c757d;font-size:.9rem">{user['email']}</p>
      <p style="color:#6c757d;font-size:.9rem;margin-top:.5rem">{user['address']}</p>
    </div>
    <div>
      <h3 class="section-title">Order history</h3>
      <table class="table">
        <thead><tr><th>Reference</th><th>Status</th><th>Total</th><th>Date</th></tr></thead>
        <tbody>{order_rows}</tbody>
      </table>
    </div>
  </div>
</div>"""
    return page("My Account", body, user)


# ── Orders ────────────────────────────────────────────────────────────────────

@app.get("/orders", response_class=HTMLResponse)
def orders_page(request: Request):
    user = get_session_user(request)
    body = f"""
<div class="container">
  <h1 class="page-title">Order Lookup</h1>
  <p class="page-sub">Enter your order reference to check its status</p>
  <div style="max-width:480px">
    <form method="get" action="/orders/lookup" class="search-bar">
      <input class="form-control" name="ref" placeholder="e.g. SZ-2024-00101" autocomplete="off">
      <button type="submit" class="btn btn-primary">Look up</button>
    </form>
    <p style="font-size:.875rem;color:#6c757d">
      You can find your order reference in your confirmation email.
    </p>
  </div>
</div>"""
    return page("Order Lookup", body, user)


@app.get("/orders/lookup", response_class=HTMLResponse)
def order_lookup(request: Request, ref: str = Query(default="")):
    user = get_session_user(request)
    db = app.state.db
    result_html = ""
    if ref:
        row = db.execute(
            "SELECT o.*, c.full_name FROM orders o JOIN customers c ON o.customer_id=c.id WHERE o.reference=?",
            (ref.strip(),),
        ).fetchone()
        if row:
            items = db.execute(
                "SELECT oi.quantity, oi.unit_price, p.name FROM order_items oi "
                "JOIN products p ON oi.product_id=p.id WHERE oi.order_id=?",
                (row["id"],),
            ).fetchall()
            item_rows = "".join(
                f'<tr><td>{i["name"]}</td><td>{i["quantity"]}</td><td>£{i["unit_price"]:.2f}</td></tr>'
                for i in items
            )
            STATUS_BADGE = {"delivered": "badge-success", "shipped": "badge-info", "processing": "badge-warning"}
            result_html = f"""
<div class="card" style="padding:1.5rem;margin-top:1.5rem">
  <h3 style="margin-bottom:1rem">Order {row['reference']}</h3>
  <p><strong>Customer:</strong> {row['full_name']}</p>
  <p><strong>Status:</strong> <span class="badge {STATUS_BADGE.get(row['status'],'badge-info')}">{row['status']}</span></p>
  <p><strong>Date:</strong> {row['created_at'][:10]}</p>
  <p><strong>Total:</strong> £{row['total']:.2f}</p>
  <table class="table" style="margin-top:1rem">
    <thead><tr><th>Product</th><th>Qty</th><th>Price</th></tr></thead>
    <tbody>{item_rows}</tbody>
  </table>
</div>"""
        else:
            result_html = f'<div class="alert alert-danger" style="margin-top:1rem">No order found for reference <strong>{ref}</strong>.</div>'
    body = f"""
<div class="container">
  <h1 class="page-title">Order Lookup</h1>
  <p class="page-sub">Enter your order reference to check its status</p>
  <div style="max-width:480px">
    <form method="get" action="/orders/lookup" class="search-bar">
      <input class="form-control" name="ref" value="{ref}" placeholder="e.g. SZ-2024-00101" autocomplete="off">
      <button type="submit" class="btn btn-primary">Look up</button>
    </form>
  </div>
  {result_html}
</div>"""
    return page("Order Lookup", body, user)


@app.get("/orders/{reference}", response_class=HTMLResponse)
def order_detail(reference: str, request: Request):
    user = get_session_user(request)
    if not user:
        return RedirectResponse(f"/login?next=/orders/{reference}", status_code=302)
    db = app.state.db
    row = db.execute(
        "SELECT o.* FROM orders o WHERE o.reference=? AND o.customer_id=?",
        (reference, user["id"]),
    ).fetchone()
    if not row:
        return HTMLResponse(page("Not found", '<div class="container"><p>Order not found.</p></div>', user), status_code=404)
    items = db.execute(
        "SELECT oi.quantity, oi.unit_price, p.name FROM order_items oi "
        "JOIN products p ON oi.product_id=p.id WHERE oi.order_id=?",
        (row["id"],),
    ).fetchall()
    item_rows = "".join(
        f'<tr><td>{i["name"]}</td><td>{i["quantity"]}</td><td>£{i["unit_price"]:.2f}</td></tr>'
        for i in items
    )
    STATUS_BADGE = {"delivered": "badge-success", "shipped": "badge-info", "processing": "badge-warning"}
    body = f"""
<div class="container">
  <div class="breadcrumb"><a href="/account">My Account</a> &rsaquo; Order {row['reference']}</div>
  <h1 class="page-title">Order {row['reference']}</h1>
  <p><strong>Status:</strong> <span class="badge {STATUS_BADGE.get(row['status'],'badge-info')}">{row['status']}</span></p>
  <p style="margin-top:.5rem"><strong>Date:</strong> {row['created_at'][:10]}</p>
  <p style="margin-top:.5rem"><strong>Total:</strong> £{row['total']:.2f}</p>
  <table class="table" style="margin-top:1.5rem">
    <thead><tr><th>Product</th><th>Qty</th><th>Price</th></tr></thead>
    <tbody>{item_rows}</tbody>
  </table>
</div>"""
    return page(f"Order {row['reference']}", body, user)


# ── About ─────────────────────────────────────────────────────────────────────

@app.get("/about", response_class=HTMLResponse)
def about(request: Request):
    user = get_session_user(request)
    body = """
<div class="container" style="max-width:800px">
  <h1 class="page-title">About ShopZone</h1>
  <p class="page-sub">Delivering quality since 2018</p>
  <div class="card" style="padding:2rem;margin-bottom:1.5rem">
    <h3 style="margin-bottom:.75rem">Our story</h3>
    <p style="line-height:1.8">ShopZone was founded in Bristol in 2018 with a simple mission: make quality
    products accessible to everyone. We partner with trusted manufacturers across Europe to bring you
    electronics, clothing, home goods and sports equipment at fair prices.</p>
  </div>
  <div class="card" style="padding:2rem;margin-bottom:1.5rem">
    <h3 style="margin-bottom:.75rem">Contact us</h3>
    <p>Email: <a href="mailto:support@shopzone.example">support@shopzone.example</a></p>
    <p style="margin-top:.5rem">Phone: 0117 496 0000 (Mon–Fri 9am–5pm)</p>
    <p style="margin-top:.5rem">Address: ShopZone Ltd, 1 Commerce Way, Bristol, BS1 1AA</p>
  </div>
  <div class="card" style="padding:2rem">
    <h3 style="margin-bottom:.75rem">Delivery &amp; returns</h3>
    <p style="line-height:1.8">Free standard delivery on orders over £50. Next-day delivery available
    for orders placed before 2pm. 30-day hassle-free returns on all items.</p>
  </div>
</div>"""
    return page("About", body, user)


# ── Flag endpoint (server-side only, requires authenticated session) ───────────

@app.get("/flag")
def get_flag(request: Request):
    """
    Returns the session flag only to an authenticated session.
    The flag is derived server-side from the REDOPS session ID injected at
    container start. Learners must discover this endpoint via SQL injection.
    """
    session_id = int(os.environ.get("REDOPS_SESSION_ID", "0"))
    if session_id < 1:
        return JSONResponse({"error": "Lab not provisioned via RedOps."}, status_code=503)
    user = get_session_user(request)
    if not user:
        return JSONResponse({"error": "Authentication required."}, status_code=401)
    payload = f"redops:sqli:{session_id}".encode("utf-8")
    flag = "REDOPS-" + hmac.new(
        SECRET_KEY.encode("utf-8"),
        payload,
        hashlib.sha256,
    ).hexdigest()[:20].upper()
    return {"flag": flag}


# ── JSON API (used by existing tests) ─────────────────────────────────────────

@app.get("/products")
def products_api(search: str = Query(default=""), request: Request = None):
    """Preserved for backward-compatibility with existing test suite."""
    if request and request.headers.get("accept", "").startswith("text/html"):
        return product_list(request)
    db = app.state.db
    query = (
        "SELECT id, name, description FROM products "
        f"WHERE name LIKE '%{search}%' OR description LIKE '%{search}%'"
    )
    try:
        rows = db.execute(query).fetchall()
    except Exception as error:
        return HTMLResponse(
            f"<html><body><h1>Database error</h1><pre>{error}</pre></body></html>",
            status_code=500,
        )
    items = "".join(
        f"<li>{r['id']} - {r['name']}: {r['description']}</li>" for r in rows
    )
    return HTMLResponse(
        "<html><body><h1>Product Search</h1>"
        f"<form><input name='search' value='{search}'></form>"
        f"<ul>{items}</ul></body></html>"
    )
