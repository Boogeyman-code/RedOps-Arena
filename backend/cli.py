from datetime import datetime, timezone
import os
import sys

from sqlalchemy import func, inspect, or_
from sqlalchemy.exc import IntegrityError

from backend.api.schemas import UserRegister
from backend.database import SessionLocal
from backend.models.auth_session import AuthSession
from backend.models.user import User
from backend.security import hash_password


def bootstrap_admin() -> None:
    if os.getenv("REDOPS_ALLOW_ADMIN_BOOTSTRAP", "").strip().lower() != "true":
        raise SystemExit("Set REDOPS_ALLOW_ADMIN_BOOTSTRAP=true for this one-time operation.")

    try:
        account = UserRegister(
            username=os.environ["REDOPS_BOOTSTRAP_ADMIN_USERNAME"],
            email=os.environ["REDOPS_BOOTSTRAP_ADMIN_EMAIL"],
            password=os.environ["REDOPS_BOOTSTRAP_ADMIN_PASSWORD"],
        )
    except KeyError as error:
        raise SystemExit(f"Missing required bootstrap setting: {error.args[0]}") from error

    with SessionLocal() as db:
        if db.query(User).filter(User.role == "admin").first() is not None:
            raise SystemExit("An administrator already exists; bootstrap refused.")

        existing_account = (
            db.query(User)
            .filter(
                or_(
                    func.lower(User.username) == account.username,
                    func.lower(User.email) == account.email,
                )
            )
            .first()
        )
        if existing_account is not None:
            raise SystemExit("The requested username or email is already in use.")

        db.add(
            User(
                username=account.username,
                email=account.email,
                password_hash=hash_password(account.password),
                role="admin",
            )
        )
        try:
            db.commit()
        except IntegrityError as error:
            db.rollback()
            raise SystemExit("Administrator bootstrap conflicted with an existing account.") from error

    print("Administrator account created. Clear the bootstrap environment variables now.")


def reset_user_password() -> None:
    if os.getenv("REDOPS_ALLOW_PASSWORD_RESET", "").strip().lower() != "true":
        raise SystemExit("Set REDOPS_ALLOW_PASSWORD_RESET=true for this one-time operation.")

    username = os.getenv("REDOPS_PASSWORD_RESET_USERNAME", "").strip().lower()
    password = os.getenv("REDOPS_PASSWORD_RESET_PASSWORD", "")
    if not username:
        raise SystemExit("Set REDOPS_PASSWORD_RESET_USERNAME to the existing account.")
    if not 12 <= len(password) <= 128:
        raise SystemExit("The replacement password must contain 12-128 characters.")

    with SessionLocal() as db:
        if not inspect(db.get_bind()).has_table("auth_sessions"):
            raise SystemExit("Apply the authentication migration before resetting an account password.")

        user = db.query(User).filter(func.lower(User.username) == username).first()
        if user is None:
            raise SystemExit("The requested account was not found.")

        user.password_hash = hash_password(password)
        db.query(AuthSession).filter(
            AuthSession.user_id == user.id,
            AuthSession.revoked_at.is_(None),
        ).update(
            {AuthSession.revoked_at: datetime.now(timezone.utc)},
            synchronize_session=False,
        )
        db.commit()

    print("Account password reset; active sessions revoked. Clear the reset environment variables now.")


def cleanup_auth_sessions() -> None:
    with SessionLocal() as db:
        if not inspect(db.get_bind()).has_table("auth_sessions"):
            raise SystemExit("Apply the authentication migration before cleaning up sessions.")

        now = datetime.now(timezone.utc)
        deleted_count = (
            db.query(AuthSession)
            .filter(
                (AuthSession.expires_at <= now)
                | AuthSession.revoked_at.is_not(None)
            )
            .delete(synchronize_session=False)
        )
        db.commit()

    print(f"Removed {deleted_count} expired or revoked authentication sessions.")


def main() -> None:
    commands = {
        "bootstrap-admin": bootstrap_admin,
        "reset-user-password": reset_user_password,
        "cleanup-auth-sessions": cleanup_auth_sessions,
    }
    if len(sys.argv) != 2 or sys.argv[1] not in commands:
        available_commands = ", ".join(commands)
        raise SystemExit(f"Usage: python -m backend.cli <{available_commands}>")
    commands[sys.argv[1]]()


if __name__ == "__main__":
    main()
