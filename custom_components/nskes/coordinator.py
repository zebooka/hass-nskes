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
                            "serialNumber": meter["serialNumber"],
                            "stateStatus": meter.get("stateStatus"),
                            "calculateMethod": meter.get("calculateMethod"),
                            "mpiStatus": meter.get("mpiStatus"),
                            "normativeMeterReading": meter.get("normativeMeterReading"),
                            "unit": meter.get("unit"),
                            "meterReading": meter.get("meterReading"),
                            "dateMeterReading": self._parse_date(meter.get("dateMeterReading")),
                            "canEnterMeterReadings": meter.get("canEnterMeterReadings"),
                            "enterUrl": meter.get("enterUrl"),
                            "phase": meter.get("phase"),
                            "dateStateVerification": self._parse_date(meter.get("dateStateVerification")),
                            "currentPeriod": meter.get("currentPeriod") or meter.get("currentPreiod"),
                            "eventNoTechipu": meter.get("eventNoTechipu"),
                        }
                        meters[meter["serialNumber"]].pop("currentPreiod", None)

                    accounts[key] = {
                        "accountId": account["id"],
                        "accountAddress": account.get("address"),
                        "accountStatus": account.get("status"),
                        "contractId": contract["id"],
                        "abonentId": contract.get("abonentId"),
                        "prodType": contract.get("prodType"),
                        "prodName": contract.get("prodName"),
                        "debtAmount": contract.get("debtAmount"),
                        "fineAmount": contract.get("fineAmount"),
                        "totalAmount": contract.get("totalAmount"),
                        "company": contract.get("company"),
                        "isClosed": contract.get("isClosed"),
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
