"""Tests for routing, validating and submitting meter readings."""
import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, call, patch

import pytest

from custom_components.nskes.api_client import NSKESAPIConnectionError
from custom_components.nskes.meter_submission import (
    EVENT_SEND_METER, MeterSubmission, async_register_meter_submission,
)


def make_coordinator():
    coordinator = MagicMock()
    coordinator.entry = SimpleNamespace(entry_id="entry", data={"username": "user", "password": "secret"})
    coordinator.data = {"accounts": {"a": {"contracts": {
        "c1": {"meters": {"s1": {}, "s2": {}}},
        "c2": {"meters": {"s3": {}}},
    }}}}
    coordinator.async_request_refresh = AsyncMock()
    return coordinator


def make_manager():
    hass = MagicMock()
    manager = MeterSubmission(hass)
    coordinator = make_coordinator()
    manager.coordinators["entry"] = coordinator
    return manager, coordinator, hass


def make_client():
    client = MagicMock()
    client.__aenter__ = AsyncMock(return_value=client)
    client.__aexit__ = AsyncMock(return_value=None)
    client.preflight = AsyncMock(return_value={"token": "t"})
    client.login = AsyncMock(return_value=True)
    client.get_meters_readings = AsyncMock(return_value=[{"serialNumber": "s1", "number": 1, "meterReading": 10}])
    client.post_meters_readings = AsyncMock()
    return client


@pytest.mark.parametrize("identifier,method,value", [
    ("account_id", "_handle_readings_for_account", "a"),
    ("contract_id", "_handle_readings_for_contract", "c1"),
])
def test_event_routes_and_refreshes(identifier, method, value):
    manager, coordinator, _ = make_manager()
    readings = [{"serial_number": "s1", "value": 12}]
    handler = AsyncMock()
    setattr(manager, method, handler)
    asyncio.run(manager.async_handle_event(SimpleNamespace(data={identifier: f" {value} ", "readings": readings})))
    handler.assert_awaited_once_with("entry", coordinator, value, readings)
    coordinator.async_request_refresh.assert_awaited_once()


@pytest.mark.parametrize("data", [
    {}, {"account_id": "a", "readings": []}, {"contract_id": "c1", "readings": "wrong"},
    {"account_id": "missing", "readings": [1]}, {"contract_id": "missing", "readings": [1]},
])
def test_invalid_event_does_not_submit_or_refresh(data):
    manager, coordinator, _ = make_manager()
    manager._handle_readings_for_account = AsyncMock()
    manager._handle_readings_for_contract = AsyncMock()
    asyncio.run(manager.async_handle_event(SimpleNamespace(data=data)))
    manager._handle_readings_for_account.assert_not_awaited()
    manager._handle_readings_for_contract.assert_not_awaited()
    coordinator.async_request_refresh.assert_not_awaited()


@pytest.mark.parametrize("identifier,value,method", [
    ("account_id", "a", "_handle_readings_for_account"),
    ("contract_id", "c1", "_handle_readings_for_contract"),
])
def test_multiple_owners_use_only_first(identifier, value, method):
    manager, first, _ = make_manager()
    second = make_coordinator()
    manager.coordinators["second"] = second
    handler = AsyncMock()
    setattr(manager, method, handler)
    asyncio.run(manager.async_handle_event(SimpleNamespace(data={identifier: value, "readings": [1]})))
    handler.assert_awaited_once_with("entry", first, value, [1])
    first.async_request_refresh.assert_awaited_once()
    second.async_request_refresh.assert_not_awaited()


def test_event_prefers_account_and_does_not_refresh_removed_coordinator():
    manager, coordinator, _ = make_manager()
    async def remove(*args):
        manager.coordinators.pop("entry")
    manager._handle_readings_for_account = AsyncMock(side_effect=remove)
    manager._handle_readings_for_contract = AsyncMock()
    asyncio.run(manager.async_handle_event(SimpleNamespace(data={"account_id": "a", "contract_id": "c1", "readings": [1]})))
    manager._handle_readings_for_account.assert_awaited_once()
    manager._handle_readings_for_contract.assert_not_awaited()
    coordinator.async_request_refresh.assert_not_awaited()


def test_refresh_failure_does_not_escape_event_handler():
    manager, coordinator, _ = make_manager()
    manager._handle_readings_for_account = AsyncMock()
    coordinator.async_request_refresh.side_effect = RuntimeError("refresh")
    asyncio.run(manager.async_handle_event(SimpleNamespace(data={"account_id": "a", "readings": [1]})))
    coordinator.async_request_refresh.assert_awaited_once()


def test_account_readings_are_distributed_by_meter():
    manager, coordinator, _ = make_manager()
    manager._handle_readings_for_contract = AsyncMock()
    readings = [{"serial_number": "s3", "value": 4}, {"serial_number": "s1", "value": 12},
                {"serial_number": "unknown", "value": 2}, {}, "bad"]
    asyncio.run(manager._handle_readings_for_account("entry", coordinator, "a", readings))
    assert manager._handle_readings_for_contract.await_args_list == [
        call("entry", coordinator, "c1", [readings[1]]),
        call("entry", coordinator, "c2", [readings[0]]),
    ]
    asyncio.run(manager._handle_readings_for_account("entry", coordinator, "missing", readings))
    assert manager._handle_readings_for_contract.await_count == 2


