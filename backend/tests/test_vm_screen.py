"""Unit tests for Meta Muse VM live screen streaming and takeover routes."""

import contextlib

from app.services import vm_screen_service


class _FakeGateway:
    def __init__(self):
        self.calls: list[tuple[str, dict]] = []

    def call_json(self, method, path_params=None, body=None, query=None, timeout=None):
        self.calls.append((method, {"path_params": path_params, "body": body}))
        if method == "computer.context":
            return {"tasks": []}
        if method == "browser.lease":
            return {
                "browser_task_id": "task-vm-001",
                "control_owner": "user",
                "current_site": {"url": "https://example.com", "page_title": "Example"},
                "width": 1920,
                "height": 1080,
            }
        if method == "browser_task.get":
            return {"presented_task_id": "task-vm-001", "lease": {"control_owner": "user"}, "width": 1920, "height": 1080}
        if method == "browser_task.takeover":
            return {"lease": {"control_owner": "user"}}
        if method == "browser_task.release":
            return {"lease": {"control_owner": "agent"}}
        return {"ok": True}


def test_vm_screen_rejects_non_direct_agent(client, admin_headers, agent_factory):
    agent = agent_factory(transport="external_mcp")
    res = client.post(f"/api/agents/{agent['id']}/vm-screen/start", headers=admin_headers)
    assert res.status_code == 409


def test_vm_screen_lifecycle_and_takeover(client, admin_headers, agent_factory, monkeypatch):
    agent = agent_factory(transport="muse_direct", muse_cookie="hatch_sess=fake-cookie-123")
    fake_gw = _FakeGateway()

    @contextlib.contextmanager
    def _fake_session(_agent, **_kw):
        yield fake_gw

    monkeypatch.setattr(vm_screen_service, "_session", _fake_session)

    start = client.post(f"/api/agents/{agent['id']}/vm-screen/start", headers=admin_headers)
    assert start.status_code == 200, start.text
    data = start.json()["data"]
    assert data["active"] is True
    assert data["task_id"] == "task-vm-001"
    assert data["control_owner"] == "user"
    assert "/novnc/vnc.html?" in data["vnc_url"]
    assert f"api/vm-screen/ws/{data['session_token']}" in data["vnc_url"]

    clip = client.post(
        f"/api/agents/{agent['id']}/vm-screen/clipboard",
        json={"text": "你好 Muse"},
        headers=admin_headers,
    )
    assert clip.status_code == 200
    assert clip.json()["data"]["ok"] is True

    rel = client.post(
        f"/api/agents/{agent['id']}/vm-screen/release",
        json={"close_browser": False},
        headers=admin_headers,
    )
    assert rel.status_code == 200
    assert rel.json()["data"]["control_owner"] == "agent"

    tk = client.post(f"/api/agents/{agent['id']}/vm-screen/takeover", json={"confirm": True}, headers=admin_headers)
    assert tk.status_code == 200
    assert tk.json()["data"]["control_owner"] == "user"

    close_res = client.post(
        f"/api/agents/{agent['id']}/vm-screen/release",
        json={"close_browser": True},
        headers=admin_headers,
    )
    assert close_res.status_code == 200
    assert close_res.json()["data"]["active"] is False
