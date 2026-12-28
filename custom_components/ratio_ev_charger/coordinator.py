"""DataUpdateCoordinator for fetching charger state."""

from __future__ import annotations

import asyncio
import logging
import time
from datetime import timedelta
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import RatioAPI

_LOGGER = logging.getLogger(__name__)


HISTORY_WINDOW_DAYS = 90
"""Session history is fetched for a rolling window of this many days."""

HISTORY_REFRESH_SECONDS = 15 * 60
"""Session history changes only when a charge session ends, so refetch at most
this often instead of on every 60 s status poll."""

HISTORY_MAX_PAGES = 20
"""Safety cap on session-history pagination."""


def _session_end_time(session: dict) -> int:
    """Return a session's end time as epoch seconds (times arrive as strings)."""
    try:
        return int(session.get("end", {}).get("time") or 0)
    except (TypeError, ValueError, AttributeError):
        return 0


class ChargerCoordinator(DataUpdateCoordinator):
    """Coordinator for polling charger state."""

    def __init__(
        self,
        hass: HomeAssistant,
        api: RatioAPI,
        user_id: str,
        charger_id: str,
        update_interval: int = 60,
    ) -> None:
        super().__init__(
            hass,
            _LOGGER,
            name="ratio_ev_charger",
            update_interval=timedelta(seconds=update_interval),
        )
        self.api = api
        self.user_id = user_id
        self.charger_id = charger_id
        self._history: dict[str, Any] | None = None
        self._history_attempted_at: float = 0.0

    async def async_refresh_after_command(self, delay: float = 15.0) -> None:
        """Refresh immediately and once more after the backend propagation delay.

        The Ratio cloud needs roughly 5-17 s to make a PUT visible to a
        subsequent GET, so the confirming refresh waits ~15 s.
        """
        await self.async_request_refresh()
        await asyncio.sleep(delay)
        await self.async_request_refresh()

    async def _async_update_data(self) -> Any:
        try:
            _LOGGER.debug(
                "Fetching charger status and user settings for user_id=%s, charger_id=%s",
                self.user_id,
                self.charger_id,
            )

            status_task = self.api.async_get_status(self.user_id, self.charger_id)
            settings_task = self.api.async_get_user_settings(self.user_id, self.charger_id)
            status, settings = await asyncio.gather(status_task, settings_task)

            merged = {
                "status": status,
                "settings": settings,
                "history": await self._async_fetch_history_if_due(),
            }

            _LOGGER.debug("Successfully fetched charger status and user settings")
            return merged
        except Exception as err:
            _LOGGER.error("Failed to fetch charger status or settings: %s", err)
            raise UpdateFailed(f"Error fetching charger status or settings: {err}") from err

    async def _async_fetch_history_if_due(self) -> dict[str, Any] | None:
        """Return cached session history, refetching at most HISTORY_REFRESH_SECONDS
        after the last *attempt* (so a persistently failing endpoint backs off
        instead of retrying on every poll).

        History failures never fail the main status/settings refresh; the
        cached value (or None on first run) is returned instead.
        """
        if time.monotonic() - self._history_attempted_at < HISTORY_REFRESH_SECONDS:
            return self._history

        self._history_attempted_at = time.monotonic()
        try:
            sessions = await self._async_fetch_history()
            self._history = {
                "sessions": sessions,
                "fetched_at": time.time(),
                "window_days": HISTORY_WINDOW_DAYS,
            }
            _LOGGER.debug("Fetched %d session(s) from history", len(sessions))
        except Exception as err:
            _LOGGER.warning("Failed to fetch session history: %s", err)

        return self._history

    async def _async_fetch_history(self) -> list[dict[str, Any]]:
        """Fetch completed charge sessions, following pagination."""
        begin = int(time.time()) - HISTORY_WINDOW_DAYS * 86400
        sessions: list[dict[str, Any]] = []
        next_token: str | None = None

        for _ in range(HISTORY_MAX_PAGES):
            data = await self.api.async_get_session_history(
                self.user_id, begin, self.charger_id, next_token
            )
            if isinstance(data, dict):
                sessions.extend(
                    s for s in (data.get("chargeSessions") or []) if isinstance(s, dict)
                )
                next_token = data.get("nextToken")
            if not next_token:
                break
        else:
            _LOGGER.warning(
                "Session history truncated after %d pages (more pages pending)",
                HISTORY_MAX_PAGES,
            )

        # Newest session first, so sensors can simply take sessions[0].
        sessions.sort(key=_session_end_time, reverse=True)
        return sessions
