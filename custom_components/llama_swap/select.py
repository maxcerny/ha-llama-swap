"""Select for llama-swap's active profile (only when profiles are configured)."""

from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .api import LlamaSwapError
from .coordinator import LlamaSwapConfigEntry
from .entity import LlamaSwapEntity

PARALLEL_UPDATES = 1

# Option for "no profile active".
NO_PROFILE = "none"


async def async_setup_entry(
    hass: HomeAssistant,
    entry: LlamaSwapConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data
    added = False

    @callback
    def _add_when_profiles_exist() -> None:
        nonlocal added
        if not added and coordinator.data.profiles:
            added = True
            async_add_entities([LlamaSwapProfileSelect(coordinator, "profile")])

    _add_when_profiles_exist()
    entry.async_on_unload(coordinator.async_add_listener(_add_when_profiles_exist))


class LlamaSwapProfileSelect(LlamaSwapEntity, SelectEntity):
    """The profile llama-swap routes with."""

    @property
    def options(self) -> list[str]:
        return [NO_PROFILE, *self.coordinator.data.profiles]

    @property
    def current_option(self) -> str | None:
        return self.coordinator.data.active_profile or NO_PROFILE

    async def async_select_option(self, option: str) -> None:
        try:
            await self.coordinator.client.set_profile(
                None if option == NO_PROFILE else option
            )
        except LlamaSwapError as err:
            raise HomeAssistantError(f"Could not switch profile: {err}") from err
        await self.coordinator.async_request_refresh()
