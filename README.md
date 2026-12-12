# RedOps Arena

### Learn. Practise. Investigate. Report. Become Confident.

RedOps Arena is a hands-on offensive security training platform designed to help cybersecurity learners develop practical penetration testing and vulnerability assessment skills.

## Project Focus

- Practical Web Vulnerability Assessment and Penetration Testing (Web VAPT).
- Realistic vulnerable application environments.
- Hands-on security challenges.
- Bug bounty simulation.
- Professional security assessment and reporting.
- Vulnerability validation and remediation practice.

## Development Roadmap

- [x] Initial FastAPI backend foundation
- [x] SQLAlchemy database integration
- [x] Lab database models
- [x] Lab Management Service foundation
- [ ] Web VAPT practical lab environments
- [ ] Bug bounty simulation
- [ ] API VAPT training
- [ ] AI VAPT training

## Current implementation status

- Authentication, CSRF protection, Argon2 passwords and server-side sessions.
- Manifest validation and lab release import/publish/archive APIs.
- FakeRuntimeProvider and DockerRuntimeProvider implementations.
- Learner lifecycle, findings, text evidence, challenge progress and assessment summaries.
- Admin user, role, session-revocation, metrics and runtime-session APIs.
- Security headers, authentication throttling and `/health`, `/db-health`, `/ready` endpoints.

Live Docker isolation and gateway access require a controlled Docker/WSL2 environment and are not claimed as verified by source tests alone.

## Local development

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python -m uvicorn backend.app:app --reload --host 127.0.0.1 --port 8000
```

Apply migrations before production use:

```powershell
alembic upgrade head
```

Import the catalogue from an approved environment:

```powershell
python -m backend.cli import-lab-catalogue
```

Docker deployment:

```powershell
docker compose up --build -d
```

Set `REDOPS_ENVIRONMENT=production`, `REDOPS_SECRET_KEY`, secure cookies, database backup settings and HTTPS reverse-proxy configuration outside source control.

## Technology Stack

- Python
- FastAPI
- SQLAlchemy
- SQLite
- HTML, CSS and JavaScript
- Docker (planned for isolated lab environments)

## Project Status

Currently under active development.

## Disclaimer

RedOps Arena is intended for authorized cybersecurity education and security testing in controlled environments only.

---

**RedOps Arena – Learn offensive security through hands-on practice.**
