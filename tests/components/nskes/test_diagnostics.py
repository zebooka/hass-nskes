"""Tests for diagnostics redaction."""
import asyncio
from types import SimpleNamespace

from custom_components.nskes.diagnostics import async_get_config_entry_diagnostics


def test_diagnostics_redacts_credentials_and_session_tokens_recursively():
    entry = SimpleNamespace(
        data={"username": "user", "password": "password", "advanced-lk": "cookie", "_csrf-lk": "token", "other": "safe"},
        options={"nested": {"password": "nested-secret", "enabled": True}},
        version=1,
    )
    result = asyncio.run(async_get_config_entry_diagnostics(None, entry))["entry"]
    assert result["data"] == {"username": "**REDACTED**", "password": "**REDACTED**", "advanced-lk": "**REDACTED**", "_csrf-lk": "**REDACTED**", "other": "safe"}
    assert result["options"] == {"nested": {"password": "**REDACTED**", "enabled": True}}
    assert result["version"] == 1
    assert entry.data["password"] == "password"
