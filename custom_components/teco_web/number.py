"""Čísla nastavovaná šipkami."""
from __future__ import annotations

from homeassistant.components.number import NumberDeviceClass, NumberEntity, NumberMode
from homeassistant.exceptions import HomeAssistantError

from .entity import TecoEntity


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    rt = entry.runtime_data
    async_add_entities(TecoNumber(rt.coordinator, entry, d) for d in rt.defs if d["d"] == "number")


class TecoNumber(TecoEntity, NumberEntity):
    _attr_mode = NumberMode.BOX

    def __init__(self, coordinator, entry, d) -> None:
        super().__init__(coordinator, entry, d, "number")
        self._attr_native_min_value = float(d.get("mn", -50))
        self._attr_native_max_value = float(d.get("mx", 150))
        self._attr_native_step = float(d.get("st", 1))
        if d.get("u"):
            self._attr_native_unit_of_measurement = d["u"]
        if d.get("dc"):
            try:
                self._attr_device_class = NumberDeviceClass(d["dc"])
            except ValueError:
                pass

    @property
    def native_value(self):
        return self.value

    async def async_set_native_value(self, value: float) -> None:
        if not self._attr_native_min_value <= value <= self._attr_native_max_value:
            raise HomeAssistantError(f"Hodnota {value} je mimo rozsah")
        await self.coordinator.async_command(self.d, value)
