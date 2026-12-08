"""Diagnostika: co integrace na PLC našla (bez hesla a cookie). Slouží k doplnění šablon pro další čerpadla."""
from __future__ import annotations

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME

from . import store_for

TO_REDACT = {CONF_PASSWORD, CONF_USERNAME}


async def async_get_config_entry_diagnostics(hass, entry) -> dict:
    rt = entry.runtime_data
    saved = await store_for(hass, entry.unique_id).async_load() or {}
    return {
        "entry": async_redact_data(dict(entry.data), TO_REDACT),
        "options": dict(entry.options),
        "template": rt.template and rt.template.get("id"),
        "entities": rt.defs,
        "pages": saved.get("pages"),
        "failed_pages": saved.get("failed"),
    }
