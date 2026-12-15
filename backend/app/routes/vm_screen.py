"""Admin routes and RFB WebSocket proxy for live Meta Muse VM browser viewing and takeover."""

import asyncio

from fastapi import APIRouter, Depends, Query, WebSocket
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.models import User
from app.routes.deps import confirm_takeover, require_admin
from app.services import vm_screen_bridge, vm_screen_service

router = APIRouter(tags=["vm-screen"])


class ReleaseIn(BaseModel):
    close_browser: bool = False


class ClipboardPasteIn(BaseModel):
    text: str = Field(min_length=1, max_length=4000)


@router.post("/api/agents/{agent_id}/vm-screen/start")
async def start_vm_screen(
    agent_id: int,
    task_id: str | None = Query(default=None),
    db: Session = Depends(get_db),
    _admin: User = Depends(require_admin),
):
    """Attach to or wake up a Meta Muse VM browser task and issue a noVNC stream URL."""
    return {"data": await asyncio.to_thread(vm_screen_service.start_screen, db, agent_id, task_id)}


@router.get("/api/agents/{agent_id}/vm-screen/status")
async def vm_screen_status(agent_id: int, db: Session = Depends(get_db), _admin: User = Depends(require_admin)):
    """Fetch current VM browser ownership and active URL."""
    return {"data": await asyncio.to_thread(vm_screen_service.get_screen_status, db, agent_id)}


@router.post("/api/agents/{agent_id}/vm-screen/takeover", dependencies=[Depends(confirm_takeover)])
async def takeover_vm_screen(agent_id: int, db: Session = Depends(get_db), _admin: User = Depends(require_admin)):
    """Take interactive mouse/keyboard control of the Muse VM browser."""
    return {"data": await asyncio.to_thread(vm_screen_service.takeover_screen, db, agent_id)}


@router.post("/api/agents/{agent_id}/vm-screen/release")
async def release_vm_screen(
    agent_id: int,
    payload: ReleaseIn = ReleaseIn(),
    db: Session = Depends(get_db),
    _admin: User = Depends(require_admin),
):
    """Release control back to Muse (optionally closing the browser task)."""
    return {
        "data": await asyncio.to_thread(
            vm_screen_service.release_screen, db, agent_id, payload.close_browser
        )
    }


@router.post("/api/agents/{agent_id}/vm-screen/clipboard")
async def paste_vm_clipboard(
    agent_id: int,
    payload: ClipboardPasteIn,
    db: Session = Depends(get_db),
    _admin: User = Depends(require_admin),
):
    """Send UTF-8 text into the Muse VM browser clipboard for easy Ctrl+V."""
    return {"data": await asyncio.to_thread(vm_screen_service.paste_clipboard, db, agent_id, payload.text)}


@router.websocket("/api/vm-screen/ws/{session_token}")
async def vm_screen_rfb_ws(websocket: WebSocket, session_token: str):
    """Token-gated binary RFB WebSocket bridged directly to Meta Muse's VM websockify."""
    session = vm_screen_service.get_session_by_token(session_token)
    if session is None:
        await websocket.close(code=4401)
        return
    await vm_screen_bridge.bridge_rfb_websocket(websocket, session)
