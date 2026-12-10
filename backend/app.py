
from pathlib import Path

from fastapi import FastAPI, Request, Depends
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from sqlalchemy import text
from sqlalchemy.orm import Session

from backend.database import get_db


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
