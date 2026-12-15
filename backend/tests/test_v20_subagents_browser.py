"""Tests for Phase 20e: subagent status, browser task context and Noise streams."""

from __future__ import annotations

import asyncio
import contextlib
import json
import uuid

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core.db import SessionLocal
from app.core.exceptions import register_exception_handlers
from app.core.security import hash_password
from app.models import User
from app.services import subagents_browser_service
from app.services.muse_direct import noise_streams, subagents_browser
from app.services.muse_direct.errors import MuseDirectError


class GatewayError(Exception):
    """Minimal stand-in for muse_cli's GatewayError carrying .status/.payload."""

    def __init__(self, status: int, payload: str = ""):
        self.status = status
        self.payload = payload
        super().__init__(f"gateway status={status} payload={payload}")


def gateway_failure(status: int, payload: str = "") -> MuseDirectError:
    """Wrap a gateway status the way the direct-Muse transport does."""
    error = MuseDirectError("Meta Muse 通信失败")
    error.__cause__ = GatewayError(status, payload)
    return error


class FakeGateway:
    """Gateway double covering JSON calls, subscriptions and close tracking."""

    def __init__(self, responses=None, records=None):
        self.calls: list[tuple[str, dict]] = []
        self.responses = responses or {}
        self.records = records or []
        self.closed = False

    def call_json(self, method, path_params=None, body=None, query=None, timeout=None):
        self.calls.append(
            (method, {"path_params": path_params or {}, "body": body or {}, "query": query or {}})
        )
        value = self.responses.get(method, {})
        if isinstance(value, Exception):
            raise value
        return value

    def subscribe_raw(
        self, method, path_params=None, body=None, query=None,
        max_records=100, idle_timeout=10, overall_timeout=120, on_record=None,
    ):
        self.calls.append((method, {"max_records": max_records}))
        for record in list(self.records)[:max_records]:
            if on_record:
                raw = record if isinstance(record, (bytes, bytearray)) else json.dumps(record).encode()
                on_record(raw)
        return list(self.records)[:max_records]

    def close(self):
        self.closed = True


@contextlib.contextmanager
def fake_session(gateway):
    yield gateway


@pytest.fixture()
def v20_client(client, admin_headers):
    """Mount only the 20e router on a local app against the shared test DB."""
    app = FastAPI()
    register_exception_handlers(app)
    from app.routes import subagents_browser as routes

    app.include_router(routes.router)
    with TestClient(app) as local_client:
        yield local_client


@pytest.fixture()
def v20_agent(agent_factory):
    return agent_factory(transport="muse_direct", muse_cookie="hatch_sess=fake-cookie-123")


def _patch_gateway(monkeypatch, gateway):
    monkeypatch.setattr(subagents_browser, "_session", lambda *_args, **_kwargs: fake_session(gateway))


def _patch_stream(monkeypatch, gateway):
    monkeypatch.setattr(noise_streams, "_session", lambda *_args, **_kwargs: fake_session(gateway))


def _member_headers(client):
    username = f"member-{uuid.uuid4().hex[:8]}"
    with SessionLocal() as db:
        db.add(User(username=username, password_hash=hash_password("member-password"), role="member"))
        db.commit()
    login = client.post("/api/auth/login", json={"username": username, "password": "member-password"})
    assert login.status_code == 200, login.text
    return {"Authorization": f"Bearer {login.json()['data']['access_token']}"}


def test_v20_subagents_list_returns_contract(v20_client, v20_agent, admin_headers, monkeypatch):
    gateway = FakeGateway(responses={"subagents.list": {
        "active": [{"agent_id": "s-active", "status": "running"}],
        "active_count": 1,
        "limit": 20,
        "recent": [{"agent_id": "s-1", "status": "completed"}, {"agent_id": "s-2"}],
        "recent_count": 2,
        "scope": "descendants",
    }})
    _patch_gateway(monkeypatch, gateway)
    response = v20_client.get(f"/api/agents/{v20_agent['id']}/subagents", headers=admin_headers)
    assert response.status_code == 200, response.text
    data = response.json()["data"]
    assert set(data) >= {"active", "active_count", "limit", "recent", "recent_count", "unsupported"}
    assert data["active_count"] == 1 and data["recent_count"] == 2
    assert data["unsupported"] is False and data["scope"] == "descendants"
    assert gateway.calls[0][0] == "subagents.list"
    assert gateway.calls[0][1]["query"] == {"limit": 20}


