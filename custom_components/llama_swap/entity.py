"""Base entity for llama-swap."""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import LlamaSwapCoordinator


class LlamaSwapEntity(CoordinatorEntity[LlamaSwapCoordinator]):
    """An entity on the llama-swap service device."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: LlamaSwapCoordinator, key: str) -> None:
        super().__init__(coordinator)
        entry = coordinator.config_entry
        self._attr_unique_id = f"{entry.entry_id}_{key}"
        self._attr_translation_key = key
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name="llama-swap",
            manufacturer="llama-swap",
            model="Model swapper",
            sw_version=coordinator.version.get("version"),
            configuration_url=coordinator.client.url,
            entry_type=DeviceEntryType.SERVICE,
        )
