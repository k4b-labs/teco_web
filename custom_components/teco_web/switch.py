"""Přepínače (zápis bitu, případně posloupnost zápisů)."""
from __future__ import annotations

from homeassistant.components.switch import SwitchEntity

from .entity import TecoEntity


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    rt = entry.runtime_data
    async_add_entities(TecoSwitch(rt.coordinator, entry, d) for d in rt.defs if d["d"] == "switch")


class TecoSwitch(TecoEntity, SwitchEntity):
    def __init__(self, coordinator, entry, d) -> None:
        super().__init__(coordinator, entry, d, "switch")

    @property
    def is_on(self) -> bool | None:
        v = self.value
        return None if v is None else bool(v)

    async def async_turn_on(self, **kwargs) -> None:
        await self.coordinator.async_command(self.d, "1")

    async def async_turn_off(self, **kwargs) -> None:
        await self.coordinator.async_command(self.d, "0")
