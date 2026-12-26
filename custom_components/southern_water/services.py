"""Actions for submitting Southern Water meter readings."""

import logging

import voluptuous as vol

from homeassistant.core import HomeAssistant, ServiceCall, callback
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import service
from homeassistant.helpers.aiohttp_client import async_create_clientsession

from .api import (
    SouthernWaterError,
    SouthernWaterSubmissionUnconfirmed,
    authenticate,
    submit_meter_reading,
)
from .const import DOMAIN

SERVICE_SUBMIT_READING = "submit_meter_reading"
LOGGER = logging.getLogger(__name__)


def _reading(value):
    if isinstance(value, bool):
        raise vol.Invalid("Reading must be a non-negative whole number")
    if isinstance(value, int):
        reading = value
    elif isinstance(value, float) and value.is_integer():
        reading = int(value)
    else:
        raise vol.Invalid("Reading must be a non-negative whole number")
    if reading < 0:
        raise vol.Invalid("Reading must be a non-negative whole number")
    return reading


@callback
def async_setup_services(hass: HomeAssistant) -> None:
    """Register the submission action."""

    async def async_submit_reading(call: ServiceCall) -> None:
        entry = hass.config_entries.async_get_entry(call.data["config_entry_id"])
        if (
            entry is None
            or entry.domain != DOMAIN
            or entry.entry_id not in hass.data.get(DOMAIN, {})
        ):
            raise ServiceValidationError("Select a loaded Southern Water integration")

        session = async_create_clientsession(hass, auto_cleanup=False)
        try:
            await authenticate(session, entry.data)
            await submit_meter_reading(session, entry.data, call.data["reading"])
        except SouthernWaterSubmissionUnconfirmed as err:
            LOGGER.warning(
                "Southern Water meter reading submission was not confirmed: %s", err
            )
            raise HomeAssistantError(
                "Submission could not be confirmed. Check Southern Water before retrying."
            ) from err
        except SouthernWaterError as err:
            raise HomeAssistantError(
                "Could not prepare or authenticate the meter reading submission."
            ) from err
        finally:
            session.detach()

    service.async_register_admin_service(
        hass,
        DOMAIN,
        SERVICE_SUBMIT_READING,
        async_submit_reading,
        schema=vol.Schema(
            {
                vol.Required("config_entry_id"): str,
                vol.Required("reading"): _reading,
            }
        ),
    )
