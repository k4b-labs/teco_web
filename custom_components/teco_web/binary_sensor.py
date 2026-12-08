"""Binární senzory (kontrolky, stavy)."""
from __future__ import annotations

from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity

from .entity import TecoEntity


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    rt = entry.runtime_data
    async_add_entities(TecoBinarySensor(rt.coordinator, entry, d) for d in rt.defs if d["d"] == "binary_sensor")


class TecoBinarySensor(TecoEntity, BinarySensorEntity):
    def __init__(self, coordinator, entry, d) -> None:
        super().__init__(coordinator, entry, d, "binary_sensor")
        if d.get("dc"):
            try:
                self._attr_device_class = BinarySensorDeviceClass(d["dc"])
            except ValueError:
                pass

    @property
    def is_on(self) -> bool | None:
        v = self.value
        if v is None:
            return None
        if self.d.get("t") != "b":
            try:
                return bool(int(float(v)))
            except ValueError:
                return None
        return bool(v)
