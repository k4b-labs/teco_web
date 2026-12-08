"""Čísla nastavovaná šipkami."""
from __future__ import annotations

from homeassistant.components.number import NumberDeviceClass, NumberEntity, NumberMode
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_platform
import voluptuous as vol

from .entity import TecoEntity


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    rt = entry.runtime_data
    async_add_entities(TecoNumber(rt.coordinator, entry, d) for d in rt.defs if d["d"] == "number")
    # akce teco_web.step: jeden krok nahoru / dolů (pro šipky v dashboardu, bez šablon)
    entity_platform.async_get_current_platform().async_register_entity_service(
        "step", {vol.Required("direction"): vol.In(["up", "down"])}, "async_step")


class TecoNumber(TecoEntity, NumberEntity):
    _attr_mode = NumberMode.BOX

    def __init__(self, coordinator, entry, d) -> None:
        super().__init__(coordinator, entry, d, "number")
        self._target: float | None = None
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

    async def async_step(self, direction: str) -> None:
        """O krok výš / níž. Rychlé opakované kliknutí se sčítá (počítá se od cíle, ne od staré hodnoty)."""
        base = self._target if self._target is not None else self.native_value
        if base is None:
            raise HomeAssistantError("Hodnota zatím není načtená")
        st = self._attr_native_step or 1
        new = base + st if direction == "up" else base - st
        new = round(min(self._attr_native_max_value, max(self._attr_native_min_value, new)), 4)
        self._target = new
        try:
            await self.async_set_native_value(new)
        finally:
            if self._target == new:
                self._target = None
