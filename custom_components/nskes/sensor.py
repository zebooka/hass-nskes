"""Sensor platform for NSKES integration."""
from __future__ import annotations

import logging
from typing import Any

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorStateClass
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory, UnitOfArea, UnitOfEnergy, UnitOfVolume
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo, async_get as async_get_device_registry
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import (
    DOMAIN,
    METER_STATE_STATUS_WORKING,
)
from .coordinator import NSKESDataUpdateCoordinator

_LOGGER = logging.getLogger(__name__)
ELECTRIC_UNITS = {"кВтч", "кВт·ч", "кВт*ч", "kWh"}
PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    coordinator: NSKESDataUpdateCoordinator = entry.runtime_data

    known: set[tuple[str, str, str, str]] = set()

    device_registry = async_get_device_registry(hass)

    def add_new_sensors() -> None:
        accounts = coordinator.data.get("accounts", {}) if isinstance(coordinator.data, dict) else {}
        entities = []
        for account_id, account in accounts.items():
            for contract_id, contract in account["contracts"].items():
                device = device_registry.async_get_device(
                    identifiers={(DOMAIN, f"{entry.entry_id}_account_{account_id}_{contract_id}")}
                )
                company = contract.get("company")
                if device is not None and company is not None and device.manufacturer != company:
                    device_registry.async_update_device(device.id, manufacturer=company)

                if isinstance(meters := contract.get("meters"), dict):
                    for meter in meters.values():
                        if not isinstance(meter, dict) or "serial_number" not in meter:
                            continue
                        identity = (account_id, contract_id, "meters", meter["serial_number"])
                        if identity not in known:
                            entities.append(NSKESMeterSensor(coordinator, meter, account_id, contract_id))
                            known.add(identity)

                if (account_id, contract_id, "company", "") not in known:
                    entities.append(NSKESCompanySensor(coordinator, account_id, contract_id))
                    known.add((account_id, contract_id, "company", ""))
        if entities:
            async_add_entities(entities, update_before_add=False)

    add_new_sensors()
    if hasattr(coordinator, "async_add_listener"):
        entry.async_on_unload(coordinator.async_add_listener(add_new_sensors))


class NSKESSensor(CoordinatorEntity, SensorEntity):
    _attr_has_entity_name = True

    def __init__(
            self,
            coordinator: NSKESDataUpdateCoordinator,
            account_id: str,
            contract_id: str,
    ) -> None:
        super().__init__(coordinator)
        self._account_id = account_id
        self._contract_id = contract_id

    @property
    def _account(self) -> dict | None:
        if not self.coordinator.data:
            return None

        return self.coordinator.data.get("accounts", {}).get(self._account_id, {}) or None

    @property
    def _contract(self) -> dict | None:
        account = self._account
        return account.get("contracts", {}).get(self._contract_id) if isinstance(account, dict) else None

    @property
    def _id_prefix(self) -> str:
        return f"{self.coordinator.entry.entry_id}_account_{self._account_id}_{self._contract_id}"

    @property
    def device_info(self) -> DeviceInfo:
        account = (self._account or {})
        contract = (self._contract or {})
        return DeviceInfo(
            identifiers={(DOMAIN, self._id_prefix)},
            name=f"№{account.get('id', '')} {account.get('address', '')}".strip(),
            manufacturer=contract.get('company'),
            entry_type=DeviceEntryType.SERVICE,
        )


class NSKESCompanySensor(NSKESSensor):
    _attr_icon = "mdi:briefcase"
    _attr_translation_key = "company"

    def __init__(
            self,
            coordinator: NSKESDataUpdateCoordinator,
            account_id: str,
            contract_id: str,
    ) -> None:
        self._account_id = account_id
        self._contract_id = contract_id
        super().__init__(coordinator, account_id, contract_id)
        self._attr_unique_id = f"{self._id_prefix}_company"


    @property
    def native_value(self) -> str | None:
        return (self._contract or {}).get("company")

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        account = self._account
        contract = self._contract
        if account is None or contract is None:
            return {}

        a = account.copy()
        a.pop("contracts", None)
        c = contract.copy()
        c.pop("meters", None)

        return {
            "name": self.name if self.platform else self._attr_translation_key,
            **{f"account_{key}": value for key, value in a.items()},
            **{f"contract_{key}": value for key, value in c.items()},
        }

class NSKESMeterSensor(NSKESSensor):
    _attr_state_class = SensorStateClass.TOTAL

    def __init__(
        self,
        coordinator: NSKESDataUpdateCoordinator,
        meter: dict,
        account_id: str,
        contract_id: str,
    ) -> None:
        super().__init__(coordinator, account_id, contract_id)
        self._serial_number = str(meter["serial_number"])
        self._attr_unique_id = f"{self._id_prefix}_meter_{self._serial_number}"
        self._attr_translation_key = ("meter_phase3" if meter.get("phase") == 3 else "meter_phase1") if meter.get("phase") else "meter"
        self._attr_translation_placeholders = {
            "serial_number": str(self._serial_number),
        }
        self._attr_entity_registry_enabled_default = meter.get("state_status") == METER_STATE_STATUS_WORKING
        self._attr_device_class = SensorDeviceClass.ENERGY
        if meter.get("unit") in ELECTRIC_UNITS:
            self._attr_native_unit_of_measurement = UnitOfEnergy.KILO_WATT_HOUR

    async def async_added_to_hass(self) -> None:
        """Check the meter on setup and subscribe to coordinator updates."""
        await super().async_added_to_hass()
        self._schedule_verification_check()

    def _handle_coordinator_update(self) -> None:
        """Check the current meter after every successful refresh."""
        super()._handle_coordinator_update()
        self._schedule_verification_check()

    def _schedule_verification_check(self) -> None:
        self.hass.async_create_task(self.coordinator.verification_alerts.async_check(self))

    @property
    def _meter(self) -> dict | None:
        contract = self._contract
        return contract.get("meters", {}).get(self._serial_number) if isinstance(contract, dict) else None

    @property
    def icon(self) -> str:
        if (self._meter or {}).get("state_status") != METER_STATE_STATUS_WORKING:
            return "mdi:circle-off-outline"
        return "mdi:meter-electric" if (self._meter or {}).get("can_enter_meter_readings", True) else "mdi:meter-electric-outline"

    @property
    def native_value(self) -> float | None:
        return (self._meter or {}).get("meter_reading")

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        meter = self._meter
        if meter is None:
            return {}

        return {
            "name": self.name if self.platform else self._attr_translation_key,
            **meter,
        }
