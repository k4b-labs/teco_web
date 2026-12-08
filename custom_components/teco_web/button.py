"""Tlačítko "Prohledat stránky znovu" (např. když instalační firma změní stránky)."""
from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.const import EntityCategory
from homeassistant.helpers.device_registry import DeviceInfo

from .const import DOMAIN


async def async_setup_entry(hass, entry, async_add_entities) -> None:
    async_add_entities([TecoRescanButton(entry)])


class TecoRescanButton(ButtonEntity):
    _attr_has_entity_name = True
    _attr_name = "Prohledat stránky znovu"
    _attr_entity_category = EntityCategory.CONFIG
    _attr_icon = "mdi:magnify-scan"

    def __init__(self, entry) -> None:
        self._entry = entry
        self._attr_unique_id = f"{entry.unique_id}_rescan"
        self._attr_device_info = DeviceInfo(identifiers={(DOMAIN, entry.unique_id)})

    async def async_press(self) -> None:
        await self._entry.runtime_data.rescan(force_reload=True)
