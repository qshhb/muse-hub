"""Notification settings and background webhook delivery."""

import asyncio
import copy
import json
import logging
import secrets
import threading
from urllib.parse import urlsplit

import httpx
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.db import SessionLocal
from app.core.exceptions import AppError, ForbiddenError
from app.core.security import decrypt_secret, encrypt_secret
from app.models.settings import AppSetting

logger = logging.getLogger("muse.notifications")
EVENT_TYPES = ("approval", "proactive_push", "auth_expired")
WEBHOOK_TYPES = ("auto", "feishu", "wecom", "bark", "generic")
DEFAULT_SETTINGS = {
    "webhook_url": "",
    "webhook_type": "auto",
    "webhook_events": list(EVENT_TYPES),
    "default_proxy": "",
    "openai_api_key": "",
    "quota_yield_threshold": 15,
}
WEBHOOK_TIMEOUT_SECONDS = 5.0


def _defaults() -> dict:
    return copy.deepcopy(DEFAULT_SETTINGS)


def _stored_payload(config: dict) -> dict:
    """Serialize secrets as encrypted fields; never persist plaintext."""
    payload = dict(config)
    for key, encrypted_key in (("webhook_url", "webhook_url_enc"),
                               ("openai_api_key", "openai_api_key_enc")):
        value = payload.pop(key, "")
        payload[encrypted_key] = encrypt_secret(value) if value else ""
    return payload


def _decrypt_field(stored: dict, data: dict, key: str, encrypted_key: str, label: str) -> None:
    """Restore one encrypted field, tolerating legacy plaintext rows."""
    encrypted = stored.get(encrypted_key)
    if isinstance(encrypted, str):
        if not encrypted:
            data[key] = ""
            return
        try:
            data[key] = decrypt_secret(encrypted)
        except ValueError:
            logger.warning("stored %s could not be decrypted", label)
        return
    if isinstance(stored.get(key), str):
        data[key] = stored[key]


def _load_stored(stored: dict, data: dict) -> None:
    """Restore encrypted settings and ignore invalid ciphertext."""
    _decrypt_field(stored, data, "webhook_url", "webhook_url_enc", "webhook URL")
    _decrypt_field(stored, data, "openai_api_key", "openai_api_key_enc", "API key")



def get_settings(db: Session) -> dict:
    """Load notification settings, falling back to safe defaults."""
    row = db.get(AppSetting, "notifications")
    data = _defaults()
    if row is not None:
        try:
            stored = json.loads(row.value_json)
        except (TypeError, ValueError):
            stored = {}
        if isinstance(stored, dict):
            data.update({key: stored[key] for key in data if key in stored})
            _load_stored(stored, data)
    if data.get("webhook_type") not in WEBHOOK_TYPES:
        data["webhook_type"] = "auto"
    events = data.get("webhook_events")
    data["webhook_events"] = [item for item in events if item in EVENT_TYPES] if isinstance(events, list) else list(EVENT_TYPES)
    threshold = data.get("quota_yield_threshold")
    if isinstance(threshold, bool) or not isinstance(threshold, int) or not 0 <= threshold <= 50:
        data["quota_yield_threshold"] = DEFAULT_SETTINGS["quota_yield_threshold"]
    return data


def _validate_webhook_url(url: str) -> None:
    """Reject non-HTTP schemes and private/loopback/metadata webhook targets (SSRF guard)."""
    import ipaddress

    if not url.startswith(("http://", "https://")):
        raise AppError("webhook_url 必须是 http/https 地址")
    host = (urlsplit(url).hostname or "").strip().lower()
    if not host or host in ("localhost", "0.0.0.0") or host.endswith((".local", ".internal")):
        raise AppError("webhook_url 不允许指向本机或内网地址")
    try:
        addr = ipaddress.ip_address(host)
    except ValueError:
        return
    if addr.is_private or addr.is_loopback or addr.is_link_local or addr.is_multicast or addr.is_reserved:
        raise AppError("webhook_url 不允许指向内网、回环或云元数据地址")


def _clean_patch(patch: dict) -> dict:
    """Validate and normalize the allowed settings patch keys."""
    if not settings.enable_webhook and any(key.startswith("webhook_") for key in patch):
        raise ForbiddenError("服务器已关闭 Webhook 推送")
    unknown = [key for key in patch if key not in DEFAULT_SETTINGS]
    if unknown:
        raise AppError(f"不支持的通知设置：{unknown[0]}")
    clean: dict = {}
    if "webhook_url" in patch:
        url = patch["webhook_url"] or ""
        if not isinstance(url, str) or len(url) > 2048:
            raise AppError("webhook_url 不合法")
        if url:
            _validate_webhook_url(url)
        clean["webhook_url"] = url
    if "webhook_type" in patch:
        if patch["webhook_type"] not in WEBHOOK_TYPES:
            raise AppError("webhook_type 不合法")
        clean["webhook_type"] = patch["webhook_type"]
    if "webhook_events" in patch:
        events = patch["webhook_events"]
        if not isinstance(events, list) or any(item not in EVENT_TYPES for item in events):
            raise AppError("webhook_events 不合法")
        clean["webhook_events"] = list(dict.fromkeys(events))
    if "default_proxy" in patch:
        proxy = patch["default_proxy"] or ""
        if not isinstance(proxy, str) or len(proxy) > 512:
            raise AppError("default_proxy 不合法")
        if proxy and not proxy.startswith(("http://", "https://", "socks5://", "socks5h://")):
            raise AppError("默认代理必须是 http(s):// 或 socks5(h):// 地址")
        if proxy and (urlsplit(proxy).hostname or "") == "169.254.169.254":
            raise AppError("默认代理不允许指向云元数据地址")
        clean["default_proxy"] = proxy
    if "quota_yield_threshold" in patch:
        threshold = patch["quota_yield_threshold"]
        if isinstance(threshold, bool) or not isinstance(threshold, int) or not 0 <= threshold <= 50:
            raise AppError("quota_yield_threshold 必须是 0~50 的整数")
        clean["quota_yield_threshold"] = threshold
    return clean