def test_v20_subagents_list_passes_limit(v20_client, v20_agent, admin_headers, monkeypatch):
    gateway = FakeGateway(responses={"subagents.list": {"active": [], "recent": []}})
    _patch_gateway(monkeypatch, gateway)
    response = v20_client.get(
        f"/api/agents/{v20_agent['id']}/subagents?limit=3", headers=admin_headers
    )
    assert response.status_code == 200, response.text
    assert gateway.calls[0][1]["query"] == {"limit": 3}
    assert response.json()["data"]["limit"] == 3


def test_v20_subagents_empty_list_has_zero_counts(v20_client, v20_agent, admin_headers, monkeypatch):
    gateway = FakeGateway(responses={"subagents.list": {"active": [], "recent": []}})
    _patch_gateway(monkeypatch, gateway)
    data = v20_client.get(f"/api/agents/{v20_agent['id']}/subagents", headers=admin_headers).json()["data"]
    assert data["active"] == [] and data["recent"] == []
    assert data["active_count"] == 0 and data["recent_count"] == 0
    assert data["unsupported"] is False


def test_v20_subagents_404_degrades_to_unsupported(v20_client, v20_agent, admin_headers, monkeypatch):
    gateway = FakeGateway(responses={"subagents.list": gateway_failure(404)})
    _patch_gateway(monkeypatch, gateway)
    response = v20_client.get(f"/api/agents/{v20_agent['id']}/subagents", headers=admin_headers)
    assert response.status_code == 200, response.text
    data = response.json()["data"]
    assert data["unsupported"] is True
    assert data["active"] == [] and data["recent"] == []


def test_v20_subagents_rejects_limit_out_of_range(v20_client, v20_agent, admin_headers):
    response = v20_client.get(
        f"/api/agents/{v20_agent['id']}/subagents?limit=0", headers=admin_headers
    )
    assert response.status_code == 422


def test_v20_browser_context_aggregates_gate_and_tasks(v20_client, v20_agent, admin_headers, monkeypatch):
    gateway = FakeGateway(responses={
        "browser.debug_access.get": {"allowed": True},
        "computer.context": {
            "tasks": [
                {"browser_task_id": "browser-task:abc", "title": "Browser", "status": "Completed"},
                {"task_id": "t-2", "title": "Second"},
            ],
            "default_desktop_image": {"url": "/api/computer/assets/desktop-v2.png"},
        },
    })
    _patch_gateway(monkeypatch, gateway)
    response = v20_client.get(
        f"/api/agents/{v20_agent['id']}/browser-tasks/context", headers=admin_headers
    )
    assert response.status_code == 200, response.text
    data = response.json()["data"]
    assert data["debug_access"]["allowed"] is True
    assert data["active_count"] == 2
    assert data["tasks"][0]["task_id"] == "browser-task:abc"
    assert data["tasks"][1]["task_id"] == "t-2"
    assert data["read_only"] is True


def test_v20_browser_context_403_degrades_to_disallowed(v20_client, v20_agent, admin_headers, monkeypatch):
    gateway = FakeGateway(responses={
        "browser.debug_access.get": gateway_failure(403),
        "computer.context": gateway_failure(403),
    })
    _patch_gateway(monkeypatch, gateway)
    response = v20_client.get(
        f"/api/agents/{v20_agent['id']}/browser-tasks/context", headers=admin_headers
    )
    assert response.status_code == 200, response.text
    data = response.json()["data"]
    assert data["debug_access"]["allowed"] is False
    assert data["tasks"] == [] and data["active_count"] == 0


def test_v20_browser_task_invalid_id_rejected_before_gateway(v20_client, v20_agent, admin_headers, monkeypatch):
    gateway = FakeGateway()
    _patch_gateway(monkeypatch, gateway)
    response = v20_client.get(
        f"/api/agents/{v20_agent['id']}/browser-tasks/bad$id", headers=admin_headers
    )
    assert response.status_code == 400, response.text
    assert gateway.calls == []


