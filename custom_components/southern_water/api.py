"""Southern Water usage API."""

import asyncio
from urllib.parse import quote, unquote
from uuid import uuid4

import aiohttp
from yarl import URL

from .const import (
    CONF_CONTRACT_ACCOUNT,
    CONF_CONTRACT_ID,
    CONF_EMAIL,
    CONF_METER_CATEGORY,
    CONF_METER_ID,
    CONF_PASSWORD,
)
from .history import parse_history

BASE_URL = "https://www.southernwater.co.uk/gateway/EServices/1.0/api/"


class SouthernWaterError(Exception):
    """A Southern Water request failed."""


class SouthernWaterAuthError(SouthernWaterError):
    """Southern Water rejected the account credentials or session."""


class SouthernWaterNoMetersError(SouthernWaterError):
    """No active meters were found."""


class SouthernWaterSubmissionUnconfirmed(SouthernWaterError):
    """The submission may have reached Southern Water but was not confirmed."""


async def _request(
    session, method, path, *, params=None, body=None, authenticated=True,
    expected_status=None,
):
    headers = {"Accept": "application/json"}
    if authenticated:
        cookies = session.cookie_jar.filter_cookies(URL(BASE_URL))
        token = cookies.get("XSRF-TOKEN")
        if token is None:
            raise SouthernWaterAuthError("Southern Water session has no XSRF token")
        headers["X-XSRF-TOKEN"] = unquote(token.value)
    else:
        headers["X-Correlation-ID"] = str(uuid4())

    try:
        async with asyncio.timeout(30):
            async with session.request(
                method,
                BASE_URL + path,
                params=params,
                json=body,
                headers=headers,
                allow_redirects=False,
            ) as response:
                if response.status in (301, 302, 303, 307, 308, 401, 403):
                    raise SouthernWaterAuthError("Southern Water authentication rejected")
                if expected_status is not None and response.status >= 400:
                    raise SouthernWaterError(
                        f"Southern Water returned HTTP {response.status}"
                    )
                response.raise_for_status()
                if expected_status is not None and response.status != expected_status:
                    raise SouthernWaterError(
                        f"Unexpected Southern Water HTTP status {response.status}"
                    )
                return await response.json()
    except SouthernWaterAuthError:
        raise
    except asyncio.TimeoutError:
        raise SouthernWaterError("Southern Water request timed out") from None
    except aiohttp.ClientError:
        raise SouthernWaterError("Southern Water request failed") from None
    except ValueError:
        raise SouthernWaterError("Southern Water returned invalid JSON") from None


async def authenticate(session, config):
    """Create an isolated authenticated session for this account."""
    data = await _request(
        session,
        "POST",
        "login/customer-login",
        body={"emailId": config[CONF_EMAIL], "password": config[CONF_PASSWORD]},
        authenticated=False,
    )
    try:
        if not data["result"]["businessPartnerNumber"]:
            raise ValueError
    except (KeyError, TypeError, ValueError):
        raise SouthernWaterError("Invalid Southern Water login response") from None


