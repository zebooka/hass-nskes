"""Tests for integration setup, reload and unload."""
import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from custom_components.nskes import (
    PLATFORMS, _async_options_updated, async_setup_entry, async_unload_entry,
)


def test_setup_initializes_and_registers_coordinator():
    hass = MagicMock()
    hass.config_entries.async_forward_entry_setups = AsyncMock()
    entry = MagicMock(entry_id="entry")
    coordinator = MagicMock()
    coordinator.async_config_entry_first_refresh = AsyncMock()
    alerts = MagicMock()
    alerts.async_load = AsyncMock()
    with patch("custom_components.nskes.NSKESDataUpdateCoordinator", return_value=coordinator) as factory, \
         patch("custom_components.nskes.MeterVerificationAlerts", return_value=alerts) as alerts_factory, \
         patch("custom_components.nskes.async_register_meter_submission") as register:
        assert asyncio.run(async_setup_entry(hass, entry)) is True
    factory.assert_called_once_with(hass, entry)
    alerts_factory.assert_called_once_with(hass, "entry")
    alerts.async_load.assert_awaited_once()
    coordinator.async_config_entry_first_refresh.assert_awaited_once()
    assert entry.runtime_data is coordinator
    assert coordinator.verification_alerts is alerts
    hass.config_entries.async_forward_entry_setups.assert_awaited_once_with(entry, PLATFORMS)
    register.assert_called_once_with(hass, coordinator)
    entry.add_update_listener.assert_called_once_with(_async_options_updated)
    entry.async_on_unload.assert_called_once_with(entry.add_update_listener.return_value)


def test_setup_failure_does_not_register_listener():
    hass = MagicMock()
    entry = MagicMock(entry_id="entry")
    coordinator = MagicMock()
    coordinator.async_config_entry_first_refresh = AsyncMock(side_effect=RuntimeError("refresh"))
    alerts = MagicMock()
    alerts.async_load = AsyncMock()
    with patch("custom_components.nskes.NSKESDataUpdateCoordinator", return_value=coordinator), \
         patch("custom_components.nskes.MeterVerificationAlerts", return_value=alerts), \
         patch("custom_components.nskes.async_register_meter_submission") as register:
        with pytest.raises(RuntimeError, match="refresh"):
            asyncio.run(async_setup_entry(hass, entry))
    register.assert_not_called()
    entry.async_on_unload.assert_not_called()


def test_options_update_reloads_entry():
    hass = MagicMock()
    hass.config_entries.async_reload = AsyncMock()
    entry = MagicMock(entry_id="entry")
    asyncio.run(_async_options_updated(hass, entry))
    hass.config_entries.async_reload.assert_awaited_once_with("entry")


@pytest.mark.parametrize("result", [True, False])
def test_unload_returns_platform_result(result):
    hass = MagicMock()
    hass.config_entries.async_unload_platforms = AsyncMock(return_value=result)
    entry = MagicMock()
    assert asyncio.run(async_unload_entry(hass, entry)) is result
    hass.config_entries.async_unload_platforms.assert_awaited_once_with(entry, PLATFORMS)