def test_v20_browser_task_404_and_403_map_clearly(v20_client, v20_agent, admin_headers, monkeypatch):
    _patch_gateway(monkeypatch, FakeGateway(responses={"browser_task.get": gateway_failure(404)}))
    missing = v20_client.get(
        f"/api/agents/{v20_agent['id']}/browser-tasks/t-1", headers=admin_headers
    )
    assert missing.status_code == 404 and "不存在" in missing.json()["detail"]
    _patch_gateway(monkeypatch, FakeGateway(responses={"browser_task.get": gateway_failure(403)}))
    denied = v20_client.get(
        f"/api/agents/{v20_agent['id']}/browser-tasks/t-1", headers=admin_headers
    )
    assert denied.status_code == 403 and "403" in denied.json()["detail"]


def test_v20_browser_task_timeout_maps_to_504(v20_client, v20_agent, admin_headers, monkeypatch):
    _patch_gateway(monkeypatch, FakeGateway(responses={"browser_task.get": TimeoutError("slow")}))
    response = v20_client.get(
        f"/api/agents/{v20_agent['id']}/browser-tasks/t-1", headers=admin_headers
    )
    assert response.status_code == 504, response.text


def test_v20_browser_task_takeover_and_release_call_gateway(v20_client, v20_agent, admin_headers, monkeypatch):
    gateway = FakeGateway(responses={
        "browser_task.takeover": {"takeover_id": "tk-1"},
        "browser_task.release": {"released": True},
    })
    _patch_gateway(monkeypatch, gateway)
    takeover = v20_client.post(
        f"/api/agents/{v20_agent['id']}/browser-tasks/t-1/takeover", json={"confirm": True}, headers=admin_headers
    )
    release = v20_client.post(
        f"/api/agents/{v20_agent['id']}/browser-tasks/t-1/release", headers=admin_headers
    )
    assert takeover.status_code == 200 and release.status_code == 200
    assert [call[0] for call in gateway.calls] == ["browser_task.takeover", "browser_task.release"]
    assert gateway.calls[0][1]["path_params"] == {"task_id": "t-1"}
    assert gateway.calls[0][1]["body"] == {}


def test_v20_browser_lease_reads_lease_info(v20_client, v20_agent, admin_headers, monkeypatch):
    gateway = FakeGateway(responses={"browser_task.lease_info": {"lease": {"control_owner": "agent"}}})
    _patch_gateway(monkeypatch, gateway)
    response = v20_client.post(
        f"/api/agents/{v20_agent['id']}/browser-tasks/t-1/lease", headers=admin_headers
    )
    assert response.status_code == 200, response.text
    assert gateway.calls[0][0] == "browser_task.lease_info"


def test_v20_browser_clipboard_validates_action_and_length(v20_client, v20_agent, admin_headers, monkeypatch):
    gateway = FakeGateway()
    _patch_gateway(monkeypatch, gateway)
    bad_action = v20_client.post(
        f"/api/agents/{v20_agent['id']}/browser-tasks/t-1/clipboard",
        json={"action": "explode"}, headers=admin_headers,
    )
    assert bad_action.status_code == 400 and gateway.calls == []
    too_long = v20_client.post(
        f"/api/agents/{v20_agent['id']}/browser-tasks/t-1/clipboard",
        json={"action": "paste", "text": "x" * 16385}, headers=admin_headers,
    )
    assert too_long.status_code == 400 and gateway.calls == []


def test_v20_browser_clipboard_copy_uses_operation_id(v20_client, v20_agent, admin_headers, monkeypatch):
    gateway = FakeGateway(responses={"browser_task.clipboard.copy": {"text": "hello"}})
    _patch_gateway(monkeypatch, gateway)
    response = v20_client.post(
        f"/api/agents/{v20_agent['id']}/browser-tasks/t-1/clipboard",
        json={"action": "copy", "expected_takeover_id": "tk-1"}, headers=admin_headers,
    )
    assert response.status_code == 200, response.text
    method, args = gateway.calls[0]
    assert method == "browser_task.clipboard.copy"
    assert args["body"]["expected_takeover_id"] == "tk-1"
    assert args["body"]["operation_id"]
    assert "text" not in args["body"]


