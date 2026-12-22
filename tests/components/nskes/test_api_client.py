"""Tests for login and accounts retrieval."""
import asyncio
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
from urllib.parse import parse_qs

import aiohttp
import pytest
from yarl import URL

from custom_components.nskes.api_client import (
    NSKESAPIAuthError,
    NSKESAPIClient,
    NSKESAPIConnectionError,
)
from custom_components.nskes.coordinator import NSKESDataUpdateCoordinator
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import UpdateFailed


def response(status=200, path="/debts/get-accounts/", data=None, text=""):
    """Create an aiohttp response and its async context manager."""
    result = MagicMock(status=status, url=URL(f"https://narod.nskes.ru{path}"))
    result.json = AsyncMock(return_value=data)
    result.text = AsyncMock(return_value=text)
    context = MagicMock()
    context.__aenter__ = AsyncMock(return_value=result)
    context.__aexit__ = AsyncMock(return_value=None)
    return context


def test_session_lifecycle_and_missing_session():
    async def run():
        client = NSKESAPIClient("user", "password")
        with pytest.raises(RuntimeError, match="async context manager"):
            _ = client._session
        async with client as active:
            assert active is client
            session = client._session
            assert not session.closed
        assert session.closed
        assert client.session is None
        await client.__aexit__(None, None, None)
    asyncio.run(run())


@pytest.mark.parametrize("status,html,expected", [
    (200, '<html><head><meta name="csrf-token" content="token"></head><body><form class="auth-form"><input name="_csrf-lk" value="other"></form></body></html>', {"_csrf-lk": "token"}),
    (200, '<html><head></head><body><form class="auth-form"><input name="_csrf-lk" value="token"></form></body></html>', None),
    (200, '<html><head><meta name="csrf-token" content=""></head></html>', None),
    (500, '', None),
])
def test_preflight_checks_status_and_extracts_token(status, html, expected):
    client = NSKESAPIClient("user", "password")
    client.session = MagicMock()
    client.session.get.return_value = response(status=status, path="/login/", text=html)
    assert asyncio.run(client.preflight()) == expected
    assert client.csrf_token == ("token" if expected else None)


@pytest.mark.parametrize("error", [aiohttp.ClientConnectionError("offline"), ValueError("unexpected")])
def test_preflight_connection_or_unexpected_error_returns_none(error):
    client = NSKESAPIClient("user", "password")
    client.session = MagicMock()
    client.session.get.side_effect = error
    assert asyncio.run(client.preflight()) is None


def test_login_requires_preflight():
    client = NSKESAPIClient("user", "password")
    with pytest.raises(NSKESAPIConnectionError, match="Preflight"):
        asyncio.run(client.login())


def test_login_wraps_connection_failure():
    client = NSKESAPIClient("user", "password")
    client.csrf_token = "token"
    client.session = MagicMock()
    client.session.post.side_effect = aiohttp.ClientConnectionError("offline")
    with pytest.raises(NSKESAPIConnectionError, match="during login"):
        asyncio.run(client.login())


def test_accounts_wraps_unexpected_errors():
    client = NSKESAPIClient("user", "password")
    client.session = MagicMock()
    client.session.get.side_effect = ValueError("invalid")
    with pytest.raises(NSKESAPIConnectionError, match="Failed to fetch accounts"):
        asyncio.run(client.get_debts_accounts())


def test_get_meter_readings_request_and_result():
    client = NSKESAPIClient("user", "password")
    client.session = MagicMock()
    devices = [{"serialNumber": "123"}]
    client.session.get.return_value = response(path="/debts/enter-meter-readings/", data={"devices": devices})
    assert asyncio.run(client.get_meters_readings("c1")) == devices
    args, kwargs = client.session.get.call_args
    assert args[0] == "https://narod.nskes.ru/debts/enter-meter-readings/"
    assert kwargs["params"] == {"contractId": "c1", "asJson": 1}
    assert kwargs["headers"]["X-Requested-With"] == "XMLHttpRequest"
    assert "application/json" in kwargs["headers"]["Accept"]


