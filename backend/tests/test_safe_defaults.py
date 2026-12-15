import asyncio
import logging

import pytest
from pydantic import ValidationError

from app.core.audit import SensitiveLogFilter
from app.core.config import Settings, settings
from app.core.exceptions import ForbiddenError
from app.core.security import decrypt_secret, encrypt_secret
from app.main import create_app
from app.services import notification_service, secret_service


def test_secure_defaults(monkeypatch):
    for feature in settings.features():
        monkeypatch.delenv(f"ENABLE_{feature.upper()}", raising=False)
    config = Settings(_env_file=None)
    assert not any(config.features().values())
    monkeypatch.setattr(settings, "enable_external_mcp", False)
    assert not any(route.path == "/mcp" for route in create_app().routes)


def test_production_config(monkeypatch):
    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.setenv("JWT_SECRET", "a1b2c3d4e5f6g7h8" * 3)
    monkeypatch.setenv("DATA_ENCRYPTION_SECRET", "1ab2cd3ef4gh5ij6" * 3)
    monkeypatch.setenv("CORS_ORIGINS", "http://localhost:8910")
    config = Settings(_env_file=None)
    for changes in ({"data_encryption_secret": config.jwt_secret}, {"admin_password": "too-short"},
                    {"cors_origins": "*"}, {"jwt_secret": "x" * 48}, {"data_encryption_secret": ""}):
        with pytest.raises(ValidationError) as error:
            Settings(_env_file=None, **changes)
        assert config.jwt_secret not in str(error.value)


def test_data_key_independent_of_jwt(monkeypatch):
    monkeypatch.setattr(settings, "data_encryption_secret", "test-independent-key")
    sealed = encrypt_secret("test-only")
    monkeypatch.setattr(settings, "jwt_secret", "test-replacement-signing-key")
    assert decrypt_secret(sealed) == "test-only"


def test_disabled_features(client, admin_headers, monkeypatch):
    for feature in settings.features():
        monkeypatch.setattr(settings, f"enable_{feature}", False)
    result = client.get("/api/auth/me", headers=admin_headers).json()["data"]
    assert not any(result["features"].values())
    base = {"handle": "safe-test", "display_name": "Safe Test"}
    for extra in ({"transport": "external_mcp"}, {"transport": "muse_direct", "approval_policy": "yolo"}):
        assert client.post("/api/agents", headers=admin_headers, json={**base, **extra}).status_code == 403
    with pytest.raises(ForbiddenError):
        secret_service.create_dispatch(None, None, None)
    assert client.post("/api/settings/test-webhook", headers=admin_headers).status_code == 403
    assert not asyncio.run(notification_service._post_webhook({"webhook_url": "https://example.invalid"}, "test", "", ""))


@pytest.mark.parametrize("route", ["vm-screen", "browser-tasks/demo"])
def test_takeover_confirmation(client, admin_headers, route, caplog):
    url = f"/api/agents/1/{route}/takeover"
    with caplog.at_level(logging.INFO, logger="muse.audit"):
        assert client.post(url, headers=admin_headers).status_code == 422
        assert client.post(url, headers=admin_headers, json={"confirm": False}).status_code == 403
    assert "status=403" in caplog.text
    assert admin_headers["Authorization"] not in caplog.text


@pytest.mark.parametrize("message", ["Bearer hidden", "Cookie: hidden", "password=hidden", "https://example.org/hidden"])
def test_production_log_filter(message):
    record = logging.LogRecord("muse", logging.INFO, "", 1, "%s", (message,), None)
    assert SensitiveLogFilter().filter(record)
    assert "hidden" not in record.getMessage()
