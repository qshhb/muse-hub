"""Admin notification settings and network connectivity self-check endpoints."""

import time

import httpx
from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.core.config import settings as app_settings
from app.core.db import get_db
from app.core.exceptions import AppError, ForbiddenError
from app.routes.deps import require_admin
from app.schemas.common import Data
from app.schemas.settings import NotificationSettingsUpdate
from app.services import muse_direct_client, notification_service
from app.services.error_text import _friendly_error

router = APIRouter(prefix="/api/settings", tags=["settings"], dependencies=[Depends(require_admin)])
PROBE_TARGETS = (("muse.ai", "https://muse.ai/"), ("auth.meta.com", "https://auth.meta.com/"))


class NetworkCheckIn(BaseModel):
    proxy_url: str | None = None


@router.get("", response_model=Data[dict])
def read_settings(db: Session = Depends(get_db)) -> dict:
    """Return a masked preview of the current notification settings."""
    return {"data": notification_service.public_settings(notification_service.get_settings(db))}


@router.put("", response_model=Data[dict])
def write_settings(payload: NotificationSettingsUpdate, db: Session = Depends(get_db)) -> dict:
    """Merge settings and evict old proxy connections when the proxy changes."""
    patch = payload.model_dump(exclude_unset=True, exclude_none=True)
    before = notification_service.get_settings(db).get("default_proxy", "")
    config = notification_service.update_settings(db, patch)
    if "default_proxy" in patch and config.get("default_proxy", "") != before:
        muse_direct_client.clear_gateway_pool()
    return {"data": notification_service.public_settings(config)}


@router.post("/rotate-api-key", response_model=Data[dict])
def rotate_api_key(db: Session = Depends(get_db)) -> dict:
    """Rotate the OpenAI-compatible API key; plaintext is shown exactly once."""
    token = notification_service.rotate_openai_api_key(db)
    return {"data": {"openai_api_key": token, "token_type": "bearer"}}


@router.post("/test-webhook", response_model=Data[dict])
async def test_webhook(db: Session = Depends(get_db)) -> dict:
    """Send a test webhook and report whether delivery succeeded."""
    if not app_settings.enable_webhook:
        raise ForbiddenError("服务器已关闭 Webhook 推送")
    config = notification_service.get_settings(db)
    if not config.get("webhook_url"):
        raise AppError("请先配置 Webhook URL")
    delivered = await notification_service.send_test_webhook(config)
    return {"data": {"delivered": delivered, "event_type": "test"}}


async def _probe_one(client: httpx.AsyncClient, name: str, url: str) -> dict:
    started = time.monotonic()
    try:
        resp = await client.get(url)
        ms = int((time.monotonic() - started) * 1000)
        return {"name": name, "ok": resp.status_code < 500, "status_code": resp.status_code, "latency_ms": ms, "error": ""}
    except Exception as exc:  # noqa: BLE001 - report clean network diagnosis
        ms = int((time.monotonic() - started) * 1000)
        return {"name": name, "ok": False, "status_code": None, "latency_ms": ms, "error": _friendly_error(exc)}


@router.post("/check-network", response_model=Data[dict])
async def check_network(payload: NetworkCheckIn = NetworkCheckIn(), db: Session = Depends(get_db)) -> dict:
    """Test reachability to Meta Muse endpoints using direct connection or an optional proxy."""
    fallback = notification_service.get_settings(db).get("default_proxy") or app_settings.muse_default_proxy or ""
    proxy = (payload.proxy_url if payload.proxy_url is not None else fallback).strip()
    if proxy and not proxy.startswith(("http://", "https://", "socks5://", "socks5h://")):
        raise AppError("代理地址需以 http://、https:// 或 socks5:// 开头")
    async with httpx.AsyncClient(proxy=proxy or None, timeout=8.0, follow_redirects=True) as client:
        results = [await _probe_one(client, name, url) for name, url in PROBE_TARGETS]
    return {"data": {"proxy_used": bool(proxy), "ok": all(item["ok"] for item in results), "targets": results}}
