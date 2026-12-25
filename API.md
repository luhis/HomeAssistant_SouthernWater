# Southern Water account API notes

These are unofficial observations, not a Southern Water API specification.
The website's private API can change without notice. The browser observations
below were made on 25 December 2026 using one signed-in household account;
available requests and responses may differ between accounts. They are not a
complete inventory of the website's API.

The common base URL is:

```text
https://www.southernwater.co.uk/gateway/EServices/1.0/api/
```

## Authentication and privacy

The integration sends a browser session's `Cookie` header and requests JSON
with `Accept: application/json`. The required individual cookies, session
lifetime and any other authentication requirements have not been verified.
A cookie may expire and grants access to the account: treat it as a secret.
Do not share passwords, cookies, account or meter identifiers, responses, or
unredacted network captures.

The website may make background requests when pages are opened, including
notification-related requests. Opening a page should not be assumed to have
no side effects.

### Website login

The website's sign-in page is
`https://www.southernwater.co.uk/your-account/login`. It asks for an email
address and password. Its JavaScript describes the following request; the
path was also observed during a signed-in browser session:

```http
POST /gateway/EServices/1.0/api/login/customer-login
Content-Type: application/json
```

The client constructs a JSON body with these fields:

| Field | Website client behaviour |
| --- | --- |
| `emailId` | Email address entered on the login form |
| `password` | Password entered on the login form |
| `uid` | Google Analytics client ID, if available; may be omitted |

It also generates a dashboard correlation UUID and sends it in an
`X-Correlation-ID` header. The client reads `result.accessTokenExpiration`
and `result.businessPartnerNumber` from the login response. It subsequently
loads account details and uses a separate `login/set-last-login-time` POST
with a `businessPartnerNumber` JSON field.

These details come from the website's client code, not an independently
verified login exchange. Required headers and fields, error responses, cookie
issuance, refresh behaviour and whether login works without `uid` or the
correlation header are unknown. Do not assume the response fields shown above
are the complete response. The integration does not implement this login
protocol or store the account password.

### Obtaining a session for this integration

1. Sign in on the website in your own browser and open your water usage page.
2. Open browser Developer Tools, select **Network**, and reload the usage
   page if needed. Select the `view-water-usage-history` request.
3. In the request headers, copy the **value** of `Cookie`, without the
   `Cookie:` prefix. Also record the four query values described below.
4. Enter these values in the Home Assistant integration setup. If the cookie
   expires, sign in again and provide a fresh one through reauthentication.

Never paste credentials, cookies or unredacted network captures into an issue
or chat.

## Usage history

The integration implements:

```http
GET /gateway/EServices/1.0/api/water-usage/view-water-usage-history
```

The signed-in usage page also requested this path with the following query
parameter names and received HTTP 200. Parameter values are account-specific;
preserve leading zeros.

| Query parameter | Meaning in the integration |
| --- | --- |
| `ContractAccountNumber` | Contract account number |
| `ContractId` | Contract identifier |
| `MeterCategory` | Meter category |
| `MeterId` | Meter identifier |

The integration sends all four parameters. Their requiredness and accepted
formats have not been independently established.

### Response shape used by the integration

The following is an illustrative fixture based on the integration and its
tests, not a complete server response or a confirmed API schema:

```json
{
  "result": {
    "items": [
      {
        "startReadDate": "2026-01-01T00:00:00",
        "lastReadDate": "2026-02-01T00:00:00",
        "noOfDays": 31,
        "consumption": "7",
        "dailyAverage": 226,
        "costPerDay": 2.36
      }
    ]
  }
}
```

`items` is expected to be a list. The integration selects the item with the
latest `lastReadDate`; an empty list yields no history. It parses the two
dates as ISO-format dates or datetimes, requires a positive integer-convertible
`noOfDays`, and converts the three usage values to non-negative finite
numbers. The integration interprets consumption as m³, daily average as
litres/day and cost per day as GBP/day; these units have not been verified
against an official specification.

The integration treats HTTP 301, 302, 303, 307, 308, 401 and 403 as
authentication failures. Other HTTP, transport, timeout and invalid-response
errors are reported as request failures. These are client behaviours, not a
complete description of server error responses.

## Other observed paths

These paths were requested by the signed-in dashboard, usage, statement,
payment history, billing history or profile pages and returned HTTP 200
during observation. Resource timing identifies the paths and query names but
does **not** establish HTTP methods, request bodies, response schemas,
required parameters or whether each endpoint is read-only. Do not assume that
requesting a path is safe or that the absence of a query string means the
request had no body. Names suggest purposes but do not establish contracts.

Paths are relative to the common base URL. Braced identifiers replace
account-specific path segments; query names are shown without values.

| Path | Observed query names |
| --- | --- |
| `login/time-remaining` | None |
| `v2/business-partner/{businessPartnerId}` | None |
| `business-partner/{businessPartnerId}/correspondence-address` | None |
| `v2/contract-account/{contractAccountId}` | None |
| `v2/contract-account/{contractAccountId}/payment-details` | None |
| `v2/contract-account/{contractAccountId}/account-statement` | `fromDate`, `toDate` |
| `v2/contract/{contractId}` | None |
| `v2/contract/{contractId}/meter-details` | None |
| `v2/contract/{contractId}/supply-address` | None |
| `v2/contract/{contractId}/meter/{meterId}/reads` | `to` |
| `customer-details/basic-details` | None |
| `customer-details/customer-profile-details` | None |
| `customer-details/contract-account-details` | `ContractAccountNumber` |
| `customer-details/contract-property-details` | `ContractAccountNumber` |
| `customer-details/contract-account-meter-details` | `ContractAccountNumber` |
| `customer-details/customer-property-details` | None |
| `account-statement/view-account-statement` | None |
| `account-statement/view-payment-history` | None |
| `water-usage/view-water-usage` | `ContractAccountNumber`, `ContractId`, `MeterCategory`, `MeterId` |
| `direct-debit/direct-debit-date-calculator` | `date` |
| `direct-debit/populate-direct-debit-details` | None |

No meter-reading submission, payment, account modification or document
download contract was verified.
