"""Tests for the meter reading submission action."""

import importlib.util
from pathlib import Path
import sys
import types
import unittest
from unittest.mock import AsyncMock, Mock, patch

COMPONENT = Path(__file__).resolve().parents[1] / "custom_components" / "southern_water"


class Invalid(Exception):
    pass


class HomeAssistantError(Exception):
    pass


class ServiceValidationError(HomeAssistantError):
    pass


class ApiError(Exception):
    pass


class SubmissionUnconfirmed(ApiError):
    pass


class TestServices(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        package = types.ModuleType("test_southern_water_service")
        package.__path__ = [str(COMPONENT)]
        api = types.ModuleType("test_southern_water_service.api")
        api.SouthernWaterError = ApiError
        api.SouthernWaterSubmissionUnconfirmed = SubmissionUnconfirmed
        api.authenticate = AsyncMock()
        api.submit_meter_reading = AsyncMock()
        self.api = api
        vol = types.ModuleType("voluptuous")
        vol.Invalid = Invalid
        vol.Required = lambda value: value
        vol.Schema = lambda value: value
        homeassistant = types.ModuleType("homeassistant")
        core = types.ModuleType("homeassistant.core")
        core.HomeAssistant = object
        core.ServiceCall = object
        core.callback = lambda func: func
        exceptions = types.ModuleType("homeassistant.exceptions")
        exceptions.HomeAssistantError = HomeAssistantError
        exceptions.ServiceValidationError = ServiceValidationError
        helpers = types.ModuleType("homeassistant.helpers")
        service = types.ModuleType("homeassistant.helpers.service")
        service.async_register_admin_service = Mock()
        helpers.service = service
        aiohttp_client = types.ModuleType("homeassistant.helpers.aiohttp_client")
        self.session = types.SimpleNamespace(detach=Mock())
        aiohttp_client.async_create_clientsession = Mock(return_value=self.session)
        modules = {
            "test_southern_water_service": package,
            "test_southern_water_service.api": api,
            "voluptuous": vol,
            "homeassistant": homeassistant,
            "homeassistant.core": core,
            "homeassistant.exceptions": exceptions,
            "homeassistant.helpers": helpers,
            "homeassistant.helpers.service": service,
            "homeassistant.helpers.aiohttp_client": aiohttp_client,
        }
        self.modules = patch.dict(sys.modules, modules)
        self.modules.start()
        self.addCleanup(self.modules.stop)
        for name in ("const", "services"):
            spec = importlib.util.spec_from_file_location(
                f"test_southern_water_service.{name}", COMPONENT / f"{name}.py"
            )
            module = importlib.util.module_from_spec(spec)
            sys.modules[spec.name] = module
            spec.loader.exec_module(module)
            if name == "services":
                self.module = module
        self.entry = types.SimpleNamespace(
            domain="southern_water", entry_id="entry", data={"meter_id": "0003"}
        )
        self.hass = types.SimpleNamespace(
            config_entries=types.SimpleNamespace(async_get_entry=Mock(return_value=self.entry)),
            data={"southern_water": {"entry": object()}},
        )
        self.module.async_setup_services(self.hass)
        self.handler = service.async_register_admin_service.call_args.args[3]
        self.call = types.SimpleNamespace(data={"config_entry_id": "entry", "reading": 258})

    async def test_registered_action_authenticates_and_submits(self):
        await self.handler(self.call)
        self.api.authenticate.assert_awaited_once_with(self.session, self.entry.data)
        self.api.submit_meter_reading.assert_awaited_once_with(
            self.session, self.entry.data, 258
        )
        self.session.detach.assert_called_once_with()

    async def test_unloaded_entry_does_not_submit(self):
        self.hass.data["southern_water"].clear()
        with self.assertRaises(ServiceValidationError):
            await self.handler(self.call)
        self.api.submit_meter_reading.assert_not_awaited()

    async def test_unconfirmed_submission_requires_check_before_retry(self):
        self.api.submit_meter_reading.side_effect = SubmissionUnconfirmed("HTTP 500")
        with self.assertLogs("test_southern_water_service.services", level="WARNING") as logs:
            with self.assertRaisesRegex(HomeAssistantError, "Check Southern Water before retrying"):
                await self.handler(self.call)
        self.assertIn("HTTP 500", logs.output[0])
        self.assertNotIn("0003", logs.output[0])
        self.session.detach.assert_called_once_with()

    async def test_auth_failure_does_not_submit(self):
        self.api.authenticate.side_effect = ApiError()
        with self.assertRaises(HomeAssistantError):
            await self.handler(self.call)
        self.api.submit_meter_reading.assert_not_awaited()
        self.session.detach.assert_called_once_with()

    def test_reading_validation_rejects_fraction_and_invalid_values(self):
        for invalid in (-1, 1.5, True, "258", float("nan")):
            with self.subTest(value=invalid), self.assertRaises(Invalid):
                self.module._reading(invalid)
        self.assertEqual(self.module._reading(258.0), 258)
        self.assertEqual(self.module._reading(0), 0)


if __name__ == "__main__":
    unittest.main()
