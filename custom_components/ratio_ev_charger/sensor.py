"""Sensors for Ratio EV Charger charger."""

from __future__ import annotations

import logging

from homeassistant.components.sensor import (
    SensorEntity,
    SensorStateClass,
    SensorDeviceClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import (
    UnitOfEnergy,
    UnitOfPower,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.helpers.device_registry import DeviceInfo

from .coordinator import ChargerCoordinator, HISTORY_WINDOW_DAYS
from .const import DOMAIN
from .helpers import (
    ACTIVE_CHARGING_STATES,
    PAUSED_CHARGING_STATES,
    get_indicators,
)

_LOGGER = logging.getLogger(__name__)


def _normalized_charger_state(data: dict) -> str | None:
    """Return the normalized charger state used by the status sensor."""
    indicators = get_indicators(data)
    charging_state = indicators.get("chargingState")
    is_paused = indicators.get("isChargingPaused")
    is_connected = indicators.get("isVehicleConnected")
    is_authorized = indicators.get("isChargingAuthorized")
    errors = indicators.get("errors") or []

    # Error overrides all other states
    if isinstance(charging_state, str) and charging_state.strip().lower() == "error":
        return "error"
    if isinstance(errors, (list, tuple)) and len(errors) > 0:
        return "error"

    if is_authorized is False:
        return "unauthorized"

    cs = charging_state.strip().lower() if isinstance(charging_state, str) else ""

    if is_paused is True or cs in PAUSED_CHARGING_STATES:
        return "paused"

    if is_connected is False:
        return "waiting_for_vehicle"

    if cs in ACTIVE_CHARGING_STATES:
        return "charging"
    # Map vehicle detected state to a simple idle state
    if cs in ("vehicledetected", "vehicle_detected", "vehicle detected"):
        return "idle"

    # Vehicle connected but not charging and not paused
    return "idle"


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up sensors from a config entry."""
    data = hass.data[DOMAIN][entry.entry_id]
    coordinator: ChargerCoordinator = data["coordinator"]
    charger_id: str = data["charger_id"]

    sensors = [
        RatioChargingPowerSensor(coordinator, charger_id),
        RatioChargerStatusSensor(coordinator, charger_id),
        RatioEVCCStatusSensor(coordinator, charger_id),
        RatioLastSessionEnergySensor(coordinator, charger_id),
        RatioChargedEnergySensor(coordinator, charger_id),
    ]

    async_add_entities(sensors)


class RatioChargingPowerSensor(CoordinatorEntity, SensorEntity):
    """Sensor for current charging power."""

    def __init__(self, coordinator: ChargerCoordinator, charger_id: str) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator)
        self._charger_id = charger_id
        self._attr_unique_id = f"{coordinator.charger_id}_charging_power"
        self._attr_name = "Charging Power"
        self._attr_device_class = SensorDeviceClass.POWER
        self._attr_state_class = SensorStateClass.MEASUREMENT
        self._attr_native_unit_of_measurement = UnitOfPower.WATT
        self._attr_icon = "mdi:lightning-bolt"

    @property
    def device_info(self) -> DeviceInfo:
        """Return device information."""
        return DeviceInfo(
            identifiers={(DOMAIN, self._charger_id)},
            name="Ratio EV Charger",
            manufacturer="Ratio",
            model="EV Charger",
        )

    @property
    def native_value(self) -> int | None:
        """Return the current charging power."""
        if self.coordinator.data is None:
            return None

        try:
            data = self.coordinator.data
            status = data.get("status", data)
            return status.get("chargeSessionStatus", {}).get("actualChargingPower")
        except (AttributeError, KeyError, TypeError):
            _LOGGER.warning("Could not extract charging power from coordinator data")
            return None

    @property
    def available(self) -> bool:
        """Return if entity is available."""
        return self.coordinator.last_update_success


class RatioChargerStatusSensor(CoordinatorEntity, SensorEntity):
    """Primary sensor representing the normalized charger status."""

    def __init__(self, coordinator: ChargerCoordinator, charger_id: str) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator)
        self._charger_id = charger_id
        self._attr_unique_id = f"{coordinator.charger_id}_charger_status"
        self._attr_name = "Charger Status"
        self._attr_icon = "mdi:ev-station"

    @property
    def device_info(self) -> DeviceInfo:
        """Return device information."""
        return DeviceInfo(
            identifiers={(DOMAIN, self._charger_id)},
            name="Ratio EV Charger",
            manufacturer="Ratio",
            model="EV Charger",
        )

    @property
    def native_value(self) -> str | None:
        """Return the normalized charger status state."""
        if self.coordinator.data is None:
            return None
        return _normalized_charger_state(self.coordinator.data)

    @property
    def available(self) -> bool:
        """Return if entity is available."""
        return self.coordinator.last_update_success


class RatioEVCCStatusSensor(CoordinatorEntity, SensorEntity):
    """Charger status in the A/B/C form required by EVCC.

    EVCC (https://evcc.io) Home Assistant charger configs expect:
    A = ready (no vehicle connected), B = connected, C = charging.
    """

    def __init__(self, coordinator: ChargerCoordinator, charger_id: str) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator)
        self._charger_id = charger_id
        self._attr_unique_id = f"{coordinator.charger_id}_evcc_status"
        self._attr_name = "Charger Status (EVCC)"
        self._attr_icon = "mdi:ev-station"

    @property
    def device_info(self) -> DeviceInfo:
        """Return device information."""
        return DeviceInfo(
            identifiers={(DOMAIN, self._charger_id)},
            name="Ratio EV Charger",
            manufacturer="Ratio",
            model="EV Charger",
        )

    @property
    def native_value(self) -> str | None:
        """Return A, B or C derived from the raw connection indicators.

        Based on the indicators directly (not the normalized state), because
        e.g. "unauthorized" is reported before the connection check and would
        otherwise wrongly map to B while no cable is plugged in.
        """
        if self.coordinator.data is None:
            return None
        indicators = get_indicators(self.coordinator.data)
        if not indicators:
            return None
        if indicators.get("isVehicleConnected") is not True:
            return "A"
        state = _normalized_charger_state(self.coordinator.data)
        if state == "charging":
            return "C"
        # connected but not charging (idle / paused / unauthorized / error)
        return "B"

    @property
    def available(self) -> bool:
        """Return if entity is available."""
        return self.coordinator.last_update_success


def _get_sessions(data: dict) -> list[dict]:
    """Return the coordinator's session history list (newest first)."""
    history = data.get("history")
    if not isinstance(history, dict):
        return []
    return history.get("sessions") or []


def _parse_energy(value) -> int | None:
    """Parse totalChargingEnergy defensively (API sends ints, tolerate floats)."""
    try:
        return int(float(value))
    except (TypeError, ValueError):
        _LOGGER.warning("Could not parse session energy value: %r", value)
        return None


class RatioLastSessionEnergySensor(CoordinatorEntity, SensorEntity):
    """Energy charged during the most recent completed session."""

    def __init__(self, coordinator: ChargerCoordinator, charger_id: str) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator)
        self._charger_id = charger_id
        self._attr_unique_id = f"{coordinator.charger_id}_last_session_energy"
        self._attr_name = "Last Session Energy"
        self._attr_device_class = SensorDeviceClass.ENERGY
        self._attr_native_unit_of_measurement = UnitOfEnergy.WATT_HOUR
        self._attr_icon = "mdi:power-plug"

    @property
    def device_info(self) -> DeviceInfo:
        """Return device information."""
        return DeviceInfo(
            identifiers={(DOMAIN, self._charger_id)},
            name="Ratio EV Charger",
            manufacturer="Ratio",
            model="EV Charger",
        )

    @property
    def native_value(self) -> int | None:
        """Return totalChargingEnergy (Wh) of the newest session."""
        if self.coordinator.data is None:
            return None
        sessions = _get_sessions(self.coordinator.data)
        if not sessions:
            return None
        return _parse_energy(sessions[0].get("totalChargingEnergy"))

    @property
    def extra_state_attributes(self) -> dict:
        """Return identifying details of the reported session."""
        if self.coordinator.data is None:
            return {}
        sessions = _get_sessions(self.coordinator.data)
        if not sessions:
            return {}
        session = sessions[0]
        vehicle = session.get("vehicle") or {}
        attrs: dict = {"session_id": session.get("sessionId")}
        if vehicle.get("vehicleName"):
            attrs["vehicle_name"] = vehicle["vehicleName"]
        end_time = (session.get("end") or {}).get("time")
        if end_time:
            attrs["session_end"] = str(end_time)
        return attrs

    @property
    def available(self) -> bool:
        """Return if entity is available."""
        return self.coordinator.last_update_success


class RatioChargedEnergySensor(CoordinatorEntity, SensorEntity):
    """Total energy charged over the recent session-history window."""

    def __init__(self, coordinator: ChargerCoordinator, charger_id: str) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator)
        self._charger_id = charger_id
        self._attr_unique_id = f"{coordinator.charger_id}_charged_energy"
        self._attr_name = f"Charged Energy ({HISTORY_WINDOW_DAYS} days)"
        self._attr_device_class = SensorDeviceClass.ENERGY
        # TOTAL (not TOTAL_INCREASING): the rolling window can shrink when
        # sessions age out of the 90-day window.
        self._attr_state_class = SensorStateClass.TOTAL
        self._attr_native_unit_of_measurement = UnitOfEnergy.WATT_HOUR
        self._attr_icon = "mdi:counter"

    @property
    def device_info(self) -> DeviceInfo:
        """Return device information."""
        return DeviceInfo(
            identifiers={(DOMAIN, self._charger_id)},
            name="Ratio EV Charger",
            manufacturer="Ratio",
            model="EV Charger",
        )

    @property
    def native_value(self) -> int | None:
        """Return the summed totalChargingEnergy (Wh) of all sessions."""
        if self.coordinator.data is None:
            return None
        sessions = _get_sessions(self.coordinator.data)
        if not sessions:
            return None
        total = 0
        for session in sessions:
            energy = _parse_energy(session.get("totalChargingEnergy"))
            if energy is not None:
                total += energy
        return total

    @property
    def available(self) -> bool:
        """Return if entity is available."""
        return self.coordinator.last_update_success

