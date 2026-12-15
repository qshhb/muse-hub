"""One-shot secret dispatch that never persists the secret material."""

import asyncio
import json
import threading
import time

from sqlalchemy import select

from app.core.config import settings
from app.core.db import SessionLocal
from app.core.exceptions import ForbiddenError
from app.models import Agent, Channel, ChannelMember, Message
from app.schemas.secret import SecretDispatchCreate
from app.services import muse_direct_client, notification_service

EPHEMERAL_TTL_SECONDS = 120.0
_EPHEMERAL_SECRETS: dict[int, list[dict]] = {}
_EPHEMERAL_LOCK = threading.Lock()


def mask_account(account: str | None) -> str | None:
    """Mask accounts while keeping enough digits for the operator to recognize them."""
    value = (account or "").strip()
    if not value:
        return None
    if "@" in value:
        local, domain = value.split("@", 1)
        head = local[:3] if len(local) > 3 else local[:1]
        return f"{head}***@{domain}"
    digits = value.replace(" ", "").replace("-", "")
    if digits.isdigit() and len(digits) >= 7:
        return f"{digits[:3]}****{digits[-4:]}"
    if len(value) <= 2:
        return f"{value[:1]}***"
    if len(value) <= 4:
        return f"{value[:1]}***{value[-1]}"
    return f"{value[:2]}***{value[-2:]}"


def _purge_locked(agent_id: int, now: float) -> None:
    """Drop expired ephemeral entries while holding the queue lock."""
    rows = _EPHEMERAL_SECRETS.get(agent_id, [])
    alive = [row for row in rows if row["expires_at"] > now]
    if alive:
        _EPHEMERAL_SECRETS[agent_id] = alive
    else:
        _EPHEMERAL_SECRETS.pop(agent_id, None)


def push_ephemeral(agent_id: int, item: dict) -> None:
    """Queue one secret for a single poll delivery."""
    now = time.time()
    row = {**item, "expires_at": now + EPHEMERAL_TTL_SECONDS}
    with _EPHEMERAL_LOCK:
        _purge_locked(agent_id, now)
        _EPHEMERAL_SECRETS.setdefault(agent_id, []).append(row)


def take_ephemeral(agent_id: int) -> list[dict]:
    """Return and consume all unexpired secrets for one agent."""
    now = time.time()
    with _EPHEMERAL_LOCK:
        _purge_locked(agent_id, now)
        rows = _EPHEMERAL_SECRETS.pop(agent_id, [])
    return [{key: value for key, value in row.items() if key != "expires_at"} for row in rows]


def _receipt_message(channel: Channel, agent: Agent, payload: SecretDispatchCreate, masked: str | None) -> Message:
    """Build the masked receipt persisted in the channel timeline."""
    content = f"已提交给 @{agent.handle} 的凭证投递请求「{payload.label}」"
    content += f"（账号：{masked}）" if masked else ""
    meta = {"secret_receipt": {
        "target_agent_id": agent.id, "target_handle": agent.handle,
        "label": payload.label, "masked_account": masked,
    }}
    return Message(
        channel_id=channel.id, sender_type="system", sender_name="system", msg_type="secret_receipt",
        content=content, mentions_json="[]", hop_count=0, meta_json=json.dumps(meta, ensure_ascii=False),
    )


def create_dispatch(db, channel: Channel, payload: SecretDispatchCreate):
    """Persist a masked receipt and prepare one non-persistent delivery."""
    if not settings.enable_secret_dispatch:
        raise ForbiddenError("服务器已关闭凭证投递")
    agent = db.get(Agent, payload.target_agent_id)
    if agent is None:
        return None, None
    secret = payload.secret.get_secret_value()
    masked = mask_account(payload.account)
    message = _receipt_message(channel, agent, payload, masked)
    db.add(message)
    db.flush()
    if agent.transport.startswith("external_"):
        push_ephemeral(agent.id, {
            "label": payload.label, "account": masked, "secret": secret,
            "note": payload.note or "",
        })
        return message, None
    if agent.transport != "muse_direct":
        return message, {"unsupported": True}
    prompt = (
        f"【安全派发｜仅本次有效】\n项目：{payload.label}\n"
        f"账号：{payload.account or '未填写'}\n密钥/验证码：{secret}\n"
        f"备注：{payload.note or '无'}\n请立即使用，不要复述或写入任何持久化存储。"
    )
    return message, {"agent_id": agent.id, "channel_id": channel.id, "prompt": prompt}


