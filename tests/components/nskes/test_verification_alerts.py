"""Tests for persistent meter verification alerts."""
import asyncio
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from custom_components.nskes.verification_alerts import MeterVerificationAlerts


def make_alerts():
    hass = MagicMock()
    hass.config.language = "ru"
    with patch("custom_components.nskes.verification_alerts.Store") as store:
        alerts = MeterVerificationAlerts(hass, "entry")
    alerts.store.async_load = AsyncMock(return_value={})
    alerts.store.async_save = AsyncMock()
    return alerts, hass


def meter(date="2026-12-20", state="working"):
    return SimpleNamespace(
        unique_id="meter-123", entity_id="sensor.meter_123", _account_id="1", _contract_id="2",
        extra_state_attributes={"serial_number": "123", "date_state_verification": date, "state_status": state, "phase": 1},
    )


def run_check(alerts, sensor):
    translations = {"component.nskes.common.meter_verification_title": "Title", "component.nskes.common.meter_verification_message": "{serial_number}/{account_id}/{date_state_verification}"}
    with patch("custom_components.nskes.verification_alerts.dt_util.now", return_value=datetime(2026, 11, 27, tzinfo=timezone.utc)), \
         patch("custom_components.nskes.verification_alerts.async_get_translations", new=AsyncMock(return_value=translations)), \
         patch("custom_components.nskes.verification_alerts.persistent_notification.async_create") as notify:
        asyncio.run(alerts.async_check(sensor))
    return notify


def test_due_alert_fires_and_is_saved_once():
    alerts, hass = make_alerts()
    sensor = meter()
    notify = run_check(alerts, sensor)
    payload = hass.bus.async_fire.call_args.args[1]
    assert hass.bus.async_fire.call_args.args[0] == "nskes_meter_verification_alert"
    assert payload == {"entry_id": "entry", "entity_id": "sensor.meter_123", "account_id": "1", "contract_id": "2", "serial_number": "123", "phase": 1, "date_state_verification": "2026-12-20", "days_left": 23}
    assert notify.call_args.args[:3] == (hass, "123/1/20.12.2026", "Title")
    alerts.store.async_save.assert_awaited_once()
    assert len(alerts.store.async_save.call_args.args[0]["sent"]) == 1
    assert not run_check(alerts, sensor).called
    assert hass.bus.async_fire.call_count == 1


@pytest.mark.parametrize("date,state", [("2026-12-28", "working"), ("2026-12-20", "broken"), ("invalid", "working"), (None, "working")])
def test_no_alert_for_future_inactive_or_invalid_meter(date, state):
    alerts, hass = make_alerts()
    notify = run_check(alerts, meter(date, state))
    assert not notify.called
    hass.bus.async_fire.assert_not_called()
    alerts.store.async_save.assert_not_awaited()


@pytest.mark.parametrize("date", ["2026-12-27", "2026-11-20"])
def test_alert_at_boundary_or_when_overdue(date):
    alerts, hass = make_alerts()
    assert run_check(alerts, meter(date)).called
    hass.bus.async_fire.assert_called_once()


def test_saved_alerts_are_restored():
    alerts, hass = make_alerts()
    alerts.store.async_load.return_value = {"sent": ['["meter-123", "2026-12-20"]']}
    asyncio.run(alerts.async_load())
    assert not run_check(alerts, meter()).called
    hass.bus.async_fire.assert_not_called()
