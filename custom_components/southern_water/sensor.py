"""Southern Water usage sensors."""

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.const import UnitOfVolume
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN

SENSORS = (
    ("consumption", "Latest period consumption", UnitOfVolume.CUBIC_METERS),
    ("daily_average", "Latest period daily average", "L/day"),
    ("cost_per_day", "Latest period cost per day", "GBP/day"),
    ("days", "Latest period length", "d"),
)


async def async_setup_entry(hass, entry, async_add_entities):
    """Set up usage sensors."""
    coordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(
        SouthernWaterSensor(coordinator, entry, key, name, unit)
        for key, name, unit in SENSORS
    )


class SouthernWaterSensor(CoordinatorEntity, SensorEntity):
    """A value from the latest usage period."""

    _attr_has_entity_name = True
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(self, coordinator, entry, key, name, unit):
        super().__init__(coordinator)
        self._key = key
        self._attr_name = name
        self._attr_unique_id = f"{entry.entry_id}_{key}"
        self._attr_native_unit_of_measurement = unit
        if key == "consumption":
            self._attr_device_class = SensorDeviceClass.WATER
        self._attr_device_info = {
            "identifiers": {(DOMAIN, entry.entry_id)},
            "name": "Southern Water",
            "manufacturer": "Southern Water",
        }

    @property
    def native_value(self):
        """Return the latest value."""
        return self.coordinator.data.get(self._key) if self.coordinator.data else None

    @property
    def extra_state_attributes(self):
        """Return the dates the value covers."""
        data = self.coordinator.data
        if data is None:
            return {}
        return {"period_start": data["start"], "period_end": data["end"]}
