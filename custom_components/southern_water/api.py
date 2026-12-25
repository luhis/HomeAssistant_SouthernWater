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


async def _request(session, method, path, *, params=None, body=None, authenticated=True):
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
                response.raise_for_status()
                return await response.json()
    except SouthernWaterAuthError:
        raise
    except (aiohttp.ClientError, asyncio.TimeoutError, ValueError):
        raise SouthernWaterError("Southern Water request failed") from None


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
