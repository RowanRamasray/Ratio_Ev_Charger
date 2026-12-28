"""Number entities for Ratio EV Charger integration.

Exposes the per-phase charging current limits (required by EVCC, see issue
#11) as number entities. Values and limits are read from the charger's user
settings and written back via PUT .../chargers/{id}/settings?id=user.
"""

from __future__ import annotations

import contextlib
import logging
from typing import Any

from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import UnitOfElectricCurrent
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.helpers.device_registry import DeviceInfo

from .coordinator import ChargerCoordinator
from .api import RatioAPI
from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)

DEFAULT_MIN_CURRENT = 6
DEFAULT_MAX_CURRENT = 16


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up number entities."""
    data = hass.data[DOMAIN][entry.entry_id]
    coordinator: ChargerCoordinator = data["coordinator"]
    api: RatioAPI = data["api"]
    user_id: str = data["user_id"]
    charger_id: str = data["charger_id"]

    entities = [
        RatioChargingCurrentNumber(
            coordinator,
            api,
            user_id,
            charger_id,
            setting_key="minimumChargingCurrent",
            name="Minimum Charging Current",
        ),
        RatioChargingCurrentNumber(
            coordinator,
            api,
            user_id,
            charger_id,
            setting_key="maximumChargingCurrent",
            name="Maximum Charging Current",
        ),
    ]

    async_add_entities(entities)


class RatioChargingCurrentNumber(CoordinatorEntity, NumberEntity):
    """Number entity for a charging current limit setting."""

    _attr_mode = NumberMode.BOX
    _attr_native_unit_of_measurement = UnitOfElectricCurrent.AMPERE
    _attr_native_step = 1.0
    _attr_icon = "mdi:current-dc"

    def __init__(
        self,
        coordinator: ChargerCoordinator,
        api: RatioAPI,
        user_id: str,
        charger_id: str,
        setting_key: str,
        name: str,
    ) -> None:
        """Initialize the number entity."""
        super().__init__(coordinator)
        self._api = api
        self._user_id = user_id
        self._charger_id = charger_id
        self._setting_key = setting_key
        self._attr_unique_id = f"{charger_id}_{setting_key}"
        self._attr_name = name

    @property
    def device_info(self) -> DeviceInfo:
        """Return device information."""
        return DeviceInfo(
            identifiers={(DOMAIN, self._charger_id)},
            name="Ratio EV Charger",
            manufacturer="Ratio",
            model="EV Charger",
        )

    def _setting(self) -> dict[str, Any]:
        """Return the setting descriptor from the latest coordinator data."""
        if self.coordinator.data is None:
            return {}
        # The API returns None for an empty 200 body; guard every level.
        settings = self.coordinator.data.get("settings") or {}
        user_settings = settings.get("userSettings") or {}
        return user_settings.get(self._setting_key) or {}

    @property
    def native_value(self) -> float | None:
        """Return the current setting value."""
        value = self._setting().get("value")
        try:
            return float(value)
        except (TypeError, ValueError):
            return None

    @property
    def native_min_value(self) -> float:
        """Return the charger-reported lower limit."""
        try:
            return float(self._setting().get("lowerLimit", DEFAULT_MIN_CURRENT))
        except (TypeError, ValueError):
            return float(DEFAULT_MIN_CURRENT)

    @property
    def native_max_value(self) -> float:
        """Return the charger-reported upper limit."""
        try:
            return float(self._setting().get("upperLimit", DEFAULT_MAX_CURRENT))
        except (TypeError, ValueError):
            return float(DEFAULT_MAX_CURRENT)

    @property
    def available(self) -> bool:
        """Return if entity is available."""
        return self.coordinator.last_update_success

    async def async_set_native_value(self, value: float) -> None:
        """Write the charging current limit to the charger."""
        if not (self.native_min_value <= value <= self.native_max_value):
            raise ValueError(
                f"Value {value} out of range for {self._setting_key} "
                f"({self.native_min_value}-{self.native_max_value} A)"
            )

        try:
            await self._api.async_update_user_settings(
                self._user_id,
                self._charger_id,
                {self._setting_key: int(value)},
            )
            _LOGGER.info(
                "Set %s to %s A on charger_id=%s",
                self._setting_key,
                int(value),
                self._charger_id,
            )
            # The Ratio cloud needs 5-17 s to propagate a PUT to a GET.
            await self.coordinator.async_refresh_after_command()
        except Exception as err:
            _LOGGER.error("Failed to set %s: %s", self._setting_key, err)
            # Refresh so the entity shows the authoritative value again.
            with contextlib.suppress(Exception):
                await self.coordinator.async_request_refresh()
            raise
