"""Průvodce přidáním integrace: jedno okno, zbytek si integrace zjistí sama."""
from __future__ import annotations

import asyncio
import logging
from typing import Any

import aiohttp
import voluptuous as vol

from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_SCAN_INTERVAL, CONF_USERNAME
from homeassistant.core import callback
from homeassistant.helpers.aiohttp_client import async_create_clientsession
from homeassistant.helpers.selector import TextSelector, TextSelectorConfig, TextSelectorType

from . import async_crawl_and_store
from .api import CannotConnect, InvalidAuth, TecoError, TecoWebClient, UnknownLogin, normalize_base
from .support import CONF_SUPPORT_REMINDER
from .const import (
    CONF_ALL_VARIABLES, CONF_ALLOW_CONTROL, CONF_APPLIED_PREFIX, CONF_DEVICE_NAME, CONF_LOGIN, CONF_PREFIX, CONF_START_PAGE,
    DEFAULT_NAME, DEFAULT_PREFIX, DEFAULT_SCAN_INTERVAL, DOMAIN,
)
from .model import build_entities, load_templates, pages_from_store

_LOGGER = logging.getLogger(__name__)


_PASSWORD = TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD))


def _user_schema(d: dict) -> vol.Schema:
    return vol.Schema({
        vol.Required(CONF_HOST, default=d.get(CONF_HOST, "")): str,
        vol.Required(CONF_USERNAME, default=d.get(CONF_USERNAME, "")): str,
        vol.Required(CONF_PASSWORD): _PASSWORD,
        vol.Optional(CONF_PREFIX, default=d.get(CONF_PREFIX, DEFAULT_PREFIX)): str,
        vol.Optional(CONF_DEVICE_NAME, default=d.get(CONF_DEVICE_NAME, DEFAULT_NAME)): str,
        vol.Optional(CONF_ALLOW_CONTROL, default=d.get(CONF_ALLOW_CONTROL, True)): bool,
        vol.Optional(CONF_SCAN_INTERVAL, default=d.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)):
            vol.All(vol.Coerce(int), vol.Range(min=5, max=3600)),
    })


class TecoWebConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    def __init__(self) -> None:
        self._input: dict[str, Any] = {}
        self._client: TecoWebClient | None = None
        self._crawl_task: asyncio.Task | None = None
        self._summary: dict[str, str] = {}
        self._crawl_error: str | None = None
        self._note = ""

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            base = normalize_base(user_input[CONF_HOST])
            await self.async_set_unique_id(base.split("://", 1)[1].rstrip("/").lower())
            self._abort_if_unique_id_configured()
            session = async_create_clientsession(self.hass, cookie_jar=aiohttp.DummyCookieJar())
            client = TecoWebClient(session, user_input[CONF_HOST], user_input[CONF_USERNAME], user_input[CONF_PASSWORD])
            try:
                await client.login_try_variants()
            except CannotConnect:
                errors["base"] = "cannot_connect"
            except InvalidAuth:
                errors["base"] = "invalid_auth"
            except UnknownLogin:
                errors["base"] = "unknown_login"
            except Exception:  # noqa: BLE001
                _LOGGER.exception("Neočekávaná chyba při přihlášení")
                errors["base"] = "unknown"
            else:
                self._input = user_input
                self._client = client
                return await self.async_step_crawl()
        return self.async_show_form(step_id="user", data_schema=_user_schema(user_input or {}), errors=errors)

    async def async_step_crawl(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Prohledání stránek PLC s ukazatelem průběhu."""
        if self._crawl_task is None:
            self._crawl_task = self.hass.async_create_task(self._async_crawl())
        if not self._crawl_task.done():
            return self.async_show_progress(step_id="crawl", progress_action="crawl", progress_task=self._crawl_task)
        return self.async_show_progress_done(next_step_id="finish" if not self._crawl_error else "crawl_failed")

    async def _async_crawl(self) -> None:
        shown = 0.0

        def progress(fraction: float) -> None:
            # fronta stránek se při procházení prodlužuje, proto ukazatel nikdy necouvá
            nonlocal shown
            if hasattr(self, "async_update_progress") and fraction > shown:
                shown = min(0.99, fraction)
                self.async_update_progress(shown)

        try:
            # bez časového limitu: pomalé PLC s mnoha stránkami může potřebovat i desítky minut
            data = await async_crawl_and_store(self.hass, self._client, self.unique_id, progress=progress)
            pages = pages_from_store(data["pages"])
            lang = (self.hass.config.language or "en")[:2]
            self._note = ("\n\nOstatní stránky regulátoru se projdou na pozadí po přidání (a pak jednou denně); "
                          "co se na nich najde ze šablony, se doplní samo." if lang == "cs" else
                          "\n\nThe remaining controller pages are scanned in the background after setup (and daily); "
                          "anything from the template found there is added automatically.")
            templates = await self.hass.async_add_executor_job(load_templates)
            defs, tpl = build_entities(pages, templates, self._input.get(CONF_ALLOW_CONTROL, True))
            if not defs:
                self._crawl_error = "na stránkách regulátoru se nenašly žádné použitelné proměnné"
                return
            self._summary = {
                "pages": str(len(pages)), "variables": str(sum(len(p.vars) for p in pages.values())),
                "entities": str(len(defs)), "controls": str(sum(1 for d in defs if d.get("w"))),
                "template": tpl["name"] if tpl else "žádná (názvy podle stránek)",
                "note": "" if data.get("full") else self._note,
            }
        except TecoError as err:
            self._crawl_error = str(err)
        except Exception as err:  # noqa: BLE001 - průvodce nesmí zůstat viset
            _LOGGER.exception("Prohledání stránek selhalo")
            self._crawl_error = f"neočekávaná chyba: {err}"

    async def async_step_crawl_failed(self, user_input=None) -> ConfigFlowResult:
        return self.async_abort(reason="crawl_failed", description_placeholders={"error": self._crawl_error or ""})

    async def async_step_finish(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is None:
            return self.async_show_form(step_id="finish", data_schema=vol.Schema({}), description_placeholders=self._summary)
        i = self._input
        return self.async_create_entry(
            title=i.get(CONF_DEVICE_NAME) or DEFAULT_NAME,
            data={CONF_HOST: i[CONF_HOST], CONF_USERNAME: i[CONF_USERNAME], CONF_PASSWORD: i[CONF_PASSWORD],
                  CONF_LOGIN: self._client.login_form.as_dict(), CONF_START_PAGE: self._client.start_page,
                  CONF_APPLIED_PREFIX: None},
            options={CONF_PREFIX: i.get(CONF_PREFIX, DEFAULT_PREFIX), CONF_DEVICE_NAME: i.get(CONF_DEVICE_NAME, DEFAULT_NAME),
                     CONF_ALLOW_CONTROL: i.get(CONF_ALLOW_CONTROL, True), CONF_ALL_VARIABLES: False,
                     CONF_SCAN_INTERVAL: i.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)},
        )

    async def async_step_reauth(self, entry_data: dict[str, Any]) -> ConfigFlowResult:
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        entry = self._get_reauth_entry()
        if user_input is not None:
            session = async_create_clientsession(self.hass, cookie_jar=aiohttp.DummyCookieJar())
            client = TecoWebClient(session, entry.data[CONF_HOST], user_input[CONF_USERNAME], user_input[CONF_PASSWORD])
            try:
                await client.login_try_variants()
            except CannotConnect:
                errors["base"] = "cannot_connect"
            except InvalidAuth:
                errors["base"] = "invalid_auth"
            except TecoError:
                errors["base"] = "unknown_login"
            else:
                return self.async_update_reload_and_abort(entry, data_updates={
                    CONF_USERNAME: user_input[CONF_USERNAME], CONF_PASSWORD: user_input[CONF_PASSWORD],
                    CONF_LOGIN: client.login_form.as_dict()})
        return self.async_show_form(step_id="reauth_confirm", errors=errors, data_schema=vol.Schema({
            vol.Required(CONF_USERNAME, default=entry.data.get(CONF_USERNAME, "")): str,
            vol.Required(CONF_PASSWORD): _PASSWORD}))

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return TecoWebOptionsFlow()


class TecoWebOptionsFlow(OptionsFlow):
    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(data=user_input)
        o = self.config_entry.options
        return self.async_show_form(step_id="init", data_schema=vol.Schema({
            vol.Optional(CONF_PREFIX, default=o.get(CONF_PREFIX, DEFAULT_PREFIX)): str,
            vol.Optional(CONF_DEVICE_NAME, default=o.get(CONF_DEVICE_NAME, DEFAULT_NAME)): str,
            vol.Optional(CONF_ALLOW_CONTROL, default=o.get(CONF_ALLOW_CONTROL, True)): bool,
            vol.Optional(CONF_ALL_VARIABLES, default=o.get(CONF_ALL_VARIABLES, False)): bool,
            vol.Optional(CONF_SCAN_INTERVAL, default=o.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)):
                vol.All(vol.Coerce(int), vol.Range(min=5, max=3600)),
            vol.Optional(CONF_SUPPORT_REMINDER, default=o.get(CONF_SUPPORT_REMINDER, True)): bool,
        }))
