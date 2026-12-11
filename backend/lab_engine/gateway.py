import ipaddress
import json
import posixpath
import re
import time
from collections import deque
from threading import Lock
from urllib.parse import unquote, urlsplit

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy.orm import Session

from backend.database import get_db
from backend.lab_engine.runtime.provider import EnvironmentRequest
from backend.lab_engine.services.exceptions import (
    LabSessionNotFoundError,
    LifecycleStateError,
    RuntimeProviderError,
)
from backend.lab_engine.services.lifecycle_service import normalize_aware, utcnow
from backend.models.lab import LabSession, LabSessionEvent
from backend.models.user import User
from backend.security import get_current_user


TARGET_KEY_RE = re.compile(r"^[a-z][a-z0-9_-]{1,63}$")
HOP_BY_HOP_HEADERS = {
    "connection",
    "keep-alive",
    "proxy-authenticate",
    "proxy-authorization",
    "te",
    "trailer",
    "transfer-encoding",
    "upgrade",
    "host",
    "cookie",
    "authorization",
}

MAX_GATEWAY_REQUEST_BYTES = 1024 * 1024
MAX_GATEWAY_RESPONSE_BYTES = 1024 * 1024


def canonicalize_gateway_path(target_path: str) -> str:
    if not isinstance(target_path, str) or "\x00" in target_path:
        raise HTTPException(status_code=404, detail="Lab target not found.")
    if "\\" in target_path:
        raise HTTPException(status_code=404, detail="Lab target not found.")

    decoded = target_path
    for _ in range(3):
        unquoted = unquote(decoded)
        if unquoted == decoded:
            break
        decoded = unquoted

    if "%" in decoded:
        raise HTTPException(status_code=404, detail="Lab target not found.")

    raw_path = "/" + decoded.lstrip("/")
    segments = raw_path.split("/")
    if any(segment in {".", ".."} for segment in segments):
        raise HTTPException(status_code=404, detail="Lab target not found.")

    canonical = posixpath.normpath(raw_path)
    if canonical == ".":
        canonical = "/"
    if not canonical.startswith("/") or "//" in canonical:
        raise HTTPException(status_code=404, detail="Lab target not found.")
    return canonical


class GatewayRateLimiter:
    def __init__(self, limit: int = 120, window_seconds: int = 60) -> None:
        if limit < 1 or window_seconds < 1:
            raise ValueError("Gateway rate limits must be positive.")
        self.limit = limit
        self.window_seconds = window_seconds
        self._events: dict[tuple[int, int], deque[float]] = {}
        self._lock = Lock()

    def check(self, user_id: int, session_id: int) -> None:
        key = (user_id, session_id)
        now = time.monotonic()
        with self._lock:
            events = self._events.setdefault(key, deque())
            cutoff = now - self.window_seconds
            while events and events[0] <= cutoff:
                events.popleft()
            if len(events) >= self.limit:
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail="Lab gateway rate limit exceeded.",
                )
            events.append(now)


gateway_rate_limiter = GatewayRateLimiter()
router = APIRouter(prefix="/api/labs/sessions", tags=["Lab Gateway"])


def _validate_endpoint(endpoint: str) -> tuple[str, str, int]:
    try:
        parsed = urlsplit(endpoint)
        host = parsed.hostname
        port = parsed.port
    except (ValueError, TypeError):
        raise HTTPException(status_code=502, detail="Lab target is unavailable.")
    if parsed.scheme != "http" or not host or port is None:
        raise HTTPException(status_code=502, detail="Lab target is unavailable.")
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        raise HTTPException(status_code=502, detail="Lab target is unavailable.")
    if (
        not address.is_private
        or address.is_loopback
        or address.is_link_local
        or address.is_multicast
        or address.is_reserved
    ):
        raise HTTPException(status_code=502, detail="Lab target is unavailable.")
    return host, parsed.path or "", port


def _scope_allows(scope_entries: list[dict], target_key: str, path: str) -> bool:
    for scope in scope_entries:
        if scope.get("service_key") != target_key:
            continue
        for allowed in scope.get("allowed_paths", []):
            if not isinstance(allowed, str):
                continue
            if allowed == "/":
                if path == "/":
                    return True
                continue
            if path == allowed or path.startswith(allowed.rstrip("/") + "/"):
                return True
    return False


def _audit(
    db: Session,
    session: LabSession,
    environment_id: int,
    target_key: str,
    status_code: int,
    error_code: str | None = None,
) -> None:
    db.add(
        LabSessionEvent(
            session_id=session.id,
            environment_id=environment_id,
            actor_type="learner",
            actor_id=str(session.user_id),
            event_type="gateway_request",
            correlation_id=None,
            event_payload={
                "target_key": target_key,
                "status_code": status_code,
                "safe_error_code": error_code,
            },
            created_at=utcnow(),
        )
    )


