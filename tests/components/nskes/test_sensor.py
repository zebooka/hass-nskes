"""Tests for meter and company sensor behaviour."""
import asyncio
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from homeassistant.const import UnitOfEnergy

from custom_components.nskes.sensor import NSKESCompanySensor, NSKESMeterSensor, async_setup_entry


def make_coordinator():
    meter = {"serial_number": "123", "meter_reading": 1234, "state_status": "working", "phase": 1, "unit": "кВт*ч", "can_enter_meter_readings": True}
    account = {"account_id": "1", "contract_id": "2", "account_address": "Street", "company": "Supplier", "meters": {"123": meter}}
    coordinator = MagicMock()
    coordinator.entry = SimpleNamespace(entry_id="entry")
    coordinator.data = {"accounts": {"1_2": account}}
    return coordinator, meter, account


def test_meter_sensor_values_and_live_updates():
    coordinator, meter, account = make_coordinator()
    sensor = NSKESMeterSensor(coordinator, meter, "1_2")
    assert sensor.unique_id == "entry_account_1_2_meter_123"
    assert sensor.native_value == 1234
    assert sensor.native_unit_of_measurement == UnitOfEnergy.KILO_WATT_HOUR
    assert sensor.entity_registry_enabled_default is True
    assert sensor.extra_state_attributes == {"name": "meter_phase1", **meter}
    assert sensor.icon == "mdi:meter-electric"
    account["meters"]["123"] = {**meter, "meter_reading": 1300, "can_enter_meter_readings": False}
    assert sensor.native_value == 1300
    assert sensor.icon == "mdi:meter-electric-outline"
    del account["meters"]["123"]
    assert sensor.native_value is None
    assert sensor.extra_state_attributes == {}


@pytest.mark.parametrize("phase,expected", [(None, "meter"), (1, "meter_phase1"), (3, "meter_phase3")])
def test_meter_phase_translation(phase, expected):
    coordinator, meter, _ = make_coordinator()
    meter["phase"] = phase
    assert NSKESMeterSensor(coordinator, meter, "1_2").translation_key == expected


def test_non_working_meter_disabled_by_default():
    coordinator, meter, _ = make_coordinator()
    meter["state_status"] = "broken"
    assert NSKESMeterSensor(coordinator, meter, "1_2").entity_registry_enabled_default is False


@pytest.mark.parametrize("can_enter", [True, False])
def test_meter_icon_changes_when_meter_breaks_and_recovers(can_enter):
    coordinator, meter, account = make_coordinator()
    meter["can_enter_meter_readings"] = can_enter
    sensor = NSKESMeterSensor(coordinator, meter, "1_2")
    working_icon = "mdi:meter-electric" if can_enter else "mdi:meter-electric-outline"

    assert sensor.icon == working_icon
    account["meters"]["123"] = {**meter, "state_status": "broken"}
    assert sensor.icon == "mdi:circle-off-outline"
    account["meters"]["123"] = {**meter, "state_status": "working"}
    assert sensor.icon == working_icon


def test_company_sensor_attributes_do_not_contain_meters():
    coordinator, _, account = make_coordinator()
    sensor = NSKESCompanySensor(coordinator, "1_2")
    assert sensor.native_value == "Supplier"
    assert sensor.unique_id == "entry_account_1_2_company"
    assert sensor.extra_state_attributes == {
        "name": "company",
        **{key: value for key, value in account.items() if key != "meters"},
    }
    assert sensor.device_info["identifiers"] == {("nskes", "entry_account_1_2")}
    assert "meters" in account


def test_device_name_contains_account_address():
    coordinator, _, _ = make_coordinator()
    assert NSKESCompanySensor(coordinator, "1_2").device_info["name"] == "№1 Street"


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
        account["meters"]["456"] = {**meter, "serial_number": "456"}
        listener()
        assert add.call_count == 2
        assert len(add.call_args.args[0]) == 1
        assert add.call_args.args[0][0].unique_id.endswith("_meter_456")
