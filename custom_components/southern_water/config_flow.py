"""Configure Southern Water."""

import voluptuous as vol

from homeassistant import config_entries
from homeassistant.helpers import selector
from homeassistant.helpers.aiohttp_client import async_create_clientsession

from .api import (
    SouthernWaterAuthError,
    SouthernWaterError,
    SouthernWaterNoMetersError,
    authenticate,
    discover_meters,
    fetch_history,
)
from .const import (
    CONF_CONTRACT_ACCOUNT,
    CONF_EMAIL,
    CONF_METER_ID,
    CONF_PASSWORD,
    DOMAIN,
)


def _schema(default_email=""):
    return vol.Schema(
        {
            vol.Required(CONF_EMAIL, default=default_email): str,
            vol.Required(CONF_PASSWORD): selector.TextSelector(
                selector.TextSelectorConfig(type=selector.TextSelectorType.PASSWORD)
            ),
        }
    )


class SouthernWaterConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Set up a Southern Water meter."""

    VERSION = 1

    async def _authenticate_and_discover(self, credentials):
        session = async_create_clientsession(self.hass, auto_cleanup=False)
        try:
            await authenticate(session, credentials)
            return await discover_meters(session)
        finally:
            session.detach()

    async def _validate_meter(self, data):
        session = async_create_clientsession(self.hass, auto_cleanup=False)
        try:
            await authenticate(session, data)
            await fetch_history(session, data)
        finally:
            session.detach()

    async def async_step_user(self, user_input=None):
        errors = {}
        if user_input is not None:
            if not all(user_input[key].strip() for key in (CONF_EMAIL, CONF_PASSWORD)):
                errors["base"] = "invalid_input"
            else:
                try:
                    meters = await self._authenticate_and_discover(user_input)
                    self._credentials = user_input
                    self._meters = meters
                    if len(meters) == 1:
                        return await self._finish_setup(meters[0])
                    return await self.async_step_meter()
                except SouthernWaterAuthError:
                    errors["base"] = "invalid_auth"
                except SouthernWaterNoMetersError:
                    errors["base"] = "no_meters"
                except SouthernWaterError:
                    errors["base"] = "cannot_connect"
        return self.async_show_form(
            step_id="user", data_schema=_schema(), errors=errors
        )

    async def async_step_meter(self, user_input=None):
        errors = {}
        if user_input is not None:
            try:
                return await self._finish_setup(self._meters[int(user_input["meter"])])
            except SouthernWaterAuthError:
                errors["base"] = "invalid_auth"
            except SouthernWaterError:
                errors["base"] = "cannot_connect"
        choices = {
            str(index): (
                f"Meter ...{meter[CONF_METER_ID][-4:]} "
                f"(account ...{meter[CONF_CONTRACT_ACCOUNT][-4:]}, {index + 1})"
            )
            for index, meter in enumerate(self._meters)
        }
        return self.async_show_form(
            step_id="meter",
            data_schema=vol.Schema({vol.Required("meter"): vol.In(choices)}),
            errors=errors,
        )

    async def _finish_setup(self, meter):
        data = {**self._credentials, **meter}
        await self._validate_meter(data)
        await self.async_set_unique_id(meter[CONF_METER_ID])
        self._abort_if_unique_id_configured()
        return self.async_create_entry(title="Southern Water", data=data)

    async def async_step_reauth(self, entry_data):
        """Start reauthentication, including migration of cookie-based entries."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(self, user_input=None):
        return await self._credentials_step(
            "reauth_confirm", self._get_reauth_entry(), user_input
        )

    async def async_step_reconfigure(self, user_input=None):
        return await self._credentials_step(
            "reconfigure", self._get_reconfigure_entry(), user_input
        )

    async def _credentials_step(self, step_id, entry, user_input):
        errors = {}
        if user_input is not None:
            if not all(user_input[key].strip() for key in (CONF_EMAIL, CONF_PASSWORD)):
                errors["base"] = "invalid_input"
            else:
                try:
                    meters = await self._authenticate_and_discover(user_input)
                    meter = next(
                        (
                            item
                            for item in meters
                            if item[CONF_METER_ID] == entry.data[CONF_METER_ID]
                        ),
                        None,
                    )
                    if meter is None:
                        errors["base"] = "meter_not_found"
                    else:
                        data = {**user_input, **meter}
                        await self._validate_meter(data)
                        return self.async_update_reload_and_abort(entry, data=data)
                except SouthernWaterAuthError:
                    errors["base"] = "invalid_auth"
                except SouthernWaterNoMetersError:
                    errors["base"] = "no_meters"
                except SouthernWaterError:
                    errors["base"] = "cannot_connect"
        return self.async_show_form(
            step_id=step_id,
            data_schema=_schema(entry.data.get(CONF_EMAIL, "")),
            errors=errors,
        )
