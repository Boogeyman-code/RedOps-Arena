
from pathlib import Path

from fastapi import FastAPI, Request, Depends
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

app = FastAPI(
    title="RedOps Arena",
    description="Web VAPT Practice and Bug Bounty Simulation Platform",
    version="0.1.0"
)

Base.metadata.create_all(bind=engine)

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
        "version": "1.0.0"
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
