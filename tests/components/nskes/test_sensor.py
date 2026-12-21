"""Tests for meter and company sensor behaviour."""
import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.const import UnitOfEnergy

from custom_components.nskes.sensor import NSKESCompanySensor, NSKESMeterSensor, async_setup_entry


def make_coordinator():
    meter = {"serial_number": "123", "meter_reading": 1234, "state_status": "working", "phase": 1, "unit": "кВт*ч", "can_enter_meter_readings": True}
    contract = {"id": "2", "company": "Supplier", "meters": {"123": meter}}
    account = {"id": "1", "address": "Street", "status": 3, "contracts": {"2": contract}}
    coordinator = MagicMock()
    coordinator.entry = SimpleNamespace(entry_id="entry")
    coordinator.data = {"accounts": {"1": account}}
    return coordinator, meter, account


def test_meter_sensor_values_and_live_updates():
    coordinator, meter, account = make_coordinator()
    sensor = NSKESMeterSensor(coordinator, meter, "1", "2")
    assert sensor.unique_id == "entry_account_1_2_meter_123"
    assert sensor.native_value == 1234
    assert sensor.native_unit_of_measurement == UnitOfEnergy.KILO_WATT_HOUR
    assert sensor.entity_registry_enabled_default is True
    assert sensor.extra_state_attributes == {"name": "meter_phase1", **meter}
    assert sensor.icon == "mdi:meter-electric"
    account["contracts"]["2"]["meters"]["123"] = {**meter, "meter_reading": 1300, "can_enter_meter_readings": False}
    assert sensor.native_value == 1300
    assert sensor.icon == "mdi:meter-electric-outline"
    del account["contracts"]["2"]["meters"]["123"]
    assert sensor.native_value is None
    assert sensor.extra_state_attributes == {}


@pytest.mark.parametrize("phase,expected", [(None, "meter"), (1, "meter_phase1"), (3, "meter_phase3")])
def test_meter_phase_translation(phase, expected):
    coordinator, meter, _ = make_coordinator()
    meter["phase"] = phase
    assert NSKESMeterSensor(coordinator, meter, "1", "2").translation_key == expected


def test_non_working_meter_disabled_by_default():
    coordinator, meter, _ = make_coordinator()
    meter["state_status"] = "broken"
    assert NSKESMeterSensor(coordinator, meter, "1", "2").entity_registry_enabled_default is False


@pytest.mark.parametrize("can_enter", [True, False])
def test_meter_icon_changes_when_meter_breaks_and_recovers(can_enter):
    coordinator, meter, account = make_coordinator()
    meter["can_enter_meter_readings"] = can_enter
    sensor = NSKESMeterSensor(coordinator, meter, "1", "2")
    working_icon = "mdi:meter-electric" if can_enter else "mdi:meter-electric-outline"

    assert sensor.icon == working_icon
    account["contracts"]["2"]["meters"]["123"] = {**meter, "state_status": "broken"}
    assert sensor.icon == "mdi:circle-off-outline"
    account["contracts"]["2"]["meters"]["123"] = {**meter, "state_status": "working"}
    assert sensor.icon == working_icon


def test_company_sensor_attributes_do_not_contain_meters():
    coordinator, _, account = make_coordinator()
    sensor = NSKESCompanySensor(coordinator, "1", "2")
    assert sensor.native_value == "Supplier"
    assert sensor.unique_id == "entry_account_1_2_company"
    assert sensor.extra_state_attributes == {
        "name": "company",
        "account_id": "1",
        "account_address": "Street",
        "account_status": 3,
        "contract_id": "2",
        "contract_company": "Supplier",
    }
    assert sensor.device_info["identifiers"] == {("nskes", "entry_account_1_2")}
    assert "meters" in account["contracts"]["2"]


def test_device_name_contains_account_address():
    coordinator, _, _ = make_coordinator()
    assert NSKESCompanySensor(coordinator, "1", "2").device_info["name"] == "№1 Street"


def test_setup_adds_and_deduplicates_sensors_on_updates():
    coordinator, meter, account = make_coordinator()
    entry = MagicMock(entry_id="entry", runtime_data=coordinator)
    registry = MagicMock()
    registry.async_get_device.return_value = None
    add = MagicMock()
    with patch("custom_components.nskes.sensor.async_get_device_registry", return_value=registry):
        asyncio.run(async_setup_entry(MagicMock(), entry, add))
        assert len(add.call_args.args[0]) == 2
        listener = coordinator.async_add_listener.call_args.args[0]
        listener()
        assert add.call_count == 1
        account["contracts"]["2"]["meters"]["456"] = {**meter, "serial_number": "456"}
        listener()
        assert add.call_count == 2
        assert len(add.call_args.args[0]) == 1
        assert add.call_args.args[0][0].unique_id.endswith("_meter_456")


def test_setup_updates_manufacturer_and_skips_invalid_meters():
    coordinator, _, account = make_coordinator()
    account["contracts"]["2"]["meters"].update({"invalid": "bad", "missing": {}})
    entry = MagicMock(entry_id="entry", runtime_data=coordinator)
    registry = MagicMock()
    registry.async_get_device.return_value = SimpleNamespace(id="device", manufacturer="Old supplier")
    add = MagicMock()
    with patch("custom_components.nskes.sensor.async_get_device_registry", return_value=registry):
        asyncio.run(async_setup_entry(MagicMock(), entry, add))
    registry.async_update_device.assert_called_once_with("device", manufacturer="Supplier")
    assert len(add.call_args.args[0]) == 2


def test_company_sensor_handles_missing_account_or_contract():
    coordinator, _, account = make_coordinator()
    sensor = NSKESCompanySensor(coordinator, "1", "2")
    del account["contracts"]["2"]
    assert sensor.native_value is None
    assert sensor.extra_state_attributes == {}
    coordinator.data = None
    assert sensor.extra_state_attributes == {}


def test_meter_schedules_verification_on_add_and_update():
    coordinator, meter, _ = make_coordinator()
    sensor = NSKESMeterSensor(coordinator, meter, "1", "2")
    hass = MagicMock()
    sensor.hass = hass
    coordinator.verification_alerts.async_check = MagicMock(return_value="check task")
    with patch("homeassistant.helpers.update_coordinator.CoordinatorEntity.async_added_to_hass", new=AsyncMock()) as added, \
         patch("homeassistant.helpers.update_coordinator.CoordinatorEntity._handle_coordinator_update") as update:
        asyncio.run(sensor.async_added_to_hass())
        sensor._handle_coordinator_update()
    added.assert_awaited_once()
    update.assert_called_once()
    assert coordinator.verification_alerts.async_check.call_count == 2
    assert hass.async_create_task.call_count == 2
