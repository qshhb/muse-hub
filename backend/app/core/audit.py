"""Production log filtering and metadata-only security events."""

import logging
import re

from starlette.types import ASGIApp, Message, Receive, Scope, Send

audit = logging.getLogger("muse.audit")
_SENSITIVE = re.compile(
    r"(?i)\b(?:authorization|bearer|cookie|set-cookie|hatch_sess|password|token|access_token|"
    r"api[_-]?key|secret|ticket|session_token|jwt_secret|data_encryption_secret)\b[\"']?\s*[:= ]"
    r"|\beyJ[\w-]+\.[\w-]+\.|\bsk-muse-|[?&][^\s=]+="
)
_URL = re.compile(r"(?:https?|wss?|socks5h?)://\S+", re.IGNORECASE)


class SensitiveLogFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        if record.name == "uvicorn.access":
            return False
        text = record.getMessage()
        if _SENSITIVE.search(text):
            text = "[敏感日志已隐藏]"
        else:
            text = _URL.sub("[URL]", text)
        if record.exc_info and record.exc_info[0]:
            text += f" ({record.exc_info[0].__name__})"
        record.msg = text.replace("\r", " ").replace("\n", " ")
        record.args = ()
        record.exc_info = record.exc_text = record.stack_info = None
        return True


def configure_production_logs() -> None:
    for name in (None, "uvicorn", "uvicorn.error", "uvicorn.access"):
        for handler in logging.getLogger(name).handlers:
            if not any(isinstance(item, SensitiveLogFilter) for item in handler.filters):
                handler.addFilter(SensitiveLogFilter())
    audit.setLevel(logging.INFO)


class AuditMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["method"] not in {"POST", "PUT", "PATCH", "DELETE"}:
            await self.app(scope, receive, send)
            return
        status = 500

        async def track_status(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
            await send(message)

        try:
            await self.app(scope, receive, track_status)
        finally:
            actor = scope.get("state", {}).get("audit_actor", "anonymous")
            operation = getattr(scope.get("endpoint"), "__name__", "unknown")
            agent_id = scope.get("path_params", {}).get("agent_id")
            audit.info("actor=%s method=%s operation=%s agent=%s status=%s", actor, scope["method"],
                       operation, agent_id if isinstance(agent_id, int) else "-", status)
