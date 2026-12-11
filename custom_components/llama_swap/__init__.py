"""The llama-swap integration."""

from __future__ import annotations

from homeassistant.const import CONF_URL, Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed, ConfigEntryNotReady
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import LlamaSwapAuthError, LlamaSwapClient, LlamaSwapError
from .const import CONF_API_KEY
from .coordinator import LlamaSwapConfigEntry, LlamaSwapCoordinator

PLATFORMS = [Platform.BUTTON, Platform.SELECT, Platform.SENSOR, Platform.SWITCH]


async def async_setup_entry(hass: HomeAssistant, entry: LlamaSwapConfigEntry) -> bool:
    """Set up llama-swap from a config entry."""
    client = LlamaSwapClient(
        async_get_clientsession(hass),
        entry.data[CONF_URL],
        entry.data.get(CONF_API_KEY),
    )
    try:
        version = await client.version()
    except LlamaSwapAuthError as err:
        raise ConfigEntryAuthFailed(str(err)) from err
    except LlamaSwapError as err:
        raise ConfigEntryNotReady(str(err)) from err

    coordinator = LlamaSwapCoordinator(hass, entry, client, version)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    coordinator.start_events()
    try:
        # Model switches come from the event stream's model list; models that
        # arrive later are still added when they do.
        await coordinator.async_wait_for_models()
    except TimeoutError:
        pass

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: LlamaSwapConfigEntry) -> bool:
    """Unload a config entry; the event task is cancelled with the entry."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
