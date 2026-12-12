
from pathlib import Path
import time
from collections import defaultdict, deque
from threading import Lock

from fastapi import FastAPI, Request, Depends
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from sqlalchemy import text
from sqlalchemy.orm import Session

from backend.database import get_db, engine, Base
from backend.models.user import User  # noqa: F401
from backend.models.auth_session import AuthSession  # noqa: F401
from backend.models.lab import Lab, LabSession, LabSubmission  # noqa: F401
from backend.api.auth_routes import router as auth_router
from backend.api.lab_routes import router as lab_router
from backend.config import settings
from backend.lab_engine.runtime import DockerRuntimeProvider, FakeRuntimeProvider
from backend.lab_engine.gateway import router as gateway_router


# ==========================================
# PROJECT DIRECTORIES
# ==========================================

BASE_DIR = Path(__file__).resolve().parent.parent

TEMPLATES_DIR = BASE_DIR / "frontend" / "templates"
STATIC_DIR = BASE_DIR / "frontend" / "statics"


# ==========================================
# FASTAPI APPLICATION
# ==========================================

APP_VERSION = "1.0.0"

app = FastAPI(
    title="RedOps Arena",
    description="Web VAPT Practice and Bug Bounty Simulation Platform",
    version=APP_VERSION
)

Base.metadata.create_all(bind=engine)


_rate_lock = Lock()
_rate_windows: dict[tuple[str, str], deque[float]] = defaultdict(deque)


@app.middleware("http")
async def security_middleware(request: Request, call_next):
    now = time.monotonic()
    path = request.url.path
    if path in {
        "/api/auth/login",
        "/api/auth/register",
        "/api/auth/logout",
    }:
        client = request.client.host if request.client else "unknown"
        key = (client, path)
        with _rate_lock:
            window = _rate_windows[key]
            while window and now - window[0] > 60:
                window.popleft()
            if len(window) >= 100:
                return JSONResponse(
                    status_code=429,
                    content={"detail": "Too many authentication requests. Try again later."},
                )
            window.append(now)

    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    response.headers["Cross-Origin-Opener-Policy"] = "same-origin"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; "
        "script-src 'self'; "
        "style-src 'self'; "
        "img-src 'self' data:; "
        "connect-src 'self'; "
        "frame-ancestors 'none'; "
        "base-uri 'self'; "
        "form-action 'self'"
    )
    if settings.environment == "production":
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    return response

app.include_router(auth_router)
app.include_router(lab_router)
app.include_router(gateway_router)
if settings.runtime_provider == "docker":
    app.state.runtime_provider = DockerRuntimeProvider(
        base_url=settings.docker_base_url,
        max_concurrent_envs=settings.docker_max_concurrent_envs,
        max_user_envs=settings.docker_max_user_envs,
        read_only_rootfs=settings.docker_read_only_rootfs,
        default_user=settings.docker_default_user,
    )
else:
    app.state.runtime_provider = FakeRuntimeProvider()

# ==========================================
# STATIC FILE CONFIGURATION
# ==========================================

app.mount(
    "/static",
    StaticFiles(directory=str(STATIC_DIR)),
    name="static"
)


# ==========================================
# TEMPLATE CONFIGURATION
# ==========================================

templates = Jinja2Templates(
    directory=str(TEMPLATES_DIR)
)


# ==========================================
# HOMEPAGE
# ==========================================

@app.get("/")
async def home(request: Request):

    return templates.TemplateResponse(
        request=request,
        name="index.html",
        context={}
    )


# ==========================================
# APPLICATION HEALTH CHECK
# ==========================================

@app.get("/health")
async def health():

    return {
        "status": "healthy",
        "application": "RedOps Arena",
        "version": APP_VERSION
    }


# ==========================================
# DATABASE HEALTH CHECK
# ==========================================

@app.get("/db-health")
def database_health(db: Session = Depends(get_db)):

    db.execute(text("SELECT 1"))

    return {
        "status": "connected",
        "database": "SQLite",
        "application": "RedOps Arena"
    }


@app.get("/ready")
def readiness(db: Session = Depends(get_db)):
    db.execute(text("SELECT 1"))
    return {
        "status": "ready",
        "database": "connected",
        "runtime_provider": settings.runtime_provider,
    }
