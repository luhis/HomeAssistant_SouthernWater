"""Configure Southern Water."""

import voluptuous as vol

from homeassistant import config_entries
from homeassistant.helpers import selector
from homeassistant.helpers.aiohttp_client import async_create_clientsession

from .api import SouthernWaterAuthError, SouthernWaterError, fetch_history
from .const import (
    CONF_CONTRACT_ACCOUNT,
    CONF_CONTRACT_ID,
    CONF_COOKIE,
    CONF_METER_CATEGORY,
    CONF_METER_ID,
    DOMAIN,
)

FIELDS = (
    CONF_CONTRACT_ACCOUNT,
    CONF_CONTRACT_ID,
    CONF_METER_CATEGORY,
    CONF_METER_ID,
    CONF_COOKIE,
)


def _schema(defaults=None):
    defaults = defaults or {}
    return vol.Schema(
        {
            vol.Required(key, default=defaults.get(key, "")): (
                selector.TextSelector(
                    selector.TextSelectorConfig(type=selector.TextSelectorType.PASSWORD)
                )
                if key == CONF_COOKIE
                else str
            )
            for key in FIELDS
        }
    )


class SouthernWaterConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Set up a Southern Water meter."""

    VERSION = 1

    async def _validate(self, user_input):
        if any(not user_input[key].strip() for key in FIELDS):
            return "invalid_input"
        session = async_create_clientsession(self.hass, auto_cleanup=False)
        try:
            await fetch_history(session, user_input)
        except SouthernWaterAuthError:
            return "invalid_auth"
        except SouthernWaterError:
            return "cannot_connect"
        finally:
            session.detach()
        return None

    async def async_step_user(self, user_input=None):
        errors = {}
        if user_input is not None:
            error = await self._validate(user_input)
            if error is None:
                await self.async_set_unique_id(user_input[CONF_METER_ID])
                self._abort_if_unique_id_configured()
                return self.async_create_entry(title="Southern Water", data=user_input)
            errors["base"] = error
        return self.async_show_form(
            step_id="user", data_schema=_schema(), errors=errors
        )

    async def async_step_reconfigure(self, user_input=None):
        entry = self._get_reconfigure_entry()
        errors = {}
        if user_input is not None:
            error = await self._validate(user_input)
            if error is None:
                await self.async_set_unique_id(user_input[CONF_METER_ID])
                self._abort_if_unique_id_mismatch()
                return self.async_update_reload_and_abort(entry, data=user_input)
            errors["base"] = error
        # Do not put an existing cookie back into a form.
        defaults = {key: entry.data[key] for key in FIELDS if key != CONF_COOKIE}
        return self.async_show_form(
            step_id="reconfigure", data_schema=_schema(defaults), errors=errors
        )

    async def async_step_reauth(self, entry_data):
        """Start reauthentication after a cookie is rejected."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(self, user_input=None):
        entry = self._get_reauth_entry()
        errors = {}
        if user_input is not None:
            data = {**entry.data, CONF_COOKIE: user_input[CONF_COOKIE]}
            error = await self._validate(data)
            if error is None:
                return self.async_update_reload_and_abort(entry, data=data)
            errors["base"] = error
        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_COOKIE): selector.TextSelector(
                        selector.TextSelectorConfig(
                            type=selector.TextSelectorType.PASSWORD
                        )
                    )
                }
            ),
            errors=errors,
        )
