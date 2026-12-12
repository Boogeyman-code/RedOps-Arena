import logging
import os
import re
import secrets
from pathlib import Path

from dotenv import load_dotenv


logger = logging.getLogger(__name__)

PROJECT_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(PROJECT_ROOT / ".env")


class Settings:
    def __init__(self) -> None:
        self.environment = os.getenv("REDOPS_ENVIRONMENT", "development").strip().lower()
        database_path = PROJECT_ROOT / "database" / "redops.db"
        self.database_url = os.getenv(
            "REDOPS_DATABASE_URL",
            f"sqlite:///{database_path.as_posix()}",
        )

        secret_key = os.getenv("REDOPS_SECRET_KEY")
        if not secret_key:
            if self.environment == "production":
                raise RuntimeError("REDOPS_SECRET_KEY must be configured in production.")
            secret_key = secrets.token_urlsafe(48)
            logger.warning("REDOPS_SECRET_KEY is unset; using an ephemeral development key.")
        if len(secret_key.encode("utf-8")) < 32:
            raise RuntimeError("REDOPS_SECRET_KEY must contain at least 32 bytes.")
        self.secret_key = secret_key

        self.session_ttl_seconds = int(os.getenv("REDOPS_SESSION_TTL_SECONDS", "28800"))
        if self.session_ttl_seconds < 60:
            raise ValueError("REDOPS_SESSION_TTL_SECONDS must be at least 60.")

        self.secure_cookies = (
            self.environment == "production"
            or os.getenv("REDOPS_SECURE_COOKIES", "").strip().lower() == "true"
        )
        self.allow_admin_bootstrap = (
            os.getenv("REDOPS_ALLOW_ADMIN_BOOTSTRAP", "").strip().lower() == "true"
        )
        self.runtime_provider = os.getenv(
            "REDOPS_RUNTIME_PROVIDER",
            "fake",
        ).strip().lower()
        if self.runtime_provider not in {"fake", "docker"}:
            raise ValueError("REDOPS_RUNTIME_PROVIDER must be 'fake' or 'docker'.")
        self.docker_base_url = os.getenv("REDOPS_DOCKER_BASE_URL", "").strip() or None
        self.docker_max_concurrent_envs = int(
            os.getenv("REDOPS_DOCKER_MAX_CONCURRENT_ENVS", "1")
        )
        self.docker_max_user_envs = int(
            os.getenv("REDOPS_DOCKER_MAX_USER_ENVS", "1")
        )
        if self.docker_max_concurrent_envs < 1 or self.docker_max_user_envs < 1:
            raise ValueError("Docker concurrency and per-user quotas must be at least 1.")
        self.docker_read_only_rootfs = (
            os.getenv("REDOPS_DOCKER_READ_ONLY_ROOTFS", "true").strip().lower()
            == "true"
        )
        self.docker_default_user = os.getenv(
            "REDOPS_DOCKER_DEFAULT_USER",
            "65532:65532",
        ).strip()
        if not re.fullmatch(r"[0-9]+:[0-9]+", self.docker_default_user):
            raise ValueError("REDOPS_DOCKER_DEFAULT_USER must be a numeric uid:gid.")
        evidence_dir = os.getenv(
            "REDOPS_EVIDENCE_DIR",
            str(PROJECT_ROOT / "private" / "evidence"),
        ).strip()
        self.evidence_dir = Path(evidence_dir)


settings = Settings()
