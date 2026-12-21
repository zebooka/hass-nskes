"""Send persistent, once-per-verification-date meter alerts."""
from __future__ import annotations

import asyncio
from datetime import date
from hashlib import sha256
import json
from typing import TYPE_CHECKING

from homeassistant.components import persistent_notification
from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store
from homeassistant.helpers.translation import async_get_translations
from homeassistant.util import dt as dt_util

from .const import METER_STATE_STATUS_WORKING

if TYPE_CHECKING:
    from .sensor import NSKESMeterSensor

EVENT_METER_VERIFICATION_ALERT = "nskes_meter_verification_alert"
NOTIFICATION_KEY = "component.nskes.common.meter_verification"


class MeterVerificationAlerts:
    """Remember sent alerts across reloads and Home Assistant restarts."""

    def __init__(self, hass: HomeAssistant, entry_id: str) -> None:
        self.hass = hass
        self.entry_id = entry_id
        self.store = Store(hass, 1, f"nskes_verification_alerts_{entry_id}")
        self._sent: set[str] = set()
        self._lock = asyncio.Lock()

    async def async_load(self) -> None:
        """Load previously sent alerts before creating meter sensors."""
        data = await self.store.async_load() or {}
        self._sent = set(data.get("sent", []))

    async def async_check(self, sensor: NSKESMeterSensor) -> None:
        """Send an alert if this active meter is due within 30 days or overdue."""
        async with self._lock:
            attributes = sensor.extra_state_attributes
            if not attributes or attributes.get("state_status") != METER_STATE_STATUS_WORKING:
                return

            try:
                date_state_verification = date.fromisoformat(attributes["date_state_verification"])
            except (KeyError, TypeError, ValueError):
                return

            days_left = (date_state_verification - dt_util.now().date()).days
            if days_left > 30:
                return

            key = json.dumps([sensor.unique_id, date_state_verification.isoformat()], ensure_ascii=False)
            if key in self._sent:
                return

            translations = await async_get_translations(
                self.hass, self.hass.config.language, "common", integrations={"nskes"}
            )
            title = translations[f"{NOTIFICATION_KEY}_title"]
            message = translations[f"{NOTIFICATION_KEY}_message"].format(
                serial_number=attributes.get("serial_number") or "",
                account_id=sensor._account_id,
                date_state_verification=date_state_verification.strftime("%d.%m.%Y"),
            )
            self.hass.bus.async_fire(
                EVENT_METER_VERIFICATION_ALERT,
                {
                    "entry_id": self.entry_id,
                    "entity_id": sensor.entity_id,
                    "account_id": sensor._account_id,
                    "contract_id": sensor._contract_id,
                    "serial_number": attributes.get("serial_number"),
                    "phase": attributes.get("phase"),
                    "date_state_verification": date_state_verification.isoformat(),
                    "days_left": days_left,
                },
            )
            notification_id = f"nskes_verification_{sha256(key.encode()).hexdigest()}"
            persistent_notification.async_create(self.hass, message, title, notification_id)
            updated = self._sent | {key}
            await self.store.async_save({"sent": sorted(updated)})
            self._sent = updated
