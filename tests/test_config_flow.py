"""Tests for credential setup and cookie-entry reauthentication."""

import importlib.util
from pathlib import Path
import sys
import types
import unittest
from unittest.mock import AsyncMock, patch

COMPONENT = Path(__file__).resolve().parents[1] / "custom_components" / "southern_water"


class FakeFlow:
    def __init_subclass__(cls, **kwargs):
        super().__init_subclass__()

    async def async_set_unique_id(self, unique_id):
        self.unique_id = unique_id

    def _abort_if_unique_id_configured(self):
        pass

    def async_create_entry(self, **kwargs):
        return {"type": "create_entry", **kwargs}

    def async_show_form(self, **kwargs):
        return {"type": "form", **kwargs}

    def async_update_reload_and_abort(self, entry, **kwargs):
        return {"type": "update_entry", "entry": entry, **kwargs}

    def _get_reauth_entry(self):
        return self.entry

    def _get_reconfigure_entry(self):
        return self.entry


class AuthError(Exception):
    pass


class ApiError(Exception):
    pass


class NoMetersError(ApiError):
    pass


class TestConfigFlow(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        package = types.ModuleType("test_southern_water_flow")
        package.__path__ = [str(COMPONENT)]
        api = types.ModuleType("test_southern_water_flow.api")
        api.SouthernWaterAuthError = AuthError
        api.SouthernWaterError = ApiError
        api.SouthernWaterNoMetersError = NoMetersError
        api.authenticate = AsyncMock()
        api.discover_meters = AsyncMock()
        api.fetch_history = AsyncMock()
        config_entries = types.ModuleType("homeassistant.config_entries")
        config_entries.ConfigFlow = FakeFlow
        homeassistant = types.ModuleType("homeassistant")
        homeassistant.config_entries = config_entries
        helpers = types.ModuleType("homeassistant.helpers")
        selector = types.ModuleType("homeassistant.helpers.selector")
        selector.TextSelector = lambda config: config
        selector.TextSelectorConfig = lambda **kwargs: kwargs
        selector.TextSelectorType = types.SimpleNamespace(PASSWORD="password")
        helpers.selector = selector
        aiohttp_client = types.ModuleType("homeassistant.helpers.aiohttp_client")
        aiohttp_client.async_create_clientsession = lambda *args, **kwargs: None
        vol = types.ModuleType("voluptuous")
        vol.Schema = lambda value: value
        vol.Required = lambda value, **kwargs: value
        vol.In = lambda value: value
        self.modules = patch.dict(sys.modules, {
            "test_southern_water_flow": package,
            "test_southern_water_flow.api": api,
            "homeassistant": homeassistant,
            "homeassistant.config_entries": config_entries,
            "homeassistant.helpers": helpers,
            "homeassistant.helpers.selector": selector,
            "homeassistant.helpers.aiohttp_client": aiohttp_client,
            "voluptuous": vol,
        })
        self.modules.start()
        self.addCleanup(self.modules.stop)
        for name in ("const", "config_flow"):
            spec = importlib.util.spec_from_file_location(
                f"test_southern_water_flow.{name}", COMPONENT / f"{name}.py"
            )
            module = importlib.util.module_from_spec(spec)
            sys.modules[spec.name] = module
            spec.loader.exec_module(module)
            if name == "config_flow":
                self.module = module
                self.flow = module.SouthernWaterConfigFlow()
        self.credentials = {"email": "user@example.test", "password": "secret"}
        self.meter = {
            "contract_account_number": "0001",
            "contract_id": "002",
            "meter_category": "TEST",
            "meter_id": "0003",
        }
        self.flow._authenticate_and_discover = AsyncMock(return_value=[self.meter])
        self.flow._validate_meter = AsyncMock()

    async def test_single_meter_creates_entry_with_credentials(self):
        result = await self.flow.async_step_user(self.credentials)
        self.assertEqual(result["type"], "create_entry")
        self.assertEqual(result["data"], {**self.credentials, **self.meter})
        self.assertEqual(self.flow.unique_id, "0003")
        self.flow._validate_meter.assert_awaited_once_with(result["data"])

    async def test_multiple_meters_prompt_for_selection(self):
        other = {**self.meter, "meter_id": "0004"}
        self.flow._authenticate_and_discover.return_value = [self.meter, other]
        result = await self.flow.async_step_user(self.credentials)
        self.assertEqual(result["step_id"], "meter")
        result = await self.flow.async_step_meter({"meter": "1"})
        self.assertEqual(result["data"]["meter_id"], "0004")

    async def test_reauth_replaces_legacy_cookie_and_retains_meter(self):
        self.flow.entry = types.SimpleNamespace(data={**self.meter, "cookie": "old"})
        result = await self.flow.async_step_reauth_confirm(self.credentials)
        self.assertEqual(result["type"], "update_entry")
        self.assertEqual(result["data"], {**self.credentials, **self.meter})
        self.assertNotIn("cookie", result["data"])

    async def test_reauth_rejects_an_account_without_existing_meter(self):
        self.flow.entry = types.SimpleNamespace(data={**self.meter, "meter_id": "other"})
        result = await self.flow.async_step_reauth_confirm(self.credentials)
        self.assertEqual(result["errors"]["base"], "meter_not_found")
        self.flow._validate_meter.assert_not_awaited()

    async def test_wrong_credentials_show_error(self):
        self.flow._authenticate_and_discover.side_effect = AuthError()
        result = await self.flow.async_step_user(self.credentials)
        self.assertEqual(result["errors"]["base"], "invalid_auth")

    async def test_reconfigure_updates_existing_meter_credentials(self):
        self.flow.entry = types.SimpleNamespace(data=self.meter)
        result = await self.flow.async_step_reconfigure(self.credentials)
        self.assertEqual(result["type"], "update_entry")
        self.assertEqual(result["data"], {**self.credentials, **self.meter})

    async def test_discovery_detaches_session_on_auth_failure(self):
        session = types.SimpleNamespace(detach=unittest.mock.Mock())
        self.flow.hass = object()
        with (
            patch.object(self.module, "async_create_clientsession", return_value=session),
            patch.object(self.module, "authenticate", AsyncMock(side_effect=AuthError())),
        ):
            with self.assertRaises(AuthError):
                await type(self.flow)._authenticate_and_discover(self.flow, self.credentials)
        session.detach.assert_called_once_with()


if __name__ == "__main__":
    unittest.main()
