"""Southern Water integration."""

from datetime import timedelta
import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.aiohttp_client import async_create_clientsession
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import SouthernWaterAuthError, SouthernWaterError, authenticate, fetch_history
from .const import CONF_EMAIL, CONF_PASSWORD, DOMAIN

LOGGER = logging.getLogger(__name__)
PLATFORMS = ["sensor"]


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up usage polling."""

    async def async_update():
        if CONF_EMAIL not in entry.data or CONF_PASSWORD not in entry.data:
            raise ConfigEntryAuthFailed("Southern Water credentials required")
        session = async_create_clientsession(hass, auto_cleanup=False)
        try:
            await authenticate(session, entry.data)
            return await fetch_history(session, entry.data)
        except SouthernWaterAuthError as err:
            raise ConfigEntryAuthFailed("Southern Water authentication rejected") from err
        except SouthernWaterError as err:
            raise UpdateFailed("Could not retrieve Southern Water usage") from err
        finally:
            session.detach()

    coordinator = DataUpdateCoordinator(
        hass,
        LOGGER,
        name=DOMAIN,
        update_method=async_update,
        update_interval=timedelta(hours=12),
    )
    await coordinator.async_config_entry_first_refresh()
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload the integration."""
    if await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        hass.data[DOMAIN].pop(entry.entry_id)
        return True
    return False
