"""Service layer for v1.6 fleet capability, security and custom connector extensions."""

from concurrent.futures import ThreadPoolExecutor

from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.exceptions import AppError, ForbiddenError
from app.services import workspace_service
from app.services.agent_snapshot import snapshot_agent
from app.services.error_text import _friendly_error
from app.services.muse_direct import fleet_control_ext as gateway_ext
from app.services.muse_direct.errors import MuseDirectError

_SECURITY_SECTIONS = {
    "permissions": gateway_ext.get_permission_defaults,
    "active_permissions": gateway_ext.list_active_permissions,
    "credentials": gateway_ext.list_credentials_metadata,
}


def _section_result(func, agent) -> dict:
    """Run one security section, isolating any single failure."""
    try:
        return {"data": func(agent), "error": None}
    except AppError as exc:
        return {"data": None, "error": exc.detail}
    except Exception as exc:  # noqa: BLE001 - isolate one section only
        return {"data": None, "error": _friendly_error(exc)}


def _guard(action: str, func, *args):
    """Translate gateway failures into user-facing AppError."""
    try:
        return func(*args)
    except AppError:
        raise
    except MuseDirectError as exc:
        raise AppError(f"{action}失败：{str(exc).strip() or _friendly_error(exc)}", 400) from exc
    except Exception as exc:  # noqa: BLE001 - re-raised with context
        raise AppError(f"{action}失败：{_friendly_error(exc)}", 400) from exc


def get_reasoning(db: Session, agent_id: int) -> dict:
    """Read one agent's reasoning depth configuration."""
    agent = workspace_service.get_direct_agent(db, agent_id)
    return _guard("读取思考深度", gateway_ext.get_reasoning_config, agent)


def update_reasoning(db: Session, agent_id: int, root_effort, subagent_effort) -> dict:
    """Update one agent's reasoning depth configuration."""
    agent = workspace_service.get_direct_agent(db, agent_id)
    return _guard("更新思考深度", gateway_ext.update_reasoning_config, agent, root_effort, subagent_effort)


def get_security_advanced(db: Session, agent_id: int) -> dict:
    """Aggregate defaults, active grants and credential metadata concurrently."""
    agent = snapshot_agent(workspace_service.get_direct_agent(db, agent_id))
    with ThreadPoolExecutor(max_workers=len(_SECURITY_SECTIONS)) as pool:
        futures = {name: pool.submit(_section_result, func, agent) for name, func in _SECURITY_SECTIONS.items()}
        sections = {name: future.result() for name, future in futures.items()}
    payload = {
        "agent_id": agent.id,
        "handle": agent.handle,
        "display_name": agent.display_name,
        "ok": all(section["error"] is None for section in sections.values()),
    }
    payload.update(sections)
    return payload


def update_permission_defaults(db: Session, agent_id: int, connector_default, network_default) -> dict:
    """Update default connector/network policies for one agent."""
    agent = workspace_service.get_direct_agent(db, agent_id)
    return _guard("更新默认权限策略", gateway_ext.update_permission_defaults, agent, connector_default, network_default)


def revoke_permission(db: Session, agent_id: int, permission_id: str) -> dict:
    """Revoke one long-lived egress grant."""
    agent = workspace_service.get_direct_agent(db, agent_id)
    return _guard("撤销长期授权", gateway_ext.revoke_active_permission, agent, permission_id)


def update_hitl_mode(db: Session, agent_id: int, hitl_mode: str) -> dict:
    """Update the real HITL mode field for one agent."""
    agent = workspace_service.get_direct_agent(db, agent_id)
    return _guard("更新 HITL 模式", gateway_ext.update_hitl_mode_v2, agent, hitl_mode)


def list_custom_connectors(db: Session, agent_id: int) -> list[dict]:
    """List custom connectors registered for one agent."""
    agent = workspace_service.get_direct_agent(db, agent_id)
    return _guard("读取自定义连接器", gateway_ext.list_custom_connectors, agent)


def register_custom_connector(db: Session, agent_id: int, payload: dict) -> dict:
    """Register one custom connector after SSRF validation."""
    if not settings.enable_external_mcp:
        raise ForbiddenError("服务器已关闭自定义 MCP 接入")
    agent = workspace_service.get_direct_agent(db, agent_id)
    return _guard("注册自定义连接器", gateway_ext.register_custom_connector, agent, payload)


def delete_custom_connector(db: Session, agent_id: int, connector_id: str) -> dict:
    """Delete one custom connector."""
    agent = workspace_service.get_direct_agent(db, agent_id)
    return _guard("删除自定义连接器", gateway_ext.delete_custom_connector, agent, connector_id)


def delete_credential(db: Session, agent_id: int, name: str) -> dict:
    """Delete one stored credential by name."""
    agent = workspace_service.get_direct_agent(db, agent_id)
    return _guard("删除凭据", gateway_ext.delete_credential, agent, name)


def get_connect_info(db: Session, agent_id: int, connector_id: str) -> dict:
    """Read one connector's connect info."""
    agent = workspace_service.get_direct_agent(db, agent_id)
    return _guard("读取连接器接入信息", gateway_ext.get_connector_connect_info, agent, connector_id)


def disconnect_connector(db: Session, agent_id: int, connector_id: str) -> dict:
    """Disconnect one connector."""
    agent = workspace_service.get_direct_agent(db, agent_id)
    return _guard("断开连接器", gateway_ext.disconnect_connector, agent, connector_id)


__all__ = [
    "get_reasoning",
    "update_reasoning",
    "get_security_advanced",
    "update_permission_defaults",
    "revoke_permission",
    "update_hitl_mode",
    "list_custom_connectors",
    "register_custom_connector",
    "delete_custom_connector",
    "delete_credential",
    "get_connect_info",
    "disconnect_connector",
]
