"""Integrace Teco WEB: regulátory Tecomat (Teco a.s.) přes jejich webové stránky."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import timedelta
import logging
from typing import Any

import aiohttp

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_SCAN_INTERVAL, CONF_USERNAME
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed, ConfigEntryNotReady
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.aiohttp_client import async_create_clientsession
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .api import CannotConnect, InvalidAuth, TecoError, TecoWebClient
from .const import (
    CONF_ALL_VARIABLES, CONF_ALLOW_CONTROL, CONF_APPLIED_PREFIX, CONF_LOGIN, CONF_PREFIX, CONF_START_PAGE, CRAWL_GAP, CRAWL_GAP_BG, DEFAULT_SCAN_INTERVAL,
    DOMAIN, MAX_PAGES, REQUEST_GAP, PLATFORMS, RECRAWL_INTERVAL_H, STORAGE_VERSION,
)
from .coordinator import TecoCoordinator
from .support import async_setup_support
from .model import slug, build_entities, load_templates, match_template, pages_from_store, pages_to_store

_LOGGER = logging.getLogger(__name__)


@dataclass
class TecoRuntime:
    client: TecoWebClient
    coordinator: TecoCoordinator
    defs: list[dict]
    template: dict | None
    report: dict = field(default_factory=dict)
    rescan: Any = None


def store_for(hass: HomeAssistant, unique_id: str) -> Store:
    return Store(hass, STORAGE_VERSION, f"{DOMAIN}.{unique_id}.pages")


# chyby stránky, které nejsou přechodné (stránka na PLC není nebo na ni uživatel nemá právo)
_PERMANENT = ("HTTP 404", "bez dat", "úroveň přístupu")


async def async_crawl_and_store(hass: HomeAssistant, client: TecoWebClient, unique_id: str, progress=None,
                                all_variables: bool = False, full: bool = False, previous: dict | None = None) -> dict:
    """Zjistí stránky a proměnné PLC a uloží výsledek (restart HA pak nemusí procházet znovu).

    full=False (při přidání integrace):
      1) rychle: jen hodnoty úvodní stránky a stránek známých ze šablon (bez vzhledu XSL),
      2) když stránky odpovídají šabloně, stačí to; úplné prohledání pak proběhne na pozadí,
      3) jinak (nebo s volbou "vše") se hned projdou všechny stránky i s XSL, bez časového limitu
         (průběh se ukazuje v průvodci).
    full=True (na pozadí po přidání a jednou denně): projdou se všechny stránky i s XSL, šetrně a bez
      časového limitu. Najde i proměnné ze šablony na jiných stránkách a změny od instalační firmy.
    """
    templates = await hass.async_add_executor_job(load_templates)
    extra = list(dict.fromkeys(e["p"] for t in templates for e in t["entities"] if e.get("p")))   # stránky známé ze šablon
    def phase(lo: float, hi: float):
        """progress(podíl 0..1) pro průvodce: rychlá fáze 0-10 %, úplné prohledání 10-99 %."""
        if not progress:
            return None
        return lambda done, queued: progress(lo + (hi - lo) * done / max(1, done + queued))

    tpl = None
    if not full:
        pages, failed = await client.crawl(client.start_page, extra=extra, max_pages=MAX_PAGES, gap=REQUEST_GAP,
                                           progress=phase(0.0, 0.1), fetch_xsl=False, follow_links=False)
        tpl = match_template(pages, templates)
    if full:
        pages, failed = await client.crawl(client.start_page, extra=extra, max_pages=MAX_PAGES, gap=CRAWL_GAP_BG)
        is_full = True
    elif tpl is None or all_variables:
        pages, failed = await client.crawl(client.start_page, extra=extra, max_pages=MAX_PAGES, gap=CRAWL_GAP,
                                           progress=phase(0.1, 0.99))
        is_full = True
    else:
        is_full = False
    for p in extra:                       # stránka ze šablony, která na tomto PLC není, není chyba
        if any(x in failed.get(p, "") for x in ("HTTP 404", "bez dat")):
            failed.pop(p)
    stored = pages_to_store(pages)
    # Stránka, která se tentokrát nepřečetla (časový limit, chyba PLC), nesmí zmizet i s entitami:
    # ponechá se z minula, stejně jako stránky, na které se šlo jen přes ni. Takové prohledání
    # není úplné a podle něj se entity neodebírají.
    transient = {p: e for p, e in failed.items() if not any(x in e for x in _PERMANENT)}
    complete = is_full and not transient
    if transient and previous and previous.get("pages"):
        kept = [p for p in previous["pages"] if p not in stored]
        for p in kept:
            stored[p] = previous["pages"][p]
        if kept:
            _LOGGER.info("Teco WEB: stránky %s se tentokrát nepřečetly, ponechávám je z minula", ", ".join(kept))
    _LOGGER.info("Teco WEB: prohledáno %d stránek (%s), nepřečteno: %s",
                 len(pages), "všechny" if is_full else "jen stránky ze šablony", failed or "nic")
    data = {"pages": stored, "failed": failed, "start_page": client.start_page, "full": is_full,
            "complete": complete, "time": dt_util.utcnow().isoformat()}
    await store_for(hass, unique_id).async_save(data)
    return data


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    session = async_create_clientsession(hass, cookie_jar=aiohttp.DummyCookieJar())
    client = TecoWebClient(session, entry.data[CONF_HOST], entry.data[CONF_USERNAME], entry.data[CONF_PASSWORD],
                           entry.data.get(CONF_LOGIN))
    client.start_page = entry.data.get(CONF_START_PAGE)
    try:
        await client.login()
    except InvalidAuth as err:
        raise ConfigEntryAuthFailed(str(err)) from err
    except (CannotConnect, TecoError) as err:
        raise ConfigEntryNotReady(str(err)) from err

    await async_setup_support(hass, DOMAIN, "Teco WEB")
    store = store_for(hass, entry.unique_id)
    saved = await store.async_load()
    if not saved or not saved.get("pages"):
        try:
            saved = await async_crawl_and_store(hass, client, entry.unique_id,
                                                all_variables=entry.options.get(CONF_ALL_VARIABLES, False))
        except (CannotConnect, TecoError) as err:
            raise ConfigEntryNotReady(str(err)) from err
    pages = pages_from_store(saved["pages"])
    templates = await hass.async_add_executor_job(load_templates)
    defs, tpl = build_entities(pages, templates, entry.options.get(CONF_ALLOW_CONTROL, True),
                               entry.options.get(CONF_ALL_VARIABLES, False))
    interval = entry.options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)
    coordinator = TecoCoordinator(hass, client, defs, interval, config_entry=entry)
    await coordinator.async_config_entry_first_refresh()

    rt = TecoRuntime(client=client, coordinator=coordinator, defs=defs, template=tpl,
                     report={"failed": saved.get("failed"), "pages": {k: v["title"] for k, v in saved["pages"].items()}})

    async def rescan(force_reload: bool = False) -> None:
        """Projde všechny stránky (na pozadí). Když se změní seznam entit, integrace se znovu načte."""
        try:
            new = await async_crawl_and_store(hass, client, entry.unique_id,
                                              all_variables=entry.options.get(CONF_ALL_VARIABLES, False), full=True,
                                              previous=await store.async_load())
        except TecoError as err:
            _LOGGER.warning("Prohledání všech stránek PLC selhalo: %s", err)
            return
        new_defs, _ = build_entities(pages_from_store(new["pages"]), templates,
                                     entry.options.get(CONF_ALLOW_CONTROL, True), entry.options.get(CONF_ALL_VARIABLES, False))
        changed = {(d["d"], d["k"], d["n"], d["p"]) for d in new_defs} != {(d["d"], d["k"], d["n"], d["p"]) for d in defs}
        if changed:
            _LOGGER.info("Teco WEB: po prohledání všech stránek se mění entity (%d -> %d), načítám znovu",
                         len(defs), len(new_defs))
        if force_reload or changed:
            hass.config_entries.async_schedule_reload(entry.entry_id)

    rt.rescan = rescan
    entry.runtime_data = rt
    entry.async_on_unload(async_track_time_interval(
        hass, lambda now: entry.async_create_background_task(hass, rescan(), "teco_web_rescan"),
        timedelta(hours=RECRAWL_INTERVAL_H)))
    if not saved.get("full"):
        # při přidání se četly jen stránky ze šablony: zbytek projít hned na pozadí (entity už fungují)
        entry.async_create_background_task(hass, rescan(), "teco_web_full_scan")
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    _sync_entity_ids(hass, entry, defs, tpl, bool(saved.get("complete")))
    # posluchač až po _sync_entity_ids: uložení použité předpony do entry.data nesmí spustit nové načtení
    entry.async_on_unload(entry.add_update_listener(_async_options_updated))
    return True


def _sync_entity_ids(hass: HomeAssistant, entry: ConfigEntry, defs: list[dict], tpl: dict | None = None,
                     complete: bool = False) -> None:
    """Srovná entity_id s předponou z Možností a odebere entity, které integrace už nevytváří.

    Přejmenovává jen to, co prokazatelně nastavila integrace, nikdy entity_id změněné uživatelem:
    - nově přidaná integrace (CONF_APPLIED_PREFIX je None): HA při novém přidání obnoví entity_id
      z dřívější instalace (např. starou předponu teco_); přejmenuje se entity_id tvaru <něco>_<klíč>,
    - změna předpony v Možnostech: přejmenuje se jen entity_id přesně <stará předpona><klíč>,
    - jinak (předpona se nezměnila, nebo integrace z verze, která předponu neukládala) nic.
    Použitá předpona se uloží do entry.data, když se vše přejmenovat podařilo.
    Odebírá se jen po úplném prohledání PLC (complete), ne když některá stránka nebyla dostupná.
    """
    reg = er.async_get(hass)
    prefix = entry.options.get(CONF_PREFIX, "")
    fresh = CONF_APPLIED_PREFIX in entry.data and entry.data[CONF_APPLIED_PREFIX] is None
    old = entry.data.get(CONF_APPLIED_PREFIX, prefix)
    keys = {f"{entry.unique_id}_{d['k']}": d["k"] for d in defs}
    tpl_keys = {e["k"] for e in (tpl or {}).get("entities", [])}
    busy = []
    removed = 0
    for ent in er.async_entries_for_config_entry(reg, entry.entry_id):
        k = keys.get(ent.unique_id)
        if not k:
            # entita mimo šablonu, kterou integrace už nevytváří (např. po vypnutí volby "Přidat i ostatní…"):
            # odebrat. Entity ze šablony zůstávají (stránka mohla být jen dočasně nedostupná).
            k_old = ent.unique_id.removeprefix(f"{entry.unique_id}_")
            if complete and k_old != "rescan" and k_old not in tpl_keys:
                reg.async_remove(ent.entity_id)
                removed += 1
            continue
        domain, obj = ent.entity_id.split(".", 1)
        want = f"{domain}.{slug(prefix + k)}"
        if ent.entity_id == want:
            continue
        if fresh:
            ours = obj == slug(k) or obj.endswith("_" + slug(k))
        else:
            ours = old != prefix and obj == slug(old + k)
        if not ours:
            continue
        if reg.async_get(want) or hass.states.get(want):
            busy.append(want)
            continue
        reg.async_update_entity(ent.entity_id, new_entity_id=want)
    if not busy and entry.data.get(CONF_APPLIED_PREFIX, object()) != prefix:
        hass.config_entries.async_update_entry(entry, data={**entry.data, CONF_APPLIED_PREFIX: prefix})
    if removed:
        _LOGGER.info("Teco WEB: odebráno %d entit, které už integrace nevytváří", removed)
    if busy:
        _LOGGER.warning("Teco WEB: %d entit nejde přejmenovat na předponu '%s', protože jejich entity_id už "
                        "používá jiná entita (např. %s). Odstraňte ji (třeba staré zařízení z MQTT) a "
                        "načtěte integraci znovu.", len(busy), prefix, ", ".join(busy[:3]))


async def _async_options_updated(hass: HomeAssistant, entry: ConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_remove_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    await store_for(hass, entry.unique_id).async_remove()
