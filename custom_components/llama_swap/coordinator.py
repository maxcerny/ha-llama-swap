"""Coordinator: polls stats and listens to llama-swap's event stream."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field, replace
import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import LlamaSwapAuthError, LlamaSwapClient, LlamaSwapError
from .const import DOMAIN, EVENTS_RECONNECT_DELAY, SCAN_INTERVAL

_LOGGER = logging.getLogger(__name__)

type LlamaSwapConfigEntry = ConfigEntry[LlamaSwapCoordinator]


def _profile_name(profile: Any) -> str:
    """A profile is listed as {"id", "description", "pins"}; the id is its name."""
    return str(profile.get("id", "")) if isinstance(profile, dict) else str(profile)


@dataclass(frozen=True)
class LlamaSwapData:
    """Everything the entities read."""

    paused: bool | None = None
    # From the event stream: every configured model with its state.
    models: list[dict[str, Any]] = field(default_factory=list)
    stats: dict[str, Any] = field(default_factory=dict)
    metrics: dict[str, float] = field(default_factory=dict)
    profiles: list[str] = field(default_factory=list)
    active_profile: str | None = None

    @property
    def local_models(self) -> dict[str, dict[str, Any]]:
        """Configured models served by this llama-swap (not peers), by id."""
        return {m["id"]: m for m in self.models if "id" in m and not m.get("peerID")}

    @property
    def active_models(self) -> list[dict[str, Any]]:
        """Local models that are not stopped."""
        return [
            m for m in self.local_models.values() if m.get("state") not in (None, "stopped")
        ]


class LlamaSwapCoordinator(DataUpdateCoordinator[LlamaSwapData]):
    """Holds llama-swap's state for one server."""

    config_entry: LlamaSwapConfigEntry

    def __init__(
        self,
        hass: HomeAssistant,
        entry: LlamaSwapConfigEntry,
        client: LlamaSwapClient,
        version: dict[str, Any],
    ) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=SCAN_INTERVAL,
        )
        self.client = client
        self.version = version
        self._events_task: asyncio.Task | None = None
        self._events_connected = False

    async def _async_update_data(self) -> LlamaSwapData:
        current = self.data or LlamaSwapData()
        try:
            stats, metrics, profiles = await asyncio.gather(
                self.client.stats(), self.client.metrics(), self.client.profiles()
            )
            models = current.models
            if not self._events_connected:
                # Without the stream, mark the running ones from /running so
                # model states still update; the full list comes from the stream.
                running = {r["model"]: r for r in await self.client.running()}
                known = {m["id"] for m in models if "id" in m}
                models = [
                    {**m, "state": running[m["id"]]["state"] if m["id"] in running else "stopped"}
                    for m in models
                    if "id" in m
                ] + [
                    {"id": mid, "name": r.get("name"), "state": r["state"]}
                    for mid, r in running.items()
                    if mid not in known
                ]
        except LlamaSwapAuthError as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except LlamaSwapError as err:
            raise UpdateFailed(str(err)) from err
        return replace(
            current,
            stats=stats,
            metrics=metrics,
            models=models,
            profiles=[_profile_name(p) for p in profiles.get("profiles") or []],
            active_profile=profiles.get("active"),
        )

    async def async_wait_for_models(self, timeout: float = 10) -> None:
        """Give the event stream a moment to deliver the model list."""
        async with asyncio.timeout(timeout):
            while not (self.data and self.data.models):
                await asyncio.sleep(0.2)

    def start_events(self) -> None:
        """Start listening to the event stream in the background."""
        self._events_task = self.config_entry.async_create_background_task(
            self.hass, self._events_loop(), f"{DOMAIN} event stream"
        )

    async def _events_loop(self) -> None:
        while True:
            try:
                async for kind, data in self.client.events():
                    self._events_connected = True
                    self._handle_event(kind, data)
                _LOGGER.debug("llama-swap event stream ended, reconnecting")
            except LlamaSwapAuthError:
                _LOGGER.error("llama-swap rejected the API key on the event stream")
                return
            except LlamaSwapError as err:
                _LOGGER.debug("llama-swap event stream: %s", err)
            self._events_connected = False
            await asyncio.sleep(EVENTS_RECONNECT_DELAY)

    def _handle_event(self, kind: str, data: Any) -> None:
        current = self.data or LlamaSwapData()
        if kind == "pauseChanged" and isinstance(data, dict):
            new = replace(current, paused=bool(data.get("paused")))
        elif kind == "modelStatus" and isinstance(data, list):
            new = replace(current, models=data)
        elif kind == "profileChanged" and isinstance(data, dict):
            new = replace(current, active_profile=data.get("active"))
        else:
            return
        if new != current:
            self.async_set_updated_data(new)

    def set_paused(self, paused: bool) -> None:
        """Apply a pause state returned by a pause/resume call."""
        current = self.data or LlamaSwapData()
        if current.paused != paused:
            self.async_set_updated_data(replace(current, paused=paused))
