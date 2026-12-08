"""Společný základ entit Teco WEB."""
from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import CONF_DEVICE_NAME, CONF_PREFIX, DEFAULT_NAME, DOMAIN, MANUFACTURER
from .coordinator import TecoCoordinator, convert
from .model import slug


class TecoEntity(CoordinatorEntity[TecoCoordinator]):
    """Jedna proměnná PLC."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: TecoCoordinator, entry, d: dict, platform: str) -> None:
        super().__init__(coordinator)
        self.d = d
        prefix = entry.options.get(CONF_PREFIX, entry.data.get(CONF_PREFIX, ""))
        self._attr_unique_id = f"{entry.unique_id}_{d['k']}"
        self._attr_name = d["name"]
        self.entity_id = f"{platform}.{slug(prefix + d['k'])}"
        self._attr_entity_registry_enabled_default = not d.get("off")
        if d.get("ic"):
            self._attr_icon = d["ic"]
        tpl = entry.runtime_data.template if hasattr(entry, "runtime_data") else None
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.unique_id)},
            name=entry.options.get(CONF_DEVICE_NAME, entry.data.get(CONF_DEVICE_NAME, DEFAULT_NAME)),
            manufacturer=MANUFACTURER,
            model=(tpl or {}).get("name") or "Tecomat (webové stránky)",
            configuration_url=coordinator.client.base,
        )
        self._attr_extra_state_attributes = {"promenna": d["n"], "stranka": d["p"]}

    @property
    def available(self) -> bool:
        return super().available and self.coordinator.raw(self.d) is not None

    @property
    def value(self):
        return convert(self.d, self.coordinator.raw(self.d))