def _delivery_snapshot(agent_id: int, channel_id: int):
    """Load an immutable direct-agent snapshot and its isolated session id."""
    with SessionLocal() as db:
        agent = db.get(Agent, agent_id)
        if agent is None or not agent.muse_cookie_enc:
            return None, None
        member = db.scalar(select(ChannelMember).where(
            ChannelMember.channel_id == channel_id, ChannelMember.agent_id == agent_id
        ))
        session_id = (member.meta_session_id if member is not None else None) or agent.muse_session_id
        snapshot = type("_Snapshot", (), {
            "id": agent.id, "handle": agent.handle, "muse_cookie_enc": agent.muse_cookie_enc,
            "muse_proxy_url": agent.muse_proxy_url, "muse_session_id": agent.muse_session_id,
        })()
        return snapshot, session_id or None


def _mark_delivery_auth_expired(agent_id: int) -> None:
    """Persist the auth-expired state without ever logging secret content."""
    with SessionLocal() as db:
        current = db.get(Agent, agent_id)
        if current is not None:
            was_expired = current.status == "auth_expired"
            current.status = "auth_expired"
            current.current_step = "Muse Cookie 已失效，安全派发失败"
            db.commit()
            if not was_expired:
                notification_service.notify_webhook(
                    "auth_expired", f"@{current.handle} 登录已失效", "安全派发失败"
                )


async def _persist_delivery_reply(delivery: dict, handle: str) -> None:
    """A model can repeat the secret in text or choices. Store only a local acknowledgement."""
    text = "凭证已投递，远端回复不进入群聊。"
    meta = {"choices": []}
    with SessionLocal() as db:
        message = Message(
            channel_id=delivery["channel_id"], sender_type="agent", sender_id=delivery["agent_id"],
            sender_name=handle, msg_type="chat", content=text, mentions_json="[]",
            hop_count=0, meta_json=json.dumps(meta, ensure_ascii=False),
        )
        db.add(message)
        db.commit()
        db.refresh(message)
        from app.realtime.hub import manager
        from app.schemas.message import MessageOut

        payload = MessageOut.model_validate(message).model_dump(mode="json")
        await manager.broadcast(message.channel_id, "message.created", payload)


async def _notify_delivery_failure(channel_id: int, handle: str, exc: BaseException) -> None:
    """Broadcast a sanitized failure notice without ever logging or storing secret plaintext."""
    import logging

    logging.getLogger("muse.secret").warning("secret delivery failed for @%s: %s", handle, type(exc).__name__)
    with SessionLocal() as db:
        notice = Message(
            channel_id=channel_id, sender_type="system", sender_name="system", msg_type="system",
            content=f"⚠️ 向 @{handle} 投递安全凭证失败（{type(exc).__name__}），原密文未落盘，请检查代理或重试。",
            mentions_json="[]", hop_count=0, meta_json="{}",
        )
        db.add(notice)
        db.commit()
        db.refresh(notice)
        from app.realtime.hub import manager
        from app.schemas.message import MessageOut

        await manager.broadcast(channel_id, "message.created", MessageOut.model_validate(notice).model_dump(mode="json"))


async def _deliver_direct(delivery: dict) -> None:
    """Discard the remote reply and persist only a local acknowledgement."""
    snapshot, session_id = _delivery_snapshot(delivery["agent_id"], delivery["channel_id"])
    if snapshot is None:
        return
    try:
        await asyncio.to_thread(
            muse_direct_client.send_message_rich, snapshot, delivery["prompt"], session_id=session_id
        )
    except muse_direct_client.MuseAuthError:
        _mark_delivery_auth_expired(delivery["agent_id"])
        return
    except Exception as exc:  # noqa: BLE001 - report class name only, never secret text
        await _notify_delivery_failure(delivery["channel_id"], snapshot.handle, exc)
        return
    await _persist_delivery_reply(delivery, snapshot.handle)


def schedule_delivery(delivery: dict | None) -> None:
    """Run direct delivery in the background; external agents consume the poll queue."""
    if not delivery or delivery.get("unsupported"):
        return
    asyncio.get_running_loop().create_task(_deliver_direct(delivery))
