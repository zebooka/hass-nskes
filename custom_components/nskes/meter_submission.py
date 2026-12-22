"""Validate meter readings received through the Home Assistant event bus."""
from __future__ import annotations

from datetime import date
import logging
from typing import Any

from homeassistant.core import Event, HomeAssistant, callback

from .api_client import NSKESAPIClient
from .const import CONF_PASSWORD, CONF_USERNAME, DOMAIN
from .coordinator import NSKESDataUpdateCoordinator

_LOGGER = logging.getLogger(__name__)
EVENT_SEND_METER = f"{DOMAIN}_send_meters"
_DATA_KEY = f"{DOMAIN}_meter_submission"


class MeterSubmission:
    """Route one event to the appropriate configured accounts."""

    def __init__(self, hass: HomeAssistant) -> None:
        self.hass = hass
        self.coordinators: dict[str, NSKESDataUpdateCoordinator] = {}
        self.unsubscribe = hass.bus.async_listen(EVENT_SEND_METER, self.async_handle_event)

    async def async_handle_event(self, event: Event) -> None:
        account_id = str(event.data.get("account_id", '')).strip() or None
        contract_id = str(event.data.get("contract_id", '')).strip() or None
        readings = event.data.get("readings")

        if account_id and isinstance(readings, list) and len(readings) > 0:
            owners = [
                (entry_id, coordinator)
                for entry_id, coordinator in self.coordinators.items()
                if account_id in (coordinator.data or {}).get("accounts", {})
            ]
            if not owners:
                _LOGGER.error("Account %s not found for meter submission", account_id)
                return
            if len(owners) > 1:
                _LOGGER.warning("Account %s belongs to multiple integration entries; submitting only for the first one",account_id)
            entry_id, coordinator = owners[0]
            await self._handle_readings_for_account(entry_id, coordinator, account_id, readings)
        elif contract_id and isinstance(readings, list) and len(readings) > 0:
            owners = [
                (entry_id, coordinator)
                for entry_id, coordinator in self.coordinators.items()
                if any(
                    contract_id in account.get("contracts", {})
                    for account in (coordinator.data or {}).get("accounts", {}).values()
                )
            ]
            if not owners:
                _LOGGER.error("Contract %s not found for meter submission", contract_id)
                return
            if len(owners) > 1:
                _LOGGER.warning("Contract %s belongs to multiple integration entries; submitting only for the first one",contract_id)
            entry_id, coordinator = owners[0]
            await self._handle_readings_for_contract(entry_id, coordinator, contract_id, readings)
        else:
            _LOGGER.error("Meters submission requires account_id/contract_id and readings in event data")
            return

        if self.coordinators.get(entry_id) is coordinator:
            try:
                await coordinator.async_request_refresh()
            except Exception:
                _LOGGER.exception(
                    "Unable to refresh data after meter submission for %s %s",
                    "account" if account_id else "contract",
                    account_id if account_id else contract_id,
                )

    async def _handle_readings_for_account(self, entry_id: str, coordinator: NSKESDataUpdateCoordinator, account_id: str, readings: list[Any]) -> None:
        account = (coordinator.data or {}).get("accounts", {}).get(account_id, {})
        if not account:
            _LOGGER.error("Account %s not found for meter submission in entry %s", account_id, entry_id)

        for contract_id, contract in account.get("contracts", {}).items():
            _LOGGER.debug("Submitting readings for contract %s %s: %s", contract_id, contract, readings)
            contract_readings = [
                reading
                for reading in readings
                if isinstance(reading, dict) and str(reading.get("serial_number", '')) in contract.get("meters", {})
            ]

            if contract_readings:
                await self._handle_readings_for_contract(entry_id, coordinator, contract_id, contract_readings)
            else:
                _LOGGER.debug("No meters for submission in contract %s for entry %s", contract_id, entry_id)

    async def _handle_readings_for_contract(self, entry_id: str, coordinator: NSKESDataUpdateCoordinator, contract_id: str, readings: list[Any]) -> None:
        try:
            async with NSKESAPIClient(coordinator.entry.data[CONF_USERNAME], coordinator.entry.data[CONF_PASSWORD]) as client:
                if not await client.preflight() or not await client.login():
                    _LOGGER.error("Unable to authenticate for meter submission to contract %s", contract_id)
                    return
                devices = await client.get_meters_readings(contract_id)
                if not devices:
                    _LOGGER.error("No devices found in contract %s for entry %s found", contract_id, entry_id)
                    return
                payload = self._prepare_payload(contract_id, readings, devices)
                if not payload or self.coordinators.get(entry_id) is not coordinator:
                    _LOGGER.error("No meters readings to send or no coordinator for entry %s found", entry_id)
                    return
                await client.post_meters_readings(contract_id, payload, False)
                await client.post_meters_readings(contract_id, payload, True)
        except Exception:
            _LOGGER.exception("Unable to submit meter readings for contract %s", contract_id)

    def _prepare_payload(
        self,
        contract_id: str,
        readings: list[dict[str, Any]],
        devices: list[dict[str, Any]],
    ) -> dict[str, Any]:
        payload = {}
        devices_per_serial_number = {}
        for device in devices:
            devices_per_serial_number[device["serialNumber"]] = device

        for reading in readings:
            try:
                if not isinstance(reading, dict) or not "serial_number" in reading or not "value" in reading:
                    raise KeyError(f"Meter reading has insufficient data for submission: {reading}")
                serial_number = str(reading["serial_number"])
                value = float(reading["value"])

                if (device := devices_per_serial_number.get(serial_number)) is None:
                    raise LookupError(f"Active meter {serial_number} not found in contract {contract_id}")

                old_value = float(device.get("meterReading", 0))
                if value < old_value:
                    raise ValueError(f"Meter {serial_number} in contract {contract_id} has value {old_value} larger than submitted {value}")

                payload.update({
                    f"EnterMeterReadings[readings][{device['number']}]": value,
                })
            except (KeyError, LookupError, ValueError) as e:
                _LOGGER.warning(e)

        return payload


@callback
def async_register_meter_submission(hass: HomeAssistant, coordinator: NSKESDataUpdateCoordinator) -> None:
    """Register a shared listener and remove it after the last entry unloads."""
    manager = hass.data.get(_DATA_KEY)
    if manager is None:
        manager = hass.data[_DATA_KEY] = MeterSubmission(hass)
    entry_id = coordinator.entry.entry_id
    manager.coordinators[entry_id] = coordinator

    @callback
    def remove() -> None:
        manager.coordinators.pop(entry_id, None)
        if not manager.coordinators:
            manager.unsubscribe()
            hass.data.pop(_DATA_KEY, None)

    coordinator.entry.async_on_unload(remove)
