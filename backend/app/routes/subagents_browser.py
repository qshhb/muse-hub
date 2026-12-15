"""Admin routes for subagent status, remote browser tasks and Noise streams."""

from __future__ import annotations

import asyncio
import json
import logging
from typing import Any, AsyncIterator

from fastapi import APIRouter, Body, Depends, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.models import User
from app.routes.deps import confirm_takeover, require_admin
from app.services import subagents_browser_service

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api", tags=["subagents-browser"], dependencies=[Depends(require_admin)])

STREAM_HEADERS = {
    "Cache-Control": "no-cache",
    "Connection": "keep-alive",
    "X-Accel-Buffering": "no",
}


class ClipboardRequest(BaseModel):
    """Body for one clipboard copy/paste action on a browser task."""

    model_config = ConfigDict(extra="forbid")

    action: str = Field(default="", max_length=16)
    text: str = ""
    expected_takeover_id: str | None = Field(default=None, max_length=200)
    operation_id: str | None = Field(default=None, max_length=200)


class ConfirmOnlyRequest(BaseModel):
    """Body carrying the explicit confirmation flag for sensitive writes."""

    model_config = ConfigDict(extra="forbid")

    confirm: bool = False


def _confirmed(body: ConfirmOnlyRequest | None) -> bool:
    """Return the explicit confirmation flag from an optional request body."""
    return bool(body.confirm) if body is not None else False


def _audit(admin: User, action: str, agent_id: int, **extra: object) -> None:
    """Write one admin action to the application audit log."""
    detail = " ".join(f"{key}={value}" for key, value in extra.items())
    logger.info("audit action=%s admin=%s agent=%s %s", action, admin.username, agent_id, detail)


def _sse(payload: dict) -> str:
    """Encode one SSE data frame."""
    return f"data: {json.dumps(payload, ensure_ascii=False, separators=(',', ':'))}\n\n"


async def _sse_frames(agent, domain: str, max_seconds: float) -> AsyncIterator[str]:
    """Encode the Noise stream and always close its iterator on disconnect."""
    iterator = subagents_browser_service.stream_events(agent, domain, max_seconds=max_seconds)
    try:
        async for payload in iterator:
            yield _sse(payload)
    finally:
        await iterator.aclose()


@router.get("/agents/{agent_id}/subagents")
async def agent_subagents(
    agent_id: int,
    limit: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
) -> dict:
    """子代理实时态：active/recent 列表及数量，404 时返回 unsupported 降级。"""
    data = await subagents_browser_service.list_subagents(db, agent_id, limit=limit)
    return {"data": data}


@router.get("/agents/{agent_id}/browser-tasks/context")
async def agent_browser_context(agent_id: int, db: Session = Depends(get_db)) -> dict:
    """汇总远程浏览器调试准入、活跃任务与最新动作快照（只读）。"""
    data = await subagents_browser_service.browser_context(db, agent_id)
    return {"data": data}


@router.get("/agents/{agent_id}/browser-tasks/{task_id}")
async def agent_browser_task(agent_id: int, task_id: str, db: Session = Depends(get_db)) -> dict:
    """读取单个远程浏览器任务快照。"""
    data = await subagents_browser_service.browser_task(db, agent_id, task_id)
    return {"data": data}


