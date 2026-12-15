"""Login and current-user endpoints with lightweight brute-force protection."""

import ipaddress
import time
from collections import defaultdict
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings, strong_password
from app.core.db import get_db
from app.core.exceptions import AppError, UnauthorizedError
from app.core.security import create_access_token, hash_password, verify_password
from app.models import User
from app.routes.deps import get_current_user
from app.schemas.auth import ChangePasswordRequest, LoginData, LoginRequest, UserOut
from app.schemas.common import Data
from app.services import ticket_service

router = APIRouter(prefix="/api/auth", tags=["auth"])
LOGIN_WINDOW_SECONDS = 60.0
LOGIN_MAX_FAILURES = 10
USER_MAX_FAILURES = 20
_MAX_RATE_KEYS = 2048
_login_failures: dict[str, list[float]] = defaultdict(list)
_user_failures: dict[str, list[float]] = defaultdict(list)


def _is_trusted_proxy(host: str) -> bool:
    if host in ("testclient", "localhost", "127.0.0.1", "::1"):
        return True
    try:
        addr = ipaddress.ip_address(host)
        return addr.is_loopback or addr.is_private
    except ValueError:
        return False


def _client_ip(request: Request) -> str:
    peer = request.client.host if request.client else "unknown"
    if not _is_trusted_proxy(peer):
        return peer
    raw = request.headers.get("x-forwarded-for", "")
    hops = [item.strip() for item in raw.split(",") if item.strip()]
    for hop in reversed(hops):
        if not _is_trusted_proxy(hop):
            return hop
    return hops[0] if hops else peer


def _prune_bucket(store: dict[str, list[float]], key: str, now: float) -> list[float]:
    if len(store) > _MAX_RATE_KEYS:
        stale = [k for k, vals in store.items() if not vals or now - vals[-1] >= LOGIN_WINDOW_SECONDS]
        for k in stale:
            store.pop(k, None)
        while len(store) > _MAX_RATE_KEYS:
            store.pop(next(iter(store)), None)
    recent = [ts for ts in store.get(key, ()) if now - ts < LOGIN_WINDOW_SECONDS]
    if recent:
        store[key] = recent
    else:
        store.pop(key, None)
    return recent


def _check_login_rate(ip: str, username: str = "") -> None:
    now = time.monotonic()
    ip_recent = _prune_bucket(_login_failures, ip, now)
    user_key = username.strip().lower()
    user_recent = _prune_bucket(_user_failures, user_key, now) if user_key else []
    if len(ip_recent) >= LOGIN_MAX_FAILURES or len(user_recent) >= USER_MAX_FAILURES:
        raise HTTPException(status_code=429, detail="登录失败次数过多，请 1 分钟后再试")


@router.post("/login", response_model=Data[LoginData])
def login(payload: LoginRequest, request: Request, db: Session = Depends(get_db)) -> dict:
    """Verify credentials and issue a JWT access token."""
    ip = _client_ip(request)
    user_key = payload.username.strip().lower()
    _check_login_rate(ip, user_key)
    user = db.scalar(select(User).where(User.username == payload.username))
    if user is None or not verify_password(payload.password, user.password_hash):
        now = time.monotonic()
        _login_failures[ip].append(now)
        if user_key:
            _user_failures[user_key].append(now)
        raise UnauthorizedError("用户名或密码错误")
    _login_failures.pop(ip, None)
    if user_key:
        _user_failures.pop(user_key, None)
    token = create_access_token(str(user.id), user.role)
    request.state.audit_actor = f"user:{user.id}"
    data = LoginData(access_token=token, user=UserOut.model_validate(user))
    return {"data": data}


class TicketRequest(BaseModel):
    purpose: Literal["ws", "download"] = "ws"


@router.post("/ticket", response_model=Data[dict])
def create_ticket(payload: TicketRequest, current_user: User = Depends(get_current_user)) -> dict:
    """Issue a short-lived scoped ticket so URLs never carry long-lived admin JWTs."""
    ticket = ticket_service.issue_ticket(current_user.id, current_user.role, payload.purpose)
    return {"data": {"ticket": ticket, "purpose": payload.purpose, "expires_in_seconds": int(ticket_service.DEFAULT_TTL_SECONDS)}}


@router.get("/me", response_model=Data[UserOut])
def me(current_user: User = Depends(get_current_user)) -> dict:
    """Return the authenticated user's public profile."""
    return {"data": UserOut.model_validate(current_user)}


@router.post("/change-password", response_model=Data[dict])
def change_password(payload: ChangePasswordRequest, db: Session = Depends(get_db),
                    current_user: User = Depends(get_current_user)) -> dict:
    """Change the signed-in user's password after verifying the old one."""
    if not verify_password(payload.old_password, current_user.password_hash):
        raise AppError("旧密码不正确")
    if settings.environment.lower() == "production" and not strong_password(payload.new_password):
        raise AppError("新密码至少 12 个字符，不能过于简单或超过 72 字节")
    current_user.password_hash = hash_password(payload.new_password)
    db.commit()
    return {"data": {"changed": True}}
