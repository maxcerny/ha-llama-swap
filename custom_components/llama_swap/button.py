"""Button to unload every model."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .api import LlamaSwapError
from .coordinator import LlamaSwapConfigEntry
from .entity import LlamaSwapEntity

PARALLEL_UPDATES = 1


async def async_setup_entry(
    hass: HomeAssistant,
    entry: LlamaSwapConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities([LlamaSwapUnloadButton(entry.runtime_data, "unload_all")])


class LlamaSwapUnloadButton(LlamaSwapEntity, ButtonEntity):
    """Frees the GPU now; the next request loads a model again."""

    async def async_press(self) -> None:
        try:
            await self.coordinator.client.unload_all()
        except LlamaSwapError as err:
            raise HomeAssistantError(f"Could not unload models: {err}") from err
