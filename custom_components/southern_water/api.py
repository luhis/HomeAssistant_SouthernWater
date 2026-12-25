"""Southern Water usage API."""

import asyncio

import aiohttp

from .const import (
    CONF_CONTRACT_ACCOUNT,
    CONF_CONTRACT_ID,
    CONF_COOKIE,
    CONF_METER_CATEGORY,
    CONF_METER_ID,
)
from .history import parse_history

URL = (
    "https://www.southernwater.co.uk/gateway/EServices/1.0/api/"
    "water-usage/view-water-usage-history"
)


class SouthernWaterError(Exception):
    """A Southern Water request failed."""


class SouthernWaterAuthError(SouthernWaterError):
    """The supplied cookie is no longer accepted."""


async def fetch_history(session, config):
    """Fetch usage using the supplied browser cookie."""
    params = {
        "ContractAccountNumber": config[CONF_CONTRACT_ACCOUNT],
        "ContractId": config[CONF_CONTRACT_ID],
        "MeterCategory": config[CONF_METER_CATEGORY],
        "MeterId": config[CONF_METER_ID],
    }
    try:
        async with asyncio.timeout(30):
            async with session.get(
                URL,
                params=params,
                headers={"Cookie": config[CONF_COOKIE], "Accept": "application/json"},
                allow_redirects=False,
            ) as response:
                if response.status in (301, 302, 303, 307, 308, 401, 403):
                    raise SouthernWaterAuthError
                response.raise_for_status()
                return parse_history(await response.json())
    except SouthernWaterAuthError:
        raise
    except (aiohttp.ClientError, asyncio.TimeoutError, ValueError):
        # Client exceptions can contain the account identifiers in the URL.
        raise SouthernWaterError from None
