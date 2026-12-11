"""Switches: inference on/off for the server, and load/unload per model."""

from __future__ import annotations

import logging
from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .api import LlamaSwapError
from .coordinator import LlamaSwapConfigEntry, LlamaSwapCoordinator
from .entity import LlamaSwapEntity

_LOGGER = logging.getLogger(__name__)

PARALLEL_UPDATES = 0

# Model states that count as loaded (or on the way).
ON_STATES = ("ready", "starting")


async def async_setup_entry(
    hass: HomeAssistant,
    entry: LlamaSwapConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data
    async_add_entities([LlamaSwapInferenceSwitch(coordinator, "inference")])

    # One switch per configured model, added as the event stream reports them
    # (also after llama-swap's config is reloaded with new models).
    known: set[str] = set()

    @callback
    def _add_new_models() -> None:
        new = [mid for mid in coordinator.data.local_models if mid not in known]
        if new:
            known.update(new)
            async_add_entities(LlamaSwapModelSwitch(coordinator, mid) for mid in new)

    _add_new_models()
    entry.async_on_unload(coordinator.async_add_listener(_add_new_models))


class LlamaSwapInferenceSwitch(LlamaSwapEntity, SwitchEntity):
    """On while llama-swap accepts requests, off while it is paused."""

    @property
    def is_on(self) -> bool | None:
        paused = self.coordinator.data.paused
        return None if paused is None else not paused

    async def async_turn_on(self, **kwargs: Any) -> None:
        try:
            paused = await self.coordinator.client.resume()
        except LlamaSwapError as err:
            raise HomeAssistantError(f"Could not resume llama-swap: {err}") from err
        self.coordinator.set_paused(paused)

    async def async_turn_off(self, **kwargs: Any) -> None:
        # Pausing unloads every model and returns once they have stopped.
        try:
            paused = await self.coordinator.client.pause()
        except LlamaSwapError as err:
            raise HomeAssistantError(f"Could not pause llama-swap: {err}") from err
        self.coordinator.set_paused(paused)


class LlamaSwapModelSwitch(LlamaSwapEntity, SwitchEntity):
    """On while the model is loaded. Turning it on loads it, off unloads it."""

    _attr_icon = "mdi:brain"

    def __init__(self, coordinator: LlamaSwapCoordinator, model_id: str) -> None:
        super().__init__(coordinator, f"model_{model_id}")
        self._attr_translation_key = None
        self.model_id = model_id
        model = coordinator.data.local_models.get(model_id, {})
        self._attr_name = model.get("name") or model_id
        # Unlisted models are hidden in llama-swap's own UI; keep them off by default.
        self._attr_entity_registry_enabled_default = not model.get("unlisted", False)

    @property
    def _model(self) -> dict[str, Any] | None:
        return self.coordinator.data.local_models.get(self.model_id)

    @property
    def available(self) -> bool:
        # Unavailable once the model is removed from llama-swap's config.
        return super().available and self._model is not None

    @property
    def is_on(self) -> bool | None:
        model = self._model
        return None if model is None else model.get("state") in ON_STATES

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        model = self._model
        if model is None:
            return None
        attrs = {"model_id": self.model_id, "state": model.get("state")}
        for key in ("description", "context_length", "capabilities", "modalities"):
            if model.get(key):
                attrs[key] = model[key]
        return attrs

    async def async_turn_on(self, **kwargs: Any) -> None:
        if self.coordinator.data.paused:
            raise HomeAssistantError(
                "llama-swap inference is paused; turn the Inference switch on first"
            )
        # Loading can take minutes; the event stream reports when it is ready,
        # so don't hold the action call open for it.
        self.coordinator.config_entry.async_create_background_task(
            self.hass, self._load(), f"llama_swap load {self.model_id}"
        )

    async def _load(self) -> None:
        try:
            await self.coordinator.client.load_model(self.model_id)
        except LlamaSwapError as err:
            _LOGGER.error("Could not load %s: %s", self.model_id, err)

    async def async_turn_off(self, **kwargs: Any) -> None:
        try:
            await self.coordinator.client.unload_model(self.model_id)
        except LlamaSwapError as err:
            raise HomeAssistantError(f"Could not unload {self.model_id}: {err}") from err