@pytest.mark.parametrize("status,path,data,error", [
    (401, "/debts/enter-meter-readings/", None, NSKESAPIAuthError),
    (403, "/debts/enter-meter-readings/", None, NSKESAPIAuthError),
    (200, "/login/", None, NSKESAPIAuthError),
    (500, "/debts/enter-meter-readings/", None, NSKESAPIConnectionError),
    (200, "/debts/enter-meter-readings/", {}, NSKESAPIConnectionError),
    (200, "/debts/enter-meter-readings/", {"devices": {}}, NSKESAPIConnectionError),
    (200, "/debts/enter-meter-readings/", [], NSKESAPIConnectionError),
])
def test_get_meter_readings_rejects_errors_and_invalid_data(status, path, data, error):
    client = NSKESAPIClient("user", "password")
    client.session = MagicMock()
    client.session.get.return_value = response(status=status, path=path, data=data)
    with pytest.raises(error):
        asyncio.run(client.get_meters_readings("c1"))


def test_get_meter_readings_wraps_unexpected_failure():
    client = NSKESAPIClient("user", "password")
    client.session = MagicMock()
    client.session.get.side_effect = ValueError("bad response")
    with pytest.raises(NSKESAPIConnectionError, match="Failed to fetch meters readings"):
        asyncio.run(client.get_meters_readings("c1"))


def test_post_meter_readings_invalid_json_currently_propagates_decode_error():
    client = NSKESAPIClient("user", "password")
    client.csrf_token = "token"
    client.session = MagicMock()
    context = response()
    context.__aenter__.return_value.json.side_effect = json.JSONDecodeError("invalid", "x", 0)
    client.session.post.return_value = context
    with pytest.raises(json.JSONDecodeError):
        asyncio.run(client.post_meters_readings("c1", {}, False))


def test_post_meter_readings_non_object_json_currently_raises_attribute_error():
    client = NSKESAPIClient("user", "password")
    client.csrf_token = "token"
    client.session = MagicMock()
    client.session.post.return_value = response(data=[])
    with pytest.raises(AttributeError):
        asyncio.run(client.post_meters_readings("c1", {}, False))


@pytest.mark.parametrize("value,expected", [("01.02.2026", "2026-02-01"), ("", None), ("invalid", None), (None, None)])
def test_client_parse_date(value, expected):
    assert NSKESAPIClient("user", "password")._parse_date(value) == expected


def test_accounts_request_uses_ajax_and_returns_json():
    client = NSKESAPIClient("test@example.com", "password")
    client.session = MagicMock()
    data = {"items": [], "maximumAccountsCount": 5}
    client.session.get.return_value = response(data=data)

    assert asyncio.run(client.get_debts_accounts()) == data
    args, kwargs = client.session.get.call_args
    assert args[0] == "https://narod.nskes.ru/debts/get-accounts/"
    assert kwargs["headers"]["X-Requested-With"] == "XMLHttpRequest"
    assert "application/json" in kwargs["headers"]["Accept"]


@pytest.mark.parametrize("status,path", [(401, "/debts/get-accounts/"), (403, "/debts/get-accounts/"), (200, "/login/")])
def test_accounts_request_detects_lost_session(status, path):
    client = NSKESAPIClient("test@example.com", "password")
    client.session = MagicMock()
    client.session.get.return_value = response(status=status, path=path)

    with pytest.raises(NSKESAPIAuthError):
        asyncio.run(client.get_debts_accounts())


@pytest.mark.parametrize("status,data", [(400, None), (200, {"error": "unexpected"}), (200, [])])
def test_accounts_request_rejects_error_or_invalid_json_shape(status, data):
    client = NSKESAPIClient("test@example.com", "password")
    client.session = MagicMock()
    client.session.get.return_value = response(status=status, data=data)

    with pytest.raises(NSKESAPIConnectionError):
        asyncio.run(client.get_debts_accounts())


