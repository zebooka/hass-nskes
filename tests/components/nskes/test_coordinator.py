"""Tests for processing accounts and coordinator failures."""
import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import UpdateFailed

from custom_components.nskes.api_client import NSKESAPIAuthError, NSKESAPIConnectionError
from custom_components.nskes.coordinator import NSKESDataUpdateCoordinator, SCAN_INTERVAL


def make_client(accounts=None):
    client = MagicMock()
    client.__aenter__ = AsyncMock(return_value=client)
    client.__aexit__ = AsyncMock(return_value=None)
    client.preflight = AsyncMock(return_value={"token": "value"})
    client.login = AsyncMock(return_value=True)
    client.get_debts_accounts = AsyncMock(return_value=accounts if accounts is not None else {"items": []})
    return client


def test_coordinator_initialization_configures_refresh_interval():
    hass, entry = MagicMock(), MagicMock()
    with patch("homeassistant.helpers.update_coordinator.DataUpdateCoordinator.__init__", return_value=None) as parent:
        coordinator = NSKESDataUpdateCoordinator(hass, entry)
    assert coordinator.entry is entry
    assert parent.call_args.args[0] is hass
    assert parent.call_args.kwargs["config_entry"] is entry
    assert parent.call_args.kwargs["name"] == "nskes"
    assert parent.call_args.kwargs["update_interval"] == SCAN_INTERVAL


def update(client):
    coordinator = SimpleNamespace(
        entry=SimpleNamespace(data={"username": "user", "password": "secret"}),
        _parse_date=lambda value: NSKESDataUpdateCoordinator._parse_date(None, value),
    )
    with patch("custom_components.nskes.coordinator.NSKESAPIClient", return_value=client) as factory:
        result = asyncio.run(NSKESDataUpdateCoordinator._async_update_data(coordinator))
    factory.assert_called_once_with("user", "secret")
    return result


def test_accounts_and_contracts_are_transformed_independently():
    accounts = {"items": [{"id": "1", "address": "Street", "status": 3, "contracts": [
        {"id": "10", "company": "Supplier", "debtAmount": 42, "meterDevices": [{
            "serialNumber": "abc", "meterReading": 100, "dateMeterReading": "02.11.2026",
            "dateStateVerification": "26.06.2039", "stateStatus": "working", "extra": "preserved",
        }]},
        {"id": "11", "meterDevices": []},
    ]}]}
    client = make_client(accounts)
    result = update(client)["accounts"]
    assert set(result) == {"1"}
    account = result["1"]
    assert (account["id"], account["address"], account["status"]) == ("1", "Street", 3)
    assert set(account["contracts"]) == {"10", "11"}
    contract = account["contracts"]["10"]
    assert (contract["id"], contract["company"], contract["debt_amount"]) == ("10", "Supplier", 42)
    meter = contract["meters"]["abc"]
    assert meter["serial_number"] == "abc"
    assert meter["meter_reading"] == 100
    assert meter["state_status"] == "working"
    assert meter["date_meter_reading"] == "2026-11-02"
    assert meter["date_state_verification"] == "2039-06-26"
    assert "extra" not in meter
    assert "serialNumber" not in meter
    assert account["contracts"]["11"]["meters"] == {}
    client.__aexit__.assert_awaited_once()


def test_empty_accounts():
    assert update(make_client()) == {"accounts": {}}


@pytest.mark.parametrize("method,value,error", [
    ("preflight", None, UpdateFailed),
    ("login", False, ConfigEntryAuthFailed),
    ("login", NSKESAPIConnectionError("offline"), UpdateFailed),
    ("get_debts_accounts", NSKESAPIAuthError("expired"), ConfigEntryAuthFailed),
    ("get_debts_accounts", NSKESAPIConnectionError("offline"), UpdateFailed),
    ("get_debts_accounts", None, UpdateFailed),
])
def test_update_failures(method, value, error):
    client = make_client()
    mock = getattr(client, method)
    if isinstance(value, Exception):
        mock.side_effect = value
    else:
        mock.return_value = value
    with pytest.raises(error):
        update(client)
    client.__aexit__.assert_awaited_once()


@pytest.mark.parametrize("value,expected", [("02.11.2026", "2026-11-02"), (" 02.11.2026 ", "2026-11-02"), ("", None), (None, None), ("bad", None)])
def test_parse_dates(value, expected):
    assert NSKESDataUpdateCoordinator._parse_date(None, value) == expected
