"""Výběry: časy nastavované šipkami (po 30 min) a volby z bitu (např. Topení / Chlazení)."""
from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.exceptions import HomeAssistantError

from .entity import TecoEntity

TIME_OPTIONS = [f"{h:02d}:{m}" for h in range(24) for m in ("00", "30")]


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    rt = entry.runtime_data
    async_add_entities(TecoSelect(rt.coordinator, entry, d) for d in rt.defs if d["d"] == "select")


class TecoSelect(TecoEntity, SelectEntity):
    def __init__(self, coordinator, entry, d) -> None:
        super().__init__(coordinator, entry, d, "select")
        if d.get("lab"):
            self._attr_options = list(d["lab"])
        else:
            st = int(d.get("st") or 30)
            self._attr_options = [f"{m // 60:02d}:{m % 60:02d}" for m in range(0, 1440, st)]

    @property
    def current_option(self) -> str | None:
        v = self.value
        if v is None:
            return None
        if self.d.get("lab"):
            try:
                return self.d["lab"][int(v)]
            except (ValueError, IndexError):
                return None
        v = str(v)[:5]
        return v if v in self._attr_options else None

    async def async_select_option(self, option: str) -> None:
        if option not in self._attr_options:
            raise HomeAssistantError(f"Neplatná volba {option}")
        if self.d.get("lab"):
            await self.coordinator.async_command(self.d, str(self.d["lab"].index(option)))
        else:
            await self.coordinator.async_command(self.d, option)
