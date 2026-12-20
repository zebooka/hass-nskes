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
EVENT_SEND_METER = "nskes_send_meters"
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

        # try:
        #     async with NSKESAPIClient(coordinator.entry.data[CONF_USERNAME], coordinator.entry.data[CONF_PASSWORD]) as client:
        #         if not await client.preflight() or not await client.login():
        #             _LOGGER.error("Unable to authenticate for meter submission to account %s", account_id)
        #             return
        #         if account_id not in client.accounts:
        #             _LOGGER.error("Account %s is no longer available for meter submission", account_id)
        #             return
        #         meters = await client.get_debts_accounts()
        #         if meters is None:
        #             _LOGGER.error("Unable to fetch active meters for account %s", account_id)
        #             return
        #         payload = self._prepare_payload(account_id, readings, meters)
        #         if not payload or self.coordinators.get(entry_id) is not coordinator:
        #             _LOGGER.error("No meters to send or no coordinator for entry %s found", entry_id)
        #             return
        #         await client.post_meters(payload)
        # except Exception:
        #     _LOGGER.exception("Unable to submit meter readings for account %s", account_id)
        #     return

    async def _handle_readings_for_account(self, entry_id: str, coordinator: NSKESDataUpdateCoordinator, account_id: str, readings: list[Any]) -> None:
        account = (coordinator.data or {}).get("accounts", {}).get(account_id, {})

        for contract_id, contract in account.get("contracts", {}).items():
            contract_readings = [
                reading
                for reading in readings
                if isinstance(reading, dict) and reading.get("serial_number") in contract.get("meters", {})
            ]

            if contract_readings:
                await self._handle_readings_for_contract(entry_id, coordinator, contract_id, contract_readings)

    async def _handle_readings_for_contract(self, entry_id: str, coordinator: NSKESDataUpdateCoordinator, contract_id: str, readings: list[Any]) -> None:
        try:
            async with NSKESAPIClient(coordinator.entry.data[CONF_USERNAME], coordinator.entry.data[CONF_PASSWORD]) as client:
                if not await client.preflight() or not await client.login():
                    _LOGGER.error("Unable to authenticate for meter submission to contract %s", contract_id)
                    return
                devices = await client.get_meters_readings(contract_id)
                payload = self._prepare_payload(contract_id, readings, devices)
                if not payload or self.coordinators.get(entry_id) is not coordinator:
                    _LOGGER.error("No meters readings to send or no coordinator for entry %s found", entry_id)
                    return
                # TODO: add check with remember=False before posting
                await client.post_meters_readings(contract_id, payload, True)
        except Exception:
            _LOGGER.exception("Unable to submit meter readings for contract %s", contract_id)

    def _prepare_payload(
        self, account_id: str, readings: list[Any], devices: list[dict[str, Any]]
    ) -> dict[str, Any]:
        """Validate readings using freshly fetched active meter data."""
        payload = {}
        devices_per_serial_number = {}
        for device in devices:
            devices_per_serial_number

        i = 1

        for reading in readings:
            try:
                if not isinstance(reading, dict) or not "serial_number" in reading or not "value" in reading:
                    raise KeyError(f"Meter reading has insufficient data for submission: {reading}", reading)
                serial_number = reading["serial_number"]
                value = float(reading["value"])
                if (meter := meters.get(reading["serial_number"])) is None:
                    raise LookupError(f"Active meter {serial_number} not found in account {account_id}")
                if not meter.get("nskes_id"):
                    raise ValueError(f"Meter {serial_number} in account {account_id} has readings submission blocked")
                old_value = float(meter.get("value", 0))
                diff =  value - old_value
                if diff < 0:
                    raise ValueError(f"Meter {serial_number} in account {account_id} has value {old_value} larger than submitted {value}")

                payload.update({
                    f"EnterMeterReadings[readings][1]": value,
                })
                i += 1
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
