"""Senzory (hodnoty jen ke čtení)."""
from __future__ import annotations

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorStateClass

from .entity import TecoEntity


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    rt = entry.runtime_data
    async_add_entities(TecoSensor(rt.coordinator, entry, d) for d in rt.defs if d["d"] == "sensor")


class TecoSensor(TecoEntity, SensorEntity):
    def __init__(self, coordinator, entry, d) -> None:
        super().__init__(coordinator, entry, d, "sensor")
        if d.get("u"):
            self._attr_native_unit_of_measurement = d["u"]
        if d.get("dc"):
            try:
                self._attr_device_class = SensorDeviceClass(d["dc"])
            except ValueError:
                pass
        if d.get("sc"):
            try:
                self._attr_state_class = SensorStateClass(d["sc"])
            except ValueError:
                pass
        if d.get("t") == "f" and not d.get("u") and not d.get("sc"):
            self._attr_state_class = SensorStateClass.MEASUREMENT

    @property
    def native_value(self):
        v = self.value
        if self.d.get("lab") and v is not None:      # bit s popisky (při vypnutém ovládání)
            try:
                return self.d["lab"][int(v)]
            except (ValueError, IndexError):
                return v
        return v
