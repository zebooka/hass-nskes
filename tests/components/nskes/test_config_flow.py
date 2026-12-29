"""Tests for the NSKES configuration flow."""
import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from custom_components.nskes.api_client import NSKESAPIConnectionError
from custom_components.nskes.config_flow import (
    AccountParseError, CannotConnect, ConfigFlow, InvalidAuth, _require_options_data,
    _select, validate_input,
)


def make_client(preflight=True, login=True):
    client = MagicMock()
    client.__aenter__ = AsyncMock(return_value=client)
    client.__aexit__ = AsyncMock(return_value=None)
    client.preflight = AsyncMock(return_value=preflight)
    client.login = AsyncMock(return_value=login)
    return client


def test_validate_input_normalizes_username_and_closes_session():
    client = make_client()
    with patch("custom_components.nskes.config_flow.NSKESAPIClient", return_value=client) as factory:
        result = asyncio.run(validate_input(None, {"username": "  User@example.com ", "password": "secret"}))
    factory.assert_called_once_with("User@example.com", "secret")
    assert result == {"title": "User@example.com", "username": "User@example.com"}
    client.__aexit__.assert_awaited_once()


@pytest.mark.parametrize("username,password", [("", "secret"), (" ", "secret"), ("user", " ")])
def test_empty_credentials_rejected(username, password):
    with patch("custom_components.nskes.config_flow.NSKESAPIClient") as factory:
        with pytest.raises(InvalidAuth):
            asyncio.run(validate_input(None, {"username": username, "password": password}))
    factory.assert_not_called()


@pytest.mark.parametrize("preflight,login,error", [
    (False, True, CannotConnect),
    (True, False, InvalidAuth),
])
def test_validate_failed_authentication(preflight, login, error):
    client = make_client(preflight, login)
    with patch("custom_components.nskes.config_flow.NSKESAPIClient", return_value=client):
        with pytest.raises(error):
            asyncio.run(validate_input(None, {"username": "user", "password": "secret"}))
    client.__aexit__.assert_awaited_once()
    if not preflight:
        client.login.assert_not_awaited()


def test_validate_connection_error():
    client = make_client()
    client.login.side_effect = NSKESAPIConnectionError("unavailable")
    with patch("custom_components.nskes.config_flow.NSKESAPIClient", return_value=client):
        with pytest.raises(CannotConnect):
            asyncio.run(validate_input(None, {"username": "user", "password": "secret"}))


def flow():
    result = ConfigFlow()
    result.hass = MagicMock()
    result.context = {}
    return result


def test_user_step_shows_form():
    result = asyncio.run(flow().async_step_user())
    assert result["type"] == "form"
    assert result["step_id"] == "user"
    assert result["data_schema"]({"username": "user", "password": "secret"}) == {"username": "user", "password": "secret"}


@pytest.mark.parametrize("error,key", [(CannotConnect(), "cannot_connect"), (InvalidAuth(), "invalid_auth"), (ValueError(), "unknown")])
def test_user_step_displays_validation_errors(error, key):
    instance = flow()
    with patch("custom_components.nskes.config_flow.validate_input", new=AsyncMock(side_effect=error)):
        result = asyncio.run(instance.async_step_user({"username": "user", "password": "secret"}))
    assert result["errors"] == {"base": key}


def test_user_step_creates_entry_with_normalized_unique_id():
    instance = flow()
    instance.async_set_unique_id = AsyncMock()
    instance._abort_if_unique_id_configured = MagicMock()
    info = {"username": "User@Example.com"}
    with patch("custom_components.nskes.config_flow.validate_input", new=AsyncMock(return_value=info)):
        result = asyncio.run(instance.async_step_user({"username": " User@Example.com ", "password": "secret"}))
    instance.async_set_unique_id.assert_awaited_once_with("user@example.com")
    instance._abort_if_unique_id_configured.assert_called_once()
    assert result["type"] == "create_entry"
    assert result["title"] == "User@Example.com"
    assert result["data"] == {"username": "User@Example.com", "password": "secret"}


def test_reauth_updates_existing_entry():
    instance = flow()
    entry = SimpleNamespace(entry_id="entry")
    instance._get_reauth_entry = MagicMock(return_value=entry)
    instance.async_update_reload_and_abort = MagicMock(return_value={"type": "abort", "reason": "reauth_successful"})
    with patch("custom_components.nskes.config_flow.validate_input", new=AsyncMock(return_value={"username": "user"})):
        result = asyncio.run(instance.async_step_reauth_confirm({"username": "user", "password": "new"}))
    instance.async_update_reload_and_abort.assert_called_once_with(
        entry, data={"username": "user", "password": "new"}, title="user", reason="reauth_successful"
    )
    assert result["reason"] == "reauth_successful"