@router.post("/agents/{agent_id}/browser-tasks/{task_id}/lease")
async def agent_browser_task_lease(
    agent_id: int,
    task_id: str,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict:
    """只读查询该浏览器任务的租约信息（browser_task.lease_info）。"""
    data = await subagents_browser_service.browser_lease(db, agent_id, task_id)
    _audit(admin, "browser_task.lease_read", agent_id, task=task_id)
    return {"data": data}


@router.post("/agents/{agent_id}/browser-tasks/{task_id}/takeover", dependencies=[Depends(confirm_takeover)])
async def agent_browser_task_takeover(
    agent_id: int,
    task_id: str,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict:
    """人工接管该浏览器任务（browser_task.takeover）。"""
    data = await subagents_browser_service.browser_takeover(db, agent_id, task_id)
    _audit(admin, "browser_task.takeover", agent_id, task=task_id)
    return {"data": data}


@router.post("/agents/{agent_id}/browser-tasks/{task_id}/release")
async def agent_browser_task_release(
    agent_id: int,
    task_id: str,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict:
    """释放该浏览器任务的接管租约（browser_task.release）。"""
    data = await subagents_browser_service.browser_release(db, agent_id, task_id)
    _audit(admin, "browser_task.release", agent_id, task=task_id)
    return {"data": data}


@router.post("/agents/{agent_id}/browser-tasks/{task_id}/clipboard")
async def agent_browser_task_clipboard(
    agent_id: int,
    task_id: str,
    payload: ClipboardRequest,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict:
    """复制/粘贴浏览器任务剪贴板（显式管理动作，带 action 与长度校验）。"""
    data = await subagents_browser_service.browser_clipboard(
        db,
        agent_id,
        task_id,
        action=payload.action,
        text=payload.text,
        expected_takeover_id=payload.expected_takeover_id,
        operation_id=payload.operation_id,
    )
    _audit(admin, "browser_task.clipboard", agent_id, task=task_id, clipboard=payload.action)
    return {"data": data}


@router.patch("/agents/{agent_id}/browser-tasks/{task_id}/viewer")
async def agent_browser_task_viewer(
    agent_id: int,
    task_id: str,
    payload: dict[str, Any] | None = Body(default=None),
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict:
    """更新该浏览器任务的查看器参数（browser_task.viewer，body 原样透传）。"""
    data = await subagents_browser_service.browser_viewer(db, agent_id, task_id, payload)
    _audit(admin, "browser_task.viewer", agent_id, task=task_id)
    return {"data": data}


@router.post("/agents/{agent_id}/browser-tasks/{task_id}/stop")
async def agent_browser_task_stop(
    agent_id: int,
    task_id: str,
    body: ConfirmOnlyRequest | None = None,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict:
    """停止该浏览器任务（browser_task.stop，需 confirm=true）。"""
    data = await subagents_browser_service.browser_stop(
        db, agent_id, task_id, confirm=_confirmed(body)
    )
    _audit(admin, "browser_task.stop", agent_id, task=task_id)
    return {"data": data}


@router.post("/agents/{agent_id}/browser-tasks/{task_id}/end-and-release")
async def agent_browser_task_end_and_release(
    agent_id: int,
    task_id: str,
    body: ConfirmOnlyRequest | None = None,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict:
    """结束该浏览器任务并释放租约（browser_task.end_and_release，需 confirm=true）。"""
    data = await subagents_browser_service.browser_end_and_release(
        db, agent_id, task_id, confirm=_confirmed(body)
    )
    _audit(admin, "browser_task.end_and_release", agent_id, task=task_id)
    return {"data": data}


@router.post("/agents/{agent_id}/browser-tasks/{task_id}/clipboard/readiness")
async def agent_browser_task_clipboard_readiness(
    agent_id: int,
    task_id: str,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict:
    """查询该浏览器任务的剪贴板就绪状态（browser_task.clipboard.readiness）。"""
    data = await subagents_browser_service.browser_clipboard_readiness(db, agent_id, task_id)
    _audit(admin, "browser_task.clipboard.readiness", agent_id, task=task_id)
    return {"data": data}


@router.post("/agents/{agent_id}/browser-tasks/{task_id}/heartbeat")
async def agent_browser_task_heartbeat(
    agent_id: int,
    task_id: str,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict:
    """为该浏览器任务续约心跳（browser_task.heartbeat）。"""
    data = await subagents_browser_service.browser_heartbeat(db, agent_id, task_id)
    _audit(admin, "browser_task.heartbeat", agent_id, task=task_id)
    return {"data": data}


@router.post("/agents/{agent_id}/browser-tasks/{task_id}/present")
async def agent_browser_task_present(
    agent_id: int,
    task_id: str,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict:
    """将该浏览器任务呈现在查看器中（browser_task.present）。"""
    data = await subagents_browser_service.browser_present(db, agent_id, task_id)
    _audit(admin, "browser_task.present", agent_id, task=task_id)
    return {"data": data}


@router.post("/agents/{agent_id}/browser-tasks/{task_id}/close")
async def agent_browser_task_close(
    agent_id: int,
    task_id: str,
    body: ConfirmOnlyRequest | None = None,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict:
    """关闭该浏览器任务（browser_task.close，需 confirm=true）。"""
    data = await subagents_browser_service.browser_close(
        db, agent_id, task_id, confirm=_confirmed(body)
    )
    _audit(admin, "browser_task.close", agent_id, task=task_id)
    return {"data": data}


@router.post("/agents/{agent_id}/browser-tasks/{task_id}/refresh-environment")
async def agent_browser_task_refresh_environment(
    agent_id: int,
    task_id: str,
    body: ConfirmOnlyRequest | None = None,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict:
    """刷新该浏览器任务的环境（browser_task.refresh_environment，需 confirm=true）。"""
    data = await subagents_browser_service.browser_refresh_environment(
        db, agent_id, task_id, confirm=_confirmed(body)
    )
    _audit(admin, "browser_task.refresh_environment", agent_id, task=task_id)
    return {"data": data}


@router.get("/agents/{agent_id}/stream/{domain}")
async def agent_noise_stream(
    agent_id: int,
    domain: str,
    max_seconds: int = Query(default=50, ge=1, le=60),
    db: Session = Depends(get_db),
) -> StreamingResponse:
    """SSE 桥接 Noise 长流：activity|tasks|computer，断开即释放底层订阅。"""
    safe_domain = subagents_browser_service.stream_domain(domain)
    agent = await asyncio.to_thread(subagents_browser_service.get_agent, db, agent_id)
    frames = _sse_frames(agent, safe_domain, float(max_seconds))
    return StreamingResponse(frames, media_type="text/event-stream", headers=STREAM_HEADERS)


__all__ = ["router", "STREAM_HEADERS", "ClipboardRequest", "ConfirmOnlyRequest"]
