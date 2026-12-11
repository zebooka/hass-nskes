"""Data update coordinator for the NSKES integration."""
from __future__ import annotations

from datetime import timedelta, datetime
import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api_client import NSKESAPIAuthError, NSKESAPIClient, NSKESAPIConnectionError
from .const import CONF_PASSWORD, CONF_USERNAME, DOMAIN
from .verification_alerts import MeterVerificationAlerts

_LOGGER = logging.getLogger(__name__)
SCAN_INTERVAL = timedelta(hours=1)


class NSKESDataUpdateCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """Fetch meter data from the NSKES personal account."""

    verification_alerts: MeterVerificationAlerts

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        super().__init__(
            hass,
            _LOGGER,
            name=DOMAIN,
            config_entry=entry,
            update_interval=SCAN_INTERVAL,
        )
        self.entry = entry

    async def _async_update_data(self) -> dict[str, Any]:
        async with NSKESAPIClient(self.entry.data[CONF_USERNAME], self.entry.data[CONF_PASSWORD]) as client:
            if not await client.preflight():
                raise UpdateFailed("Failed to initialize NSKES session")

            try:
                logged_in = await client.login()
            except NSKESAPIConnectionError as err:
                raise UpdateFailed("Failed to connect to NSKES during login") from err
            if not logged_in:
                raise ConfigEntryAuthFailed("Invalid NSKES credentials")

            # fetch meters
            try:
                debts_accounts = await client.get_debts_accounts()
            except NSKESAPIAuthError as err:
                raise ConfigEntryAuthFailed("NSKES session is not authenticated") from err
            except NSKESAPIConnectionError as err:
                raise UpdateFailed("Failed to fetch NSKES meters data") from err
            if debts_accounts is None:
                raise UpdateFailed("Failed to fetch NSKES meters data")

            accounts = {}
            for account in debts_accounts.get("items", []):
                for contract in account["contracts"]:
                    key = f"{account['id']}_{contract['id']}"
                    meters = {}
                    for meter in contract["meterDevices"]:
                        meters[meter["serialNumber"]] = {
                            **meter,
                            "serial_number": meter["serialNumber"],
                            "state_status": meter.get("stateStatus"),
                            "calculate_method": meter.get("calculateMethod"),
                            "mpi_status": meter.get("mpiStatus"),
                            "normative_meter_reading": meter.get("normativeMeterReading"),
                            "unit": meter.get("unit"),
                            "meter_reading": meter.get("meterReading"),
                            "date_meter_reading": self._parse_date(meter.get("dateMeterReading")),
                            "can_enter_meter_readings": meter.get("canEnterMeterReadings"),
                            "enter_url": meter.get("enterUrl"),
                            "phase": meter.get("phase"),
                            "date_state_verification": self._parse_date(meter.get("dateStateVerification")),
                            "current_period": meter.get("currentPeriod") or meter.get("currentPreiod"),
                            "event_no_techipu": meter.get("eventNoTechipu"),
                        }
                        meters[meter["serialNumber"]].pop("currentPreiod", None)

                    accounts[key] = {
                        "account_id": account["id"],
                        "account_address": account.get("address"),
                        "account_status": account.get("status"),
                        "contract_id": contract["id"],
                        "abonent_id": contract.get("abonentId"),
                        "prod_type": contract.get("prodType"),
                        "prod_name": contract.get("prodName"),
                        "debt_amount": contract.get("debtAmount"),
                        "fine_amount": contract.get("fineAmount"),
                        "total_amount": contract.get("totalAmount"),
                        "company": contract.get("company"),
                        "is_closed": contract.get("isClosed"),
                        "meters": meters,
                    }

        return {"accounts": accounts}

    def _parse_date(self, date_str: str, format_in: str = "%d.%m.%Y") -> str | None:
        """Parse date string and convert to ISO format (YYYY-MM-DD)."""
        try:
            return datetime.strptime(date_str.strip(), format_in).strftime("%Y-%m-%d") if date_str != "" else None
        except (ValueError, AttributeError) as e:
            _LOGGER.warning("Failed to parse date '%s': %s", date_str, e)
            return None