def test_reauth_schedules_one_reload():
    instance = flow()
    entry = SimpleNamespace(entry_id="entry")
    instance._get_reauth_entry = MagicMock(return_value=entry)
    with patch("custom_components.nskes.config_flow.validate_input", new=AsyncMock(return_value={"username": "user"})):
        result = asyncio.run(instance.async_step_reauth_confirm({"username": "user", "password": "new"}))
    instance.hass.config_entries.async_update_entry.assert_called_once()
    instance.hass.config_entries.async_schedule_reload.assert_called_once_with("entry")
    instance.hass.config_entries.async_reload.assert_not_called()
    assert result["reason"] == "reauth_successful"


def test_reconfigure_rejects_other_entry_with_same_username():
    instance = flow()
    instance._get_reconfigure_entry = MagicMock(return_value=SimpleNamespace(entry_id="one", data={}))
    instance.hass.config_entries.async_entries.return_value = [SimpleNamespace(entry_id="two", unique_id="user", data={})]
    with patch("custom_components.nskes.config_flow.validate_input", new=AsyncMock(return_value={"username": "User"})):
        result = asyncio.run(instance.async_step_reconfigure({"username": "User", "password": "secret"}))
    assert result["errors"] == {"base": "already_configured"}


def test_reconfigure_updates_existing_entry():
    instance = flow()
    entry = SimpleNamespace(entry_id="one", data={"username": "old"})
    instance._get_reconfigure_entry = MagicMock(return_value=entry)
    instance.hass.config_entries.async_entries.return_value = [entry]
    instance.async_update_reload_and_abort = MagicMock(return_value={"type": "abort", "reason": "reconfigure_successful"})
    with patch("custom_components.nskes.config_flow.validate_input", new=AsyncMock(return_value={"username": "NewUser"})):
        result = asyncio.run(instance.async_step_reconfigure({"username": "NewUser", "password": "new"}))
    instance.async_update_reload_and_abort.assert_called_once_with(
        entry, unique_id="newuser", title="NewUser", data={"username": "NewUser", "password": "new"}
    )
    assert result["reason"] == "reconfigure_successful"


def test_reconfigure_schedules_one_reload():
    instance = flow()
    instance.context["source"] = "reconfigure"
    entry = SimpleNamespace(entry_id="one", data={"username": "old"})
    instance._get_reconfigure_entry = MagicMock(return_value=entry)
    instance.hass.config_entries.async_entries.return_value = [entry]
    with patch("custom_components.nskes.config_flow.validate_input", new=AsyncMock(return_value={"username": "NewUser"})):
        result = asyncio.run(instance.async_step_reconfigure({"username": "NewUser", "password": "new"}))
    instance.hass.config_entries.async_update_entry.assert_called_once()
    instance.hass.config_entries.async_schedule_reload.assert_called_once_with("one")
    instance.hass.config_entries.async_reload.assert_not_called()
    assert result["reason"] == "reconfigure_successful"


def test_reauth_initial_step_shows_form_with_title():
    instance = flow()
    instance._get_reauth_entry = MagicMock(return_value=SimpleNamespace(title="My account"))
    result = asyncio.run(instance.async_step_reauth({}))
    assert instance.context["title_placeholders"] == {"name": "My account"}
    assert result["step_id"] == "reauth_confirm"


@pytest.mark.parametrize("error,key", [(CannotConnect(), "cannot_connect"), (InvalidAuth(), "invalid_auth"),
                                        (AccountParseError(), "account_parse_error"), (ValueError(), "unknown")])
def test_reconfigure_validation_errors(error, key):
    instance = flow()
    instance._get_reconfigure_entry = MagicMock(return_value=SimpleNamespace(entry_id="one", data={}))
    with patch("custom_components.nskes.config_flow.validate_input", new=AsyncMock(side_effect=error)):
        result = asyncio.run(instance.async_step_reconfigure({"username": "user", "password": "secret"}))
    assert result["errors"] == {"base": key}


def test_user_account_parse_error():
    instance = flow()
    with patch("custom_components.nskes.config_flow.validate_input", new=AsyncMock(side_effect=AccountParseError())):
        result = asyncio.run(instance.async_step_user({"username": "user", "password": "secret"}))
    assert result["errors"] == {"base": "account_parse_error"}


@pytest.mark.parametrize("runtime,expected", [(None, "not_ready"), (SimpleNamespace(data=None), "not_ready"),
                                               (SimpleNamespace(data={}), "ready")])
def test_options_guard(runtime, expected):
    instance = SimpleNamespace(config_entry=SimpleNamespace(runtime_data=runtime),
                               async_abort=lambda reason: reason)
    @_require_options_data
    async def step(self):
        return "ready"
    assert asyncio.run(step(instance)) == expected


def test_select_config():
    selector = _select(("one", "two"), "choice")
    assert selector.config["options"] == ["one", "two"]
    assert selector.config["translation_key"] == "choice"