def test_v20_noise_stream_emits_sse_frames(v20_client, v20_agent, admin_headers, monkeypatch):
    record = {"event": "activity.updated", "seq": 7, "ts_ms": 123, "payload": {"n": 1}}
    gateway = FakeGateway(records=[record])
    _patch_stream(monkeypatch, gateway)
    response = v20_client.get(
        f"/api/agents/{v20_agent['id']}/stream/activity?max_seconds=5", headers=admin_headers
    )
    assert response.status_code == 200, response.text
    assert response.headers["content-type"].startswith("text/event-stream")
    assert '"type":"open"' in response.text
    assert '"type":"event"' in response.text and '"event":"activity.updated"' in response.text
    assert '"type":"closed"' in response.text
    assert gateway.closed is True
    assert gateway.calls[0][0] == "activity.subscribe"


def test_v20_noise_stream_rejects_unknown_domain(v20_client, v20_agent, admin_headers):
    response = v20_client.get(
        f"/api/agents/{v20_agent['id']}/stream/fs", headers=admin_headers
    )
    assert response.status_code == 400
    assert "activity" in response.json()["detail"]


def test_v20_noise_stream_disconnect_closes_gateway(monkeypatch):
    gateway = FakeGateway(records=[])
    _patch_stream(monkeypatch, gateway)

    async def run():
        stream = noise_streams.stream_events(object(), "activity", max_seconds=5)
        first = await stream.__anext__()
        assert first["type"] == "open"
        await stream.aclose()

    asyncio.run(run())
    assert gateway.closed is True


def test_v20_noise_parse_helpers():
    assert noise_streams.parse_record(b'data: {"event":"x","seq":1}') == {"event": "x", "seq": 1}
    assert noise_streams.parse_record(b"") is None
    assert noise_streams.parse_record(b"not-json") is None
    assert noise_streams.classify_record({"event": "x", "payload": {}}) == "event"
    assert noise_streams.classify_record({"type": "heartbeat"}) == "heartbeat"
    assert noise_streams.backoff_delay_ms(1) == 500
    assert noise_streams.backoff_delay_ms(99) == 10000


def test_v20_all_endpoints_require_admin(v20_client, v20_agent, client):
    headers = _member_headers(client)
    agent_id = v20_agent["id"]
    response = v20_client.get(f"/api/agents/{agent_id}/subagents", headers=headers)
    assert response.status_code == 403
    response = v20_client.get(f"/api/agents/{agent_id}/stream/activity", headers=headers)
    assert response.status_code == 403
    response = v20_client.post(
        f"/api/agents/{agent_id}/browser-tasks/t-1/release", headers=headers
    )
    assert response.status_code == 403
    assert v20_client.get(f"/api/agents/{agent_id}/subagents").status_code == 401


def test_v20_subagent_id_validation():
    assert subagents_browser.validate_task_id("browser-task:abc-1") == "browser-task:abc-1"
    with pytest.raises(Exception):
        subagents_browser.validate_task_id("bad id")


def test_v20_service_stream_domain_raises_app_error():
    from app.core.exceptions import AppError

    with pytest.raises(AppError):
        subagents_browser_service.stream_domain("fs")


def test_v20_browser_viewer_patches_with_body(v20_client, v20_agent, admin_headers, monkeypatch):
    gateway = FakeGateway(responses={"browser_task.viewer": {"viewer": {"mode": "human"}}})
    _patch_gateway(monkeypatch, gateway)
    response = v20_client.patch(
        f"/api/agents/{v20_agent['id']}/browser-tasks/t-1/viewer",
        json={"mode": "human"},
        headers=admin_headers,
    )
    assert response.status_code == 200, response.text
    assert response.json()["data"] == {"viewer": {"mode": "human"}}
    assert gateway.calls[0][0] == "browser_task.viewer"
    assert gateway.calls[0][1]["path_params"] == {"task_id": "t-1"}
    assert gateway.calls[0][1]["body"] == {"mode": "human"}


