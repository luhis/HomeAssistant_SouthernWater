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

In Home Assistant 2026.11 or later, a Marketplace administrator with a GitHub
connection can use **Add from link** to add
`https://github.com/luhis/HomeAssistant_SouthernWater` as an integration, then
install Southern Water. In earlier versions, add the same URL in HACS as a
custom repository of type **Integration**, then download it. Restart Home
Assistant.

Alternatively, copy `custom_components/southern_water` into your Home Assistant
`config/custom_components/` directory and restart Home Assistant.

### Configure

1. In Home Assistant, go to **Settings → Devices & services → Add
   integration** and select **Southern Water**.
2. Enter your Southern Water email and password. If your account has multiple
   active meters, select one; add another integration for each additional meter.

Home Assistant stores integration configuration, including the password, on
disk; protect its backups and filesystem. The integration signs in
automatically for each update and obtains its session cookie and XSRF token.
If authentication is rejected, Home Assistant prompts for your credentials.
Existing cookie-based entries also prompt for credentials to upgrade.

## Meter readings and reminders

The `southern_water.submit_meter_reading` action submits a whole-number meter
reading to Southern Water. In **Developer Tools → Actions**, select the
Southern Water integration for the intended meter, enter the current reading,
and verify it before submitting. Only administrators can call this action.
The integration obtains the previous reading and date from Southern Water
before submission. Check the device's **Last meter reading** sensor and its
`last_read_date` attribute to sanity-check the value before submitting. It does
not indicate whether a reading is due.

The submission API is unofficial. If the action reports that submission could
not be confirmed, check your Southern Water account before retrying: the
reading may already have been submitted. Do not retry automatically.

To create a monthly reminder in Home Assistant, add an automation such as:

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

## Development

The CI type check uses Python 3.13 and the pinned dependencies in
`requirements-typecheck.txt`:

```shell
python -m pip install -r requirements-typecheck.txt
python -m pyright
```