@router.api_route(
    "/{session_id}/gateway/{target_key}/{target_path:path}",
    methods=["GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"],
)
async def proxy_lab_gateway(
    session_id: int,
    target_key: str,
    target_path: str,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    if not TARGET_KEY_RE.fullmatch(target_key):
        raise HTTPException(status_code=404, detail="Lab target not found.")

    try:
        path = canonicalize_gateway_path(target_path)
    except HTTPException:
        raise

    gateway_rate_limiter.check(current_user.id, session_id)
    session = db.get(LabSession, session_id)
    if session is None:
        raise HTTPException(status_code=404, detail="Lab session not found.")
    if current_user.role != "admin" and session.user_id != current_user.id:
        raise HTTPException(status_code=404, detail="Lab session not found.")

    environment = session.environment
    if environment is None:
        raise HTTPException(status_code=409, detail="Lab environment is unavailable.")
    if environment.lifecycle_status != "running":
        raise HTTPException(status_code=409, detail="Lab environment is unavailable.")
    lease = normalize_aware(environment.lease_expires_at)
    if lease is None or lease <= utcnow():
        raise HTTPException(status_code=410, detail="Lab session lease has expired.")

    if session.release is None:
        raise HTTPException(status_code=409, detail="Lab environment is unavailable.")
    try:
        manifest = json.loads(session.release.manifest_snapshot)
    except (json.JSONDecodeError, TypeError):
        raise HTTPException(status_code=409, detail="Lab environment is unavailable.")
    scope_entries = manifest.get("scope_entries", [])
    if not _scope_allows(scope_entries, target_key, path):
        _audit(db, session, environment.id, target_key, 404, "TARGET_OUT_OF_SCOPE")
        db.commit()
        raise HTTPException(status_code=404, detail="Lab target not found.")

    if environment.provider_id is None:
        raise HTTPException(status_code=409, detail="Lab environment is unavailable.")

    provider = request.app.state.runtime_provider
    try:
        from backend.lab_engine.runtime.provider import TargetProvisionSpec

        target_specs = tuple(
            TargetProvisionSpec(
                service_key=target["service_key"],
                image_reference=target["image_reference"],
                image_digest=target["image_digest"],
                internal_ports=tuple(int(port) for port in target["internal_ports"]),
                health_check=dict(target["health_check"]),
            )
            for target in manifest["targets"]
        )
        provider_result = provider.inspect(
            EnvironmentRequest(
                environment.provider_id,
                session.id,
                target_specs=target_specs,
            )
        )
    except RuntimeProviderError:
        _audit(db, session, environment.id, target_key, 502, "PROVIDER_UNAVAILABLE")
        db.commit()
        raise HTTPException(status_code=502, detail="Lab target is unavailable.")

    endpoint = provider_result.internal_endpoints.get(target_key)
    if not endpoint:
        _audit(db, session, environment.id, target_key, 502, "TARGET_ENDPOINT_MISSING")
        db.commit()
        raise HTTPException(status_code=502, detail="Lab target is unavailable.")

    host, _, port = _validate_endpoint(endpoint)
    upstream_path = path
    if request.url.query:
        upstream_url = f"http://{host}:{port}{upstream_path}?{request.url.query}"
    else:
        upstream_url = f"http://{host}:{port}{upstream_path}"

    headers = {
        key: value
        for key, value in request.headers.items()
        if key.lower() not in HOP_BY_HOP_HEADERS
    }
    content_length = request.headers.get("content-length")
    if content_length:
        try:
            if int(content_length) > MAX_GATEWAY_REQUEST_BYTES:
                raise HTTPException(
                    status_code=413,
                    detail="Lab gateway request body is too large.",
                )
        except ValueError:
            raise HTTPException(
                status_code=400,
                detail="Invalid request content length.",
            )

    body = await request.body()
    if len(body) > MAX_GATEWAY_REQUEST_BYTES:
        raise HTTPException(
            status_code=413,
            detail="Lab gateway request body is too large.",
        )
    try:
        async with httpx.AsyncClient(
            trust_env=False,
            follow_redirects=False,
            timeout=httpx.Timeout(10.0),
        ) as client:
            upstream = await client.request(
                method=request.method,
                url=upstream_url,
                headers=headers,
                content=body,
            )
    except httpx.HTTPError:
        _audit(db, session, environment.id, target_key, 502, "UPSTREAM_REQUEST_FAILED")
        db.commit()
        raise HTTPException(status_code=502, detail="Lab target is unavailable.")

    response_length = upstream.headers.get("content-length")
    if response_length:
        try:
            if int(response_length) > MAX_GATEWAY_RESPONSE_BYTES:
                _audit(
                    db,
                    session,
                    environment.id,
                    target_key,
                    502,
                    "UPSTREAM_RESPONSE_TOO_LARGE",
                )
                db.commit()
                raise HTTPException(
                    status_code=502,
                    detail="Lab target response is too large.",
                )
        except ValueError:
            pass
    if len(upstream.content) > MAX_GATEWAY_RESPONSE_BYTES:
        _audit(
            db,
            session,
            environment.id,
            target_key,
            502,
            "UPSTREAM_RESPONSE_TOO_LARGE",
        )
        db.commit()
        raise HTTPException(
            status_code=502,
            detail="Lab target response is too large.",
        )

    response_headers = {
        key: value
        for key, value in upstream.headers.items()
        if key.lower() not in HOP_BY_HOP_HEADERS
        and key.lower() not in {"set-cookie", "location"}
    }
    _audit(db, session, environment.id, target_key, upstream.status_code)
    db.commit()
    return Response(
        content=upstream.content,
        status_code=upstream.status_code,
        headers=response_headers,
        media_type=upstream.headers.get("content-type"),
    )