def test_v20_browser_stop_requires_confirm(v20_client, v20_agent, admin_headers, monkeypatch):
    gateway = FakeGateway(responses={"browser_task.stop": {"stopped": True}})
    _patch_gateway(monkeypatch, gateway)
    url = f"/api/agents/{v20_agent['id']}/browser-tasks/t-1/stop"
    missing = v20_client.post(url, headers=admin_headers)
    assert missing.status_code == 400 and "confirm" in missing.json()["detail"]
    refused = v20_client.post(url, json={"confirm": False}, headers=admin_headers)
    assert refused.status_code == 400
    assert gateway.calls == []
    ok = v20_client.post(url, json={"confirm": True}, headers=admin_headers)
    assert ok.status_code == 200, ok.text
    assert gateway.calls[0][0] == "browser_task.stop"
    assert gateway.calls[0][1]["path_params"] == {"task_id": "t-1"}
    assert gateway.calls[0][1]["body"] == {}


def test_v20_browser_end_and_release_requires_confirm(v20_client, v20_agent, admin_headers, monkeypatch):
    gateway = FakeGateway(responses={"browser_task.end_and_release": {"ended": True}})
    _patch_gateway(monkeypatch, gateway)
    url = f"/api/agents/{v20_agent['id']}/browser-tasks/t-1/end-and-release"
    assert v20_client.post(url, headers=admin_headers).status_code == 400
    assert gateway.calls == []
    ok = v20_client.post(url, json={"confirm": True}, headers=admin_headers)
    assert ok.status_code == 200, ok.text
    assert gateway.calls[0][0] == "browser_task.end_and_release"


def test_v20_browser_clipboard_readiness_posts_to_gateway(
    v20_client, v20_agent, admin_headers, monkeypatch
):
    gateway = FakeGateway(responses={"browser_task.clipboard.readiness": {"ready": True}})
    _patch_gateway(monkeypatch, gateway)
    response = v20_client.post(
        f"/api/agents/{v20_agent['id']}/browser-tasks/t-1/clipboard/readiness",
        headers=admin_headers,
    )
    assert response.status_code == 200, response.text
    assert response.json()["data"] == {"ready": True}
    assert gateway.calls[0][0] == "browser_task.clipboard.readiness"


def test_v20_browser_lifecycle_extras_forward(v20_client, v20_agent, admin_headers, monkeypatch):
    gateway = FakeGateway(responses={
        "browser_task.heartbeat": {"ok": True},
        "browser_task.present": {"ok": True},
        "browser_task.close": {"closed": True},
        "browser_task.refresh_environment": {"refreshed": True},
    })
    _patch_gateway(monkeypatch, gateway)
    base = f"/api/agents/{v20_agent['id']}/browser-tasks/t-1"
    assert v20_client.post(f"{base}/heartbeat", headers=admin_headers).status_code == 200
    assert v20_client.post(f"{base}/present", headers=admin_headers).status_code == 200
    assert v20_client.post(f"{base}/close", headers=admin_headers).status_code == 400
    assert v20_client.post(
        f"{base}/close", json={"confirm": True}, headers=admin_headers
    ).status_code == 200
    assert v20_client.post(f"{base}/refresh-environment", headers=admin_headers).status_code == 400
    assert v20_client.post(
        f"{base}/refresh-environment", json={"confirm": True}, headers=admin_headers
    ).status_code == 200
    assert [call[0] for call in gateway.calls] == [
        "browser_task.heartbeat",
        "browser_task.present",
        "browser_task.close",
        "browser_task.refresh_environment",
    ]


def test_v20_browser_stop_maps_403_and_404(v20_client, v20_agent, admin_headers, monkeypatch):
    url = f"/api/agents/{v20_agent['id']}/browser-tasks/t-1/stop"
    _patch_gateway(monkeypatch, FakeGateway(responses={"browser_task.stop": gateway_failure(403)}))
    denied = v20_client.post(url, json={"confirm": True}, headers=admin_headers)
    assert denied.status_code == 403 and "403" in denied.json()["detail"]
    _patch_gateway(monkeypatch, FakeGateway(responses={"browser_task.stop": gateway_failure(404)}))
    missing = v20_client.post(url, json={"confirm": True}, headers=admin_headers)
    assert missing.status_code == 404 and "不存在" in missing.json()["detail"]


def test_v20_browser_viewer_rejects_non_object_body(v20_client, v20_agent, admin_headers):
    response = v20_client.patch(
        f"/api/agents/{v20_agent['id']}/browser-tasks/t-1/viewer",
        json=["not", "an", "object"],
        headers=admin_headers,
    )
    assert response.status_code == 422