@pytest.mark.parametrize("username,login_type", [("test@example.com", "email"), ("+71234567890", "phone")])
def test_login_accepts_response_without_fetching_accounts(username, login_type):
    client = NSKESAPIClient(username, "password")
    client.csrf_token = "token"
    client.session = MagicMock()
    client.session.post.return_value = response(path="/", text='<html><head><meta name="csrf-token" content="new-token"></head><body>response</body></html>')
    client.get_debts_accounts = AsyncMock()

    assert asyncio.run(client.login()) is True
    assert client.csrf_token == "new-token"
    client.get_debts_accounts.assert_not_awaited()
    client.session.get.assert_not_called()
    args, kwargs = client.session.post.call_args
    assert args[0] == "https://narod.nskes.ru/login/"
    assert parse_qs(kwargs["data"]) == {
        "_csrf-lk": ["token"], "type_login": [login_type],
        "Login[login]": [username], "Login[password]": ["password"],
    }


def test_login_raises_on_http_error_without_fetching_accounts():
    client = NSKESAPIClient("test@example.com", "password")
    client.csrf_token = "token"
    client.session = MagicMock()
    client.session.post.return_value = response(status=500, path="/login/")
    client.get_debts_accounts = AsyncMock()

    with pytest.raises(NSKESAPIConnectionError, match="HTTP status 500"):
        asyncio.run(client.login())
    client.get_debts_accounts.assert_not_awaited()


def test_login_form_is_rejected_without_accounts_request():
    client = NSKESAPIClient("test@example.com", "password")
    client.csrf_token = "token"
    client.session = MagicMock()
    client.session.post.return_value = response(path="/login/", text='<form class="auth-form"></form>')
    client.get_debts_accounts = AsyncMock()

    assert asyncio.run(client.login()) is False
    assert client.csrf_token == "token"
    client.get_debts_accounts.assert_not_awaited()


@pytest.mark.parametrize("html", ["<html><head></head></html>", '<html><head><meta name="csrf-token" content=""></head></html>'])
def test_login_rejects_missing_post_login_csrf_token(html):
    client = NSKESAPIClient("user", "password")
    client.csrf_token = "old-token"
    client.session = MagicMock()
    client.session.post.return_value = response(path="/", text=html)
    with pytest.raises(NSKESAPIConnectionError, match="CSRF token not found in login response"):
        asyncio.run(client.login())
    assert client.csrf_token is None


def test_post_uses_csrf_token_refreshed_after_login():
    client = NSKESAPIClient("user", "password")
    client.session = MagicMock()
    client.session.get.return_value = response(path="/login/", text='<html><head><meta name="csrf-token" content="before-login"></head></html>')
    client.session.post.side_effect = [
        response(path="/", text='<html><head><meta name="csrf-token" content="after-login"></head></html>'),
        response(data={"devices": []}),
    ]
    assert asyncio.run(client.preflight()) == {"_csrf-lk": "before-login"}
    assert asyncio.run(client.login()) is True
    assert parse_qs(client.session.post.call_args_list[0].kwargs["data"])["_csrf-lk"] == ["before-login"]
    asyncio.run(client.post_meters_readings("contract", {}, False))
    assert client.session.post.call_args_list[1].kwargs["headers"]["X-Csrf-Token"] == "after-login"


@pytest.mark.parametrize("csrf_token", [None, ""])
@pytest.mark.parametrize("remember", [False, True])
def test_post_without_csrf_token_requires_preflight(csrf_token, remember):
    client = NSKESAPIClient("user", "password")
    client.csrf_token = csrf_token
    client.session = MagicMock()
    with pytest.raises(NSKESAPIConnectionError, match="Preflight must be called before meter submission"):
        asyncio.run(client.post_meters_readings("contract", {}, remember))
    client.session.post.assert_not_called()


