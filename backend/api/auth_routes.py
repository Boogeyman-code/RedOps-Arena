from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import func, or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.api.schemas import (
    AuthResponse,
    UserLogin,
    UserRegister,
    UserResponse,
    UserRoleUpdate,
)
from backend.config import settings
from backend.database import get_db
from backend.models.auth_session import AuthSession
from backend.models.user import User
from backend.security import (
    CSRF_COOKIE_NAME,
    SESSION_COOKIE_NAME,
    create_auth_session,
    create_csrf_token,
    get_current_session,
    get_current_user,
    hash_password,
    is_valid_csrf_token,
    password_needs_rehash,
    require_csrf,
    require_admin,
    verify_password,
)


router = APIRouter(prefix="/api/auth", tags=["Authentication"])


def set_csrf_cookie(response: Response, csrf_token: str) -> None:
    response.set_cookie(
        key=CSRF_COOKIE_NAME,
        value=csrf_token,
        max_age=settings.session_ttl_seconds,
        httponly=False,
        secure=settings.secure_cookies,
        samesite="lax",
        path="/",
    )


def set_session_cookies(response: Response, session_token: str, csrf_token: str) -> None:
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=session_token,
        max_age=settings.session_ttl_seconds,
        httponly=True,
        secure=settings.secure_cookies,
        samesite="lax",
        path="/",
    )
    set_csrf_cookie(response, csrf_token)


@router.get("/csrf")
def get_csrf_token(request: Request, response: Response) -> dict[str, str]:
    csrf_token = request.cookies.get(CSRF_COOKIE_NAME, "")
    if not is_valid_csrf_token(csrf_token):
        csrf_token = create_csrf_token()
    set_csrf_cookie(response, csrf_token)
    return {"csrf_token": csrf_token}


@router.post(
    "/register",
    response_model=AuthResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_csrf)],
)
def register(
    user_data: UserRegister,
    response: Response,
    db: Session = Depends(get_db),
) -> AuthResponse:
    existing_user = (
        db.query(User)
        .filter(
            or_(
                func.lower(User.username) == user_data.username,
                func.lower(User.email) == user_data.email,
            )
        )
        .first()
    )
    if existing_user is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with that username or email already exists.",
        )

    user = User(
        username=user_data.username,
        email=user_data.email,
        password_hash=hash_password(user_data.password),
        role="student",
    )
    try:
        db.add(user)
        db.flush()
        auth_session, session_token, csrf_token = create_auth_session(user)
        db.add(auth_session)
        db.commit()
        db.refresh(user)
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with that username or email already exists.",
        )

    set_session_cookies(response, session_token, csrf_token)
    return AuthResponse(user=user, csrf_token=csrf_token)


@router.post(
    "/login",
    response_model=AuthResponse,
    dependencies=[Depends(require_csrf)],
)
def login(
    login_data: UserLogin,
    response: Response,
    db: Session = Depends(get_db),
) -> AuthResponse:
    identifier = login_data.identifier.strip().lower()
    user = (
        db.query(User)
        .filter(
            or_(
                func.lower(User.username) == identifier,
                func.lower(User.email) == identifier,
            )
        )
        .first()
    )
    if user is None or not verify_password(user.password_hash, login_data.password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username/email or password.",
        )

    if password_needs_rehash(user.password_hash):
        user.password_hash = hash_password(login_data.password)

    auth_session, session_token, csrf_token = create_auth_session(user)
    db.add(auth_session)
    db.commit()
    set_session_cookies(response, session_token, csrf_token)
    return AuthResponse(user=user, csrf_token=csrf_token)


@router.get("/me", response_model=UserResponse)
def read_current_user(
    current_user: User = Depends(get_current_user),
) -> User:
    return current_user


@router.get("/users", response_model=list[UserResponse])
def list_users(
    db: Session = Depends(get_db),
    _admin: User = Depends(require_admin),
):
    return db.query(User).order_by(User.id.asc()).all()


@router.patch("/users/{user_id}/role", response_model=UserResponse, dependencies=[Depends(require_csrf), Depends(require_admin)])
def update_user_role(
    user_id: int,
    role_data: UserRoleUpdate,
    db: Session = Depends(get_db),
    _admin: User = Depends(require_admin),
):
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="User not found.")
    user.role = role_data.role
    try:
        db.commit()
        db.refresh(user)
        return user
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Unable to update user role.")


@router.post(
    "/users/{user_id}/sessions/revoke",
    dependencies=[Depends(require_csrf), Depends(require_admin)],
)
def revoke_user_sessions(
    user_id: int,
    db: Session = Depends(get_db),
    _admin: User = Depends(require_admin),
):
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="User not found.")
    revoked_count = (
        db.query(AuthSession)
        .filter(
            AuthSession.user_id == user_id,
            AuthSession.revoked_at.is_(None),
        )
        .update(
            {AuthSession.revoked_at: datetime.now(timezone.utc)},
            synchronize_session=False,
        )
    )
    db.commit()
    return {"user_id": user_id, "revoked_sessions": revoked_count}


@router.post(
    "/logout",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(require_csrf)],
)
def logout(
    response: Response,
    auth_session: AuthSession = Depends(get_current_session),
    db: Session = Depends(get_db),
) -> Response:
    auth_session.revoked_at = datetime.now(timezone.utc)
    db.commit()
    response.status_code = status.HTTP_204_NO_CONTENT
    response.delete_cookie(
        key=SESSION_COOKIE_NAME,
        path="/",
        secure=settings.secure_cookies,
        httponly=True,
        samesite="lax",
    )
    response.delete_cookie(
        key=CSRF_COOKIE_NAME,
        path="/",
        secure=settings.secure_cookies,
        httponly=False,
        samesite="lax",
    )
    return response