def test_prepare_payload_validates_and_preserves_valid_readings():
    manager, _, _ = make_manager()
    devices = [{"serialNumber": "s1", "number": 1, "meterReading": 10},
               {"serialNumber": "s2", "number": 2, "meterReading": 2}]
    readings = [{"serial_number": "s1", "value": "10"}, {"serial_number": "s2", "value": 3.5},
                {"serial_number": "s1", "value": 9}, {"serial_number": "unknown", "value": 1},
                {"serial_number": "s1", "value": "not a number"}, {"value": 1}, {}, "bad"]
    assert manager._prepare_payload("c1", readings, devices) == {
        "EnterMeterReadings[readings][1]": 10.0, "EnterMeterReadings[readings][2]": 3.5,
    }


def test_prepare_payload_duplicate_meter_uses_last_value():
    manager, _, _ = make_manager()
    devices = [{"serialNumber": "s1", "number": 1, "meterReading": 10}]
    readings = [{"serial_number": "s1", "value": 11}, {"serial_number": "s1", "value": 12}]
    assert manager._prepare_payload("c1", readings, devices) == {"EnterMeterReadings[readings][1]": 12.0}


def test_contract_submission_calculates_then_remembers():
    manager, coordinator, _ = make_manager()
    client = make_client()
    readings = [{"serial_number": "s1", "value": 12}]
    with patch("custom_components.nskes.meter_submission.NSKESAPIClient", return_value=client) as factory:
        asyncio.run(manager._handle_readings_for_contract("entry", coordinator, "c1", readings))
    factory.assert_called_once_with("user", "secret")
    client.get_meters_readings.assert_awaited_once_with("c1")
    payload = {"EnterMeterReadings[readings][1]": 12.0}
    assert client.post_meters_readings.await_args_list == [call("c1", payload, False), call("c1", payload, True)]
    client.__aexit__.assert_awaited_once()


def test_event_to_submission_routes_account_and_refreshes():
    manager, coordinator, _ = make_manager()
    client = make_client()
    event = SimpleNamespace(data={"account_id": "a", "readings": [{"serial_number": "s1", "value": 12}]})
    with patch("custom_components.nskes.meter_submission.NSKESAPIClient", return_value=client):
        asyncio.run(manager.async_handle_event(event))
    payload = {"EnterMeterReadings[readings][1]": 12.0}
    assert client.post_meters_readings.await_args_list == [call("c1", payload, False), call("c1", payload, True)]
    coordinator.async_request_refresh.assert_awaited_once()


def test_event_refreshes_even_if_calculation_fails():
    manager, coordinator, _ = make_manager()
    client = make_client()
    client.post_meters_readings.side_effect = NSKESAPIConnectionError("rejected")
    event = SimpleNamespace(data={"contract_id": "c1", "readings": [{"serial_number": "s1", "value": 12}]})
    with patch("custom_components.nskes.meter_submission.NSKESAPIClient", return_value=client):
        asyncio.run(manager.async_handle_event(event))
    assert client.post_meters_readings.await_count == 1
    coordinator.async_request_refresh.assert_awaited_once()


@pytest.mark.parametrize("failure", ["preflight", "login", "empty", "removed", "fetch", "calculate", "remember"])
def test_contract_submission_stops_on_failure(failure):
    manager, coordinator, _ = make_manager()
    client = make_client()
    if failure in ("preflight", "login"):
        getattr(client, failure).return_value = False
    elif failure == "empty":
        client.get_meters_readings.return_value = []
    elif failure == "removed":
        manager.coordinators.pop("entry")
    elif failure == "fetch":
        client.get_meters_readings.side_effect = NSKESAPIConnectionError("fetch")
    elif failure == "calculate":
        client.post_meters_readings.side_effect = NSKESAPIConnectionError("calculate")
    elif failure == "remember":
        client.post_meters_readings.side_effect = [None, NSKESAPIConnectionError("remember")]
    with patch("custom_components.nskes.meter_submission.NSKESAPIClient", return_value=client):
        asyncio.run(manager._handle_readings_for_contract("entry", coordinator, "c1", [{"serial_number": "s1", "value": 12}]))
    assert client.post_meters_readings.await_count == {"calculate": 1, "remember": 2}.get(failure, 0)
    if failure == "preflight":
        client.login.assert_not_awaited()
    client.__aexit__.assert_awaited_once()


def test_registration_shares_listener_and_unregisters_last_entry():
    hass = MagicMock()
    hass.data = {}
    first, second = make_coordinator(), make_coordinator()
    first.entry = MagicMock(entry_id="one")
    second.entry = MagicMock(entry_id="two")
    async_register_meter_submission(hass, first)
    async_register_meter_submission(hass, second)
    hass.bus.async_listen.assert_called_once()
    assert hass.bus.async_listen.call_args.args[0] == EVENT_SEND_METER
    manager = hass.bus.async_listen.call_args.args[1].__self__
    assert manager.coordinators == {"one": first, "two": second}
    first.entry.async_on_unload.call_args.args[0]()
    assert manager.coordinators == {"two": second}
    manager.unsubscribe.assert_not_called()
    second.entry.async_on_unload.call_args.args[0]()
    manager.unsubscribe.assert_called_once()
    assert hass.data == {}
