"""Tests for Southern Water login, meter discovery and usage."""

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


class CookieJar:
    def __init__(self, token):
        self.token = token

    def filter_cookies(self, url):
        return {"XSRF-TOKEN": types.SimpleNamespace(value=self.token)} if self.token else {}


class Session:
    def __init__(self, responses, token="test%2Btoken"):
        self.responses = iter(responses)
        self.cookie_jar = CookieJar(token)
        self.requests = []

    def request(self, method, url, **kwargs):
        self.requests.append((method, url, kwargs))
        return next(self.responses)


class TestApi(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        package = types.ModuleType("test_southern_water")
        package.__path__ = [str(COMPONENT)]
        aiohttp = types.ModuleType("aiohttp")
        aiohttp.ClientError = FakeClientError
        yarl = types.ModuleType("yarl")
        yarl.URL = str
        self.modules = patch.dict(
            sys.modules,
            {"test_southern_water": package, "aiohttp": aiohttp, "yarl": yarl},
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
            "email": "user@example.test",
            "password": "example-password",
            "contract_account_number": "0001",
            "contract_id": "002",
            "meter_category": "TEST",
            "meter_id": "0003",
        }

    async def test_login_then_usage_sends_decoded_xsrf_and_preserves_identifiers(self):
        class LoginSession(Session):
            def request(self, method, url, **kwargs):
                response = super().request(method, url, **kwargs)
                if method == "POST":
                    self.cookie_jar.token = "test%2Btoken"
                return response

        session = LoginSession(
            [
                Response(200, {"result": {"businessPartnerNumber": "123"}}),
                Response(200, {"result": {"items": []}}),
            ],
            token=None,
        )
        await self.api.authenticate(session, self.config)
        self.assertIsNone(await self.api.fetch_history(session, self.config))
        method, url, request = session.requests[0]
        self.assertEqual(method, "POST")
        self.assertTrue(url.endswith("/login/customer-login"))
        self.assertEqual(request["json"], {
            "emailId": "user@example.test", "password": "example-password",
        })
        self.assertNotIn("X-XSRF-TOKEN", request["headers"])
        method, url, request = session.requests[1]
        self.assertEqual(method, "GET")
        self.assertEqual(request["headers"]["X-XSRF-TOKEN"], "test+token")
        self.assertEqual(request["params"]["ContractAccountNumber"], "0001")
        self.assertEqual(request["params"]["MeterId"], "0003")
        self.assertFalse(request["allow_redirects"])

    async def test_discover_active_meters_across_accounts(self):
        session = Session([
            Response(200, {"result": {"contractAccounts": ["0001", "0002"]}}),
            Response(200, {"result": {"contracts": [
                {"contractId": "002", "isPropertyActive": True},
                {"contractId": "old", "isPropertyActive": False},
            ]}}),
            Response(200, {"meters": [
                {"number": "0003", "category": "TEST", "isActive": True},
                {"number": "old-meter", "category": "TEST", "isActive": False},
            ]}),
            Response(200, {"result": {"contracts": [
                {"contractId": "003", "isPropertyActive": True},
            ]}}),
            Response(200, {"meters": [
                {"number": "0004", "category": "OTHER", "isActive": True},
            ]}),
        ])
        meters = await self.api.discover_meters(session)
        self.assertEqual(meters, [
            {"contract_account_number": "0001", "contract_id": "002",
             "meter_category": "TEST", "meter_id": "0003"},
            {"contract_account_number": "0002", "contract_id": "003",
             "meter_category": "OTHER", "meter_id": "0004"},
        ])
        self.assertEqual(session.requests[1][2]["params"], {"ContractAccountNumber": "0001"})
        self.assertTrue(all(
            req[2]["headers"]["X-XSRF-TOKEN"] == "test+token"
            for req in session.requests
        ))

    async def test_missing_token_or_rejected_login_requires_authentication(self):
        with self.assertRaises(self.api.SouthernWaterAuthError):
            await self.api.fetch_history(Session([], token=None), self.config)
        for status in (302, 401, 403):
            with self.subTest(status=status):
                with self.assertRaises(self.api.SouthernWaterAuthError):
                    await self.api.authenticate(Session([Response(status)]), self.config)

    async def test_empty_or_invalid_discovery(self):
        with self.assertRaises(self.api.SouthernWaterNoMetersError):
            await self.api.discover_meters(Session([
                Response(200, {"result": {"contractAccounts": []}}),
            ]))
        with self.assertRaises(self.api.SouthernWaterError):
            await self.api.discover_meters(Session([Response(200, {"result": {}})]))

    async def test_errors_do_not_expose_request_or_credentials(self):
        for response in (Response(500), Response(200, {"error": "bad"})):
            with self.subTest(status=response.status):
                with self.assertRaises(self.api.SouthernWaterError) as caught:
                    await self.api.fetch_history(Session([response]), self.config)
                self.assertNotIn("account", str(caught.exception))
                self.assertNotIn("password", str(caught.exception))
                self.assertTrue(caught.exception.__suppress_context__)

    def previous_reading(self, **overrides):
        meter = {
            "id": "0003",
            "category": "TEST",
            "lastReading": 249,
            "lastReadDate": "2026-01-01T00:00:00.000Z",
            **overrides,
        }
        return {"result": {"contracts": [
            {"contractId": "002", "isPropertyActive": True, "meters": [meter]}
        ]}}

    async def test_submits_reading_using_fresh_previous_read_and_xsrf(self):
        session = Session([
            Response(200, self.previous_reading()),
            Response(200, {}),
        ])
        await self.api.submit_meter_reading(session, self.config, 258)
        method, url, request = session.requests[1]
        self.assertEqual(method, "POST")
        self.assertTrue(url.endswith("/meters/submit-meter-reading"))
        self.assertEqual(request["headers"]["X-XSRF-TOKEN"], "test+token")
        self.assertEqual(request["json"], {
            "meterId": "0003",
            "newReading": 258,
            "contractId": "002",
            "lastReading": 249,
            "lastReadingDate": "2026-01-01T00:00:00.000Z",
            "meterCategory": "TEST",
        })

    async def test_fetches_current_previous_reading_and_date(self):
        session = Session([Response(200, self.previous_reading())])
        self.assertEqual(
            await self.api.fetch_last_reading(session, self.config),
            {
                "last_reading": 249,
                "last_read_date": "2026-01-01T00:00:00.000Z",
            },
        )
        self.assertTrue(session.requests[0][1].endswith(
            "/customer-details/contract-account-meter-details"
        ))

    async def test_missing_or_mismatched_previous_reading_never_submits(self):
        for data in (
            self.previous_reading(id="other"),
            self.previous_reading(category="other"),
            self.previous_reading(lastReading=None),
            self.previous_reading(lastReadDate=""),
        ):
            with self.subTest(data=data):
                session = Session([Response(200, data)])
                with self.assertRaises(self.api.SouthernWaterError):
                    await self.api.submit_meter_reading(session, self.config, 258)
                self.assertEqual(len(session.requests), 1)

    async def test_post_failure_and_unexpected_response_are_unconfirmed(self):
        for response in (
            Response(500), Response(202, {}), Response(200, {"error": "rejected"})
        ):
            with self.subTest(status=response.status):
                session = Session([Response(200, self.previous_reading()), response])
                with self.assertRaises(self.api.SouthernWaterSubmissionUnconfirmed):
                    await self.api.submit_meter_reading(session, self.config, 258)
                self.assertEqual(len(session.requests), 2)

    async def test_http_failure_diagnostic_omits_response_details(self):
        session = Session([Response(200, self.previous_reading()), Response(500)])
        with self.assertRaises(self.api.SouthernWaterSubmissionUnconfirmed) as caught:
            await self.api.submit_meter_reading(session, self.config, 258)
        self.assertIn("HTTP 500", str(caught.exception))
        self.assertNotIn("0003", str(caught.exception))

    async def test_website_result_envelope_is_accepted(self):
        for result in ({}, {"isSubmitMeterReadForcefullySucceeded": True},
                       {"isSubmitMeterReadForcefullySucceeded": False}):
            with self.subTest(result=result):
                session = Session([
                    Response(200, self.previous_reading()),
                    Response(200, {"result": result}),
                ])
                await self.api.submit_meter_reading(session, self.config, 258)

    async def test_error_or_invalid_result_envelopes_are_unconfirmed(self):
        for payload in (
            {"result": None},
            {"result": "success"},
            {"result": {"isSubmitMeterReadForcefullySucceeded": "yes"}},
            {"result": {}, "errors": [{"message": "rejected"}]},
            {"result": {}, "error": "rejected"},
        ):
            with self.subTest(payload=payload):
                session = Session([Response(200, self.previous_reading()), Response(200, payload)])
                with self.assertRaises(self.api.SouthernWaterSubmissionUnconfirmed):
                    await self.api.submit_meter_reading(session, self.config, 258)


if __name__ == "__main__":
    unittest.main()
