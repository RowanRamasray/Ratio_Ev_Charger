"""Shared helpers used by multiple platforms of the Ratio EV Charger integration."""

from __future__ import annotations

# chargingState values that mean the charger is actively delivering power
# (also includes ventilation and EVSE-paused states seen on Ratio firmware).
ACTIVE_CHARGING_STATES = ("charging", "chargingwithventilation")
PAUSED_CHARGING_STATES = ("pausedbyevse",)


def get_indicators(data: dict) -> dict:
    """Return the chargerStatus indicators dict from coordinator data."""
    status = data.get("status", data)
    return status.get("chargerStatus", {}).get("indicators", {}) or {}