def update_settings(db: Session, patch: dict) -> dict:
    """Merge a validated patch into the persisted notification settings."""
    merged = get_settings(db)
    merged.update(_clean_patch(patch))
    row = db.get(AppSetting, "notifications")
    if row is None:
        row = AppSetting(key="notifications", value_json="{}")
        db.add(row)
    row.value_json = json.dumps(_stored_payload(merged), ensure_ascii=False)
    db.commit()
    return merged


def _mask_url(url: str) -> str:
    """Keep only scheme and host so webhook secrets never reach the client."""
    if not url:
        return ""
    parts = urlsplit(url)
    host = parts.hostname or ""
    if parts.port:
        host = f"{host}:{parts.port}"
    return f"{parts.scheme}://{host}/***"


def public_settings(config: dict) -> dict:
    """Return a masked preview suitable for the settings API."""
    api_key = config.get("openai_api_key", "")
    return {
        "webhook_url": _mask_url(config.get("webhook_url", "")),
        "webhook_type": config.get("webhook_type", "auto"),
        "webhook_events": list(config.get("webhook_events", [])),
        "default_proxy": config.get("default_proxy", ""),
        "openai_api_key": "sk-muse-***" if api_key else "",
        "quota_yield_threshold": int(config.get("quota_yield_threshold", 15)),
    }


def _resolve_type(config: dict) -> str:
    kind = config.get("webhook_type", "auto")
    if kind != "auto":
        return kind
    host = (urlsplit(config.get("webhook_url", "")).hostname or "").lower()
    if "feishu" in host or "larksuite" in host:
        return "feishu"
    if "qyapi.weixin" in host:
        return "wecom"
    if host == "api.day.app":
        return "bark"
    return "generic"


def _payload(config: dict, event_type: str, title: str, content: str) -> dict:
    """Build the provider-specific webhook payload."""
    text = f"[Muse Hub] {title}\n{content}"
    kind = _resolve_type(config)
    if kind == "feishu":
        return {"msg_type": "text", "content": {"text": text}}
    if kind == "wecom":
        return {"msgtype": "text", "text": {"content": text}}
    if kind == "bark":
        return {"title": title, "body": content, "group": "Muse Hub"}
    return {"event": event_type, "title": title, "content": content}


async def _post_webhook(config: dict, event_type: str, title: str, content: str) -> bool:
    """Deliver one webhook; failures are logged without URL or payload details."""
    if not settings.enable_webhook:
        return False
    url = config.get("webhook_url")
    if not url:
        return False
    try:
        async with httpx.AsyncClient(timeout=WEBHOOK_TIMEOUT_SECONDS) as client:
            if _resolve_type(config) == "bark":
                try:
                    response = await client.get(
                        url, params={"title": title, "body": content, "group": "Muse Hub"}
                    )
                    response.raise_for_status()
                except Exception:  # noqa: BLE001 - fall back to Bark's POST form
                    response = await client.post(
                        url, json=_payload(config, event_type, title, content)
                    )
            else:
                response = await client.post(url, json=_payload(config, event_type, title, content))
            response.raise_for_status()
        return True
    except Exception as exc:  # noqa: BLE001 - notifications must never break callers
        logger.warning("webhook delivery failed (%s): %s", event_type, type(exc).__name__)
        return False


async def send_test_webhook(config: dict) -> bool:
    """Send a test notification using the supplied configuration."""
    return await _post_webhook(config, "test", "Muse Hub 测试通知", "Webhook 配置可用。")


def _notify_in_thread(event_type: str, title: str, content: str) -> None:
    """Load settings and deliver one notification in a daemon thread."""
    try:
        with SessionLocal() as db:
            config = get_settings(db)
        if not config.get("webhook_url") or event_type not in config.get("webhook_events", []):
            return
        asyncio.run(_post_webhook(config, event_type, title, content))
    except Exception as exc:  # noqa: BLE001 - background path is best effort
        logger.warning("webhook task failed (%s): %s", event_type, type(exc).__name__)


def notify_webhook(event_type: str, title: str, content: str) -> None:
    """Fire-and-forget a webhook notification without blocking the caller."""
    if not settings.enable_webhook or event_type not in EVENT_TYPES:
        return
    threading.Thread(target=_notify_in_thread, args=(event_type, title, content), daemon=True).start()

def get_default_proxy() -> str:
    """Return the hot-reloaded default proxy for direct Muse sessions."""
    try:
        with SessionLocal() as db:
            return str(get_settings(db).get("default_proxy") or "")
    except Exception as exc:  # noqa: BLE001 - proxy lookup must not break callers
        logger.warning("default proxy lookup failed: %s", type(exc).__name__)
        return ""


def rotate_openai_api_key(db: Session) -> str:
    """Generate, persist encrypted and return one plaintext OpenAI-compatible key."""
    token = "sk-muse-" + secrets.token_urlsafe(32)
    merged = get_settings(db)
    merged["openai_api_key"] = token
    row = db.get(AppSetting, "notifications")
    if row is None:
        row = AppSetting(key="notifications", value_json="{}")
        db.add(row)
    row.value_json = json.dumps(_stored_payload(merged), ensure_ascii=False)
    db.commit()
    return token
