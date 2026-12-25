# Southern Water for Home Assistant

This custom integration reads the latest period from Southern Water's usage
history endpoint. It provides period consumption, daily average, estimated
cost per day and period length sensors. Each sensor includes the period dates.
The endpoint and units are not officially documented here: consumption is
interpreted as m³, daily average as litres/day and cost as GBP/day, based on
the supplied response. Check these against your account. The integration polls
every 12 hours; an empty history produces unknown sensor values.

See [API notes](API.md) for the usage-history contract and other observed
account endpoints.

## Installation and setup

### Install

With HACS, add `https://github.com/luhis/HomeAssistant_SouthernWater` as a
custom repository of type **Integration**, then find and download Southern
Water in HACS. Restart Home Assistant.

Alternatively, copy `custom_components/southern_water` into your Home Assistant
`config/custom_components/` directory and restart Home Assistant.

### Configure

1. Sign in to Southern Water in your browser and open your usage history.
   In your browser's developer tools, find the `view-water-usage-history`
   network request. Note its `ContractAccountNumber`, `ContractId`,
   `MeterCategory` and `MeterId` query values, preserving leading zeros.
   Copy the **value** of that request's `Cookie` header (not `Cookie:`).
2. In Home Assistant, go to **Settings → Devices & services → Add
   integration**, select **Southern Water**, and enter those values.

The cookie grants access to your account: do not share it or publish browser
network captures. Home Assistant stores integration configuration, including
the cookie, on disk; protect its backups and filesystem. Cookies may expire.
If authentication is rejected, Home Assistant prompts for a fresh cookie;
use **Configure** on the integration to update the other request values.
The meter ID identifies an entry; add another integration for another meter.

## Meter readings and reminders

The supplied endpoint only provides usage history. This integration does
**not** submit meter readings or indicate whether one is due: no submission
API has been provided. Submit readings through Southern Water directly. To
create a monthly reminder in Home Assistant, add an automation such as:

```yaml
alias: Southern Water meter reading reminder
triggers:
  - trigger: time
    at: "09:00:00"
conditions:
  - condition: template
    value_template: "{{ now().day == 1 }}"
actions:
  - action: persistent_notification.create
    data:
      title: Water meter reading
      message: "Check whether a reading is due and submit it at https://www.southernwater.co.uk/"
mode: single
```

Change the day and time to suit your schedule. This reminder is independent
of actual submissions and must be dismissed manually.