async def discover_meters(session):
    """Discover meters belonging to active properties."""
    try:
        customer = await _request(session, "GET", "customer-details/basic-details")
        accounts = customer["result"]["contractAccounts"]
        if not isinstance(accounts, list):
            raise ValueError
        meters = []
        seen = set()
        for account in accounts:
            if not isinstance(account, str) or not account:
                raise ValueError
            data = await _request(
                session,
                "GET",
                "customer-details/contract-account-meter-details",
                params={"ContractAccountNumber": account},
            )
            contracts = data["result"]["contracts"]
            if not isinstance(contracts, list):
                raise ValueError
            for contract in contracts:
                if not contract["isPropertyActive"]:
                    continue
                contract_id = contract["contractId"]
                if not isinstance(contract_id, str) or not contract_id:
                    raise ValueError
                details = await _request(
                    session,
                    "GET",
                    f"v2/contract/{quote(contract_id, safe='')}/meter-details",
                )
                active = details["meters"]
                if not isinstance(active, list):
                    raise ValueError
                for meter in active:
                    if not meter["isActive"]:
                        continue
                    meter_id, category = meter["number"], meter["category"]
                    if not all(
                        isinstance(value, str) and value for value in (meter_id, category)
                    ):
                        raise ValueError
                    identity = (account, contract_id, meter_id)
                    if identity not in seen:
                        seen.add(identity)
                        meters.append({
                            CONF_CONTRACT_ACCOUNT: account,
                            CONF_CONTRACT_ID: contract_id,
                            CONF_METER_CATEGORY: category,
                            CONF_METER_ID: meter_id,
                        })
        if not meters:
            raise SouthernWaterNoMetersError("No active Southern Water meters found")
        return meters
    except SouthernWaterError:
        raise
    except (KeyError, TypeError, ValueError):
        raise SouthernWaterError("Invalid Southern Water account response") from None


async def fetch_history(session, config):
    """Fetch usage for a previously discovered meter."""
    payload = await _request(
        session,
        "GET",
        "water-usage/view-water-usage-history",
        params={
            "ContractAccountNumber": config[CONF_CONTRACT_ACCOUNT],
            "ContractId": config[CONF_CONTRACT_ID],
            "MeterCategory": config[CONF_METER_CATEGORY],
            "MeterId": config[CONF_METER_ID],
        },
    )
    try:
        return parse_history(payload)
    except (TypeError, ValueError):
        raise SouthernWaterError("Invalid Southern Water usage response") from None


async def fetch_last_reading(session, config):
    """Fetch the current register reading and date for this meter."""
    data = await _request(
        session,
        "GET",
        "customer-details/contract-account-meter-details",
        params={"ContractAccountNumber": config[CONF_CONTRACT_ACCOUNT]},
    )
    try:
        contracts = data["result"]["contracts"]
        matches = [
            meter
            for contract in contracts
            if contract["contractId"] == config[CONF_CONTRACT_ID]
            and contract["isPropertyActive"] is True
            for meter in contract["meters"]
            if meter["id"] == config[CONF_METER_ID]
            and meter["category"] == config[CONF_METER_CATEGORY]
        ]
        if len(matches) != 1:
            raise ValueError
        previous = matches[0]["lastReading"]
        date = matches[0]["lastReadDate"]
        if type(previous) is not int or previous < 0:
            raise ValueError
        if not isinstance(date, str) or not date:
            raise ValueError
    except (KeyError, TypeError, ValueError):
        raise SouthernWaterError("Current meter reading could not be determined") from None
    return {"last_reading": previous, "last_read_date": date}


async def submit_meter_reading(session, config, new_reading):
    """Submit a reading using the current previous reading for this meter."""
    previous_reading = await fetch_last_reading(session, config)

    try:
        response = await _request(
            session,
            "POST",
            "meters/submit-meter-reading",
            body={
                "meterId": config[CONF_METER_ID],
                "newReading": new_reading,
                "contractId": config[CONF_CONTRACT_ID],
                "lastReading": previous_reading["last_reading"],
                "lastReadingDate": previous_reading["last_read_date"],
                "meterCategory": config[CONF_METER_CATEGORY],
            },
            expected_status=200,
        )
    except SouthernWaterError as err:
        raise SouthernWaterSubmissionUnconfirmed(
            f"Submission request failed: {err}"
        ) from None
    if response == {}:
        return
    if (
        not isinstance(response, dict)
        or response.get("error") is not None
        or response.get("errors") not in (None, [])
        or not isinstance(response.get("result"), dict)
        or not isinstance(
            response["result"].get("isSubmitMeterReadForcefullySucceeded", False),
            bool,
        )
    ):
        raise SouthernWaterSubmissionUnconfirmed(
            "Unexpected submission response format"
        )