@pytest.mark.parametrize("remember,flag,other_flag", [
    (False, "calculate", "remember"),
    (True, "remember", "calculate"),
])
def test_post_meter_readings_sends_multipart_form(remember, flag, other_flag):
    client = NSKESAPIClient("test@example.com", "password")
    client.csrf_token = "csrf-token"
    client.session = MagicMock()
    client.session.post.return_value = response(data={"devices": []})
    payload = {"EnterMeterReadings[readings][1]": 60650.5, "other": ["a", "b"]}

    assert asyncio.run(client.post_meters_readings("contract 1", payload, remember)) is None

    args, kwargs = client.session.post.call_args
    assert args[0] == "https://narod.nskes.ru/debts/enter-meter-readings/"
    assert kwargs["params"] == {"contractId": "contract 1"}
    assert kwargs["headers"] == {
        "X-Csrf-Token": "csrf-token",
        "X-Requested-With": "XMLHttpRequest",
        "Accept": "application/json, text/javascript, */*; q=0.01",
    }
    assert kwargs["allow_redirects"] is True
    form = kwargs["data"]
    assert isinstance(form, aiohttp.MultipartWriter)
    assert form.headers["Content-Type"].startswith("multipart/form-data; boundary=")
    writer = SimpleNamespace(write=AsyncMock())
    asyncio.run(form.write(writer))
    body = b"".join(call.args[0] for call in writer.write.await_args_list)
    boundary = form.boundary.encode()
    parts = body.split(b"--" + boundary)[1:-1]
    assert len(parts) == 4
    for part in parts:
        headers, _ = part.lstrip(b"\r\n").split(b"\r\n\r\n", 1)
        assert headers.startswith(b"Content-Disposition: form-data; name=")
        assert len(headers.split(b"\r\n")) == 1
    assert b'name="EnterMeterReadings[readings][1]"' in body
    assert b"\r\n\r\n60650.5\r\n" in body
    assert body.count(b'name="other"') == 2
    assert f'name="{flag}"'.encode() in body
    assert b"\r\n\r\n1\r\n" in body
    assert f'name="{other_flag}"'.encode() not in body
    assert payload == {"EnterMeterReadings[readings][1]": 60650.5, "other": ["a", "b"]}


def test_post_meter_readings_rejects_http_error_before_reading_json():
    client = NSKESAPIClient("test@example.com", "password")
    client.csrf_token = "token"
    client.session = MagicMock()
    context = response(status=500, data={"Error": True, "ErrorText": "server error"})
    client.session.post.return_value = context

    with pytest.raises(NSKESAPIConnectionError, match="HTTP status 500"):
        asyncio.run(client.post_meters_readings("1", {}, False))
    context.__aenter__.return_value.json.assert_not_awaited()


@pytest.mark.parametrize("remember", [False, True])
def test_post_meter_readings_propagates_api_error(remember):
    client = NSKESAPIClient("test@example.com", "password")
    client.csrf_token = "token"
    client.session = MagicMock()
    client.session.post.return_value = response(data={"Error": True, "ErrorText": "Invalid reading"})

    with pytest.raises(NSKESAPIConnectionError, match="^Invalid reading$"):
        asyncio.run(client.post_meters_readings("1", {}, remember))


def test_post_meter_readings_wraps_connection_errors():
    client = NSKESAPIClient("test@example.com", "password")
    client.csrf_token = "token"
    client.session = MagicMock()
    client.session.post.side_effect = aiohttp.ClientConnectionError("offline")

    with pytest.raises(NSKESAPIConnectionError, match="Failed to connect to NSKES during meter submission"):
        asyncio.run(client.post_meters_readings("1", {}, False))


@pytest.mark.parametrize("error,expected", [
    (NSKESAPIConnectionError("HTTP 400"), UpdateFailed),
    (NSKESAPIAuthError("session expired"), ConfigEntryAuthFailed),
])
def test_coordinator_translates_accounts_errors(error, expected):
    mock_client = MagicMock()
    mock_client.__aenter__ = AsyncMock(return_value=mock_client)
    mock_client.__aexit__ = AsyncMock(return_value=None)
    mock_client.preflight = AsyncMock(return_value={"token": "value"})
    mock_client.login = AsyncMock(return_value=True)
    mock_client.get_debts_accounts = AsyncMock(side_effect=error)
    coordinator = SimpleNamespace(entry=SimpleNamespace(data={"username": "user", "password": "password"}))

    with patch("custom_components.nskes.coordinator.NSKESAPIClient", return_value=mock_client):
        with pytest.raises(expected):
            asyncio.run(NSKESDataUpdateCoordinator._async_update_data(coordinator))
