"""Tests for the usage request without Home Assistant."""

import importlib.util
from pathlib import Path
import sys
import types
import unittest
from unittest.mock import patch

COMPONENT = Path(__file__).resolve().parents[1] / "custom_components" / "southern_water"


class FakeClientError(Exception):
    pass


class Response:
    def __init__(self, status, payload=None):
        self.status = status
        self.payload = payload

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        pass

    def raise_for_status(self):
        if self.status >= 400:
            raise FakeClientError("URL containing account details")

    async def json(self):
        return self.payload


class Session:
    def __init__(self, response):
        self.response = response
        self.request = None

    def get(self, url, **kwargs):
        self.request = (url, kwargs)
        return self.response


class TestApi(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        package = types.ModuleType("test_southern_water")
        package.__path__ = [str(COMPONENT)]
        aiohttp = types.ModuleType("aiohttp")
        aiohttp.ClientError = FakeClientError
        self.modules = patch.dict(
            sys.modules, {"test_southern_water": package, "aiohttp": aiohttp}
        )
        self.modules.start()
        self.addCleanup(self.modules.stop)
        for name in ("const", "history", "api"):
            spec = importlib.util.spec_from_file_location(
                f"test_southern_water.{name}", COMPONENT / f"{name}.py"
            )
            module = importlib.util.module_from_spec(spec)
            sys.modules[spec.name] = module
            spec.loader.exec_module(module)
            if name == "api":
                self.api = module
        self.config = {
            "contract_account_number": "0001",
            "contract_id": "002",
            "meter_category": "TEST",
            "meter_id": "0003",
            "cookie": "session=example",
        }

    async def test_sends_cookie_and_preserves_query_values(self):
        session = Session(Response(200, {"result": {"items": []}}))
        self.assertIsNone(await self.api.fetch_history(session, self.config))
        url, request = session.request
        self.assertTrue(url.startswith("https://www.southernwater.co.uk/"))
        self.assertEqual(request["headers"]["Cookie"], "session=example")
        self.assertEqual(request["params"]["ContractAccountNumber"], "0001")
        self.assertEqual(request["params"]["MeterId"], "0003")
        self.assertFalse(request["allow_redirects"])

    async def test_rejected_cookie_and_redirect(self):
        for status in (302, 401, 403):
            with self.subTest(status=status):
                with self.assertRaises(self.api.SouthernWaterAuthError):
                    await self.api.fetch_history(Session(Response(status)), self.config)

    async def test_other_errors_do_not_expose_request(self):
        for response in (Response(500), Response(200, {"error": "bad"})):
            with self.subTest(status=response.status):
                with self.assertRaises(self.api.SouthernWaterError) as caught:
                    await self.api.fetch_history(Session(response), self.config)
                self.assertNotIn("account", str(caught.exception))
                self.assertTrue(caught.exception.__suppress_context__)


if __name__ == "__main__":
    unittest.main()
