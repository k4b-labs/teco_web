"""Pravidelné čtení stránek PLC a provádění příkazů (přepínače, šipky, posloupnosti)."""
from __future__ import annotations

import asyncio
from datetime import timedelta
import logging
import re

from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed, HomeAssistantError
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import CannotConnect, InvalidAuth, TecoError, TecoWebClient
from .const import DOMAIN, MAX_PRESSES, REQUEST_GAP, SEQ_WAIT, STEP_WAIT, SWITCH_WAIT
from .discovery import parse_values

_LOGGER = logging.getLogger(__name__)


def to_min(s: str) -> float:
    m = re.match(r"^(\d{1,2}):(\d{2})", str(s))
    return int(m.group(1)) * 60 + int(m.group(2)) if m else float("nan")


def convert(d: dict, raw: str | None):
    """Surová hodnota z PLC -> hodnota entity (stejně jako uzel "Zpracování dat")."""
    if raw is None:
        return None
    t = d.get("t")
    if t == "f":
        try:
            return float(raw)
        except ValueError:
            return None
    if t == "b":
        try:
            on = 1 if int(raw) else 0
        except ValueError:
            return None
        return 1 - on if d.get("inv") else on
    if t == "dur":
        p = raw.split(":")
        try:
            h, m, s = (int(x) for x in p)
        except ValueError:
            return None
        return round(h * 60 + m + s / 60, 2)
    return raw.strip()


class TecoCoordinator(DataUpdateCoordinator[dict[str, dict[str, str]]]):
    """data = {stránka: {proměnná: surová hodnota}}."""

    def __init__(self, hass: HomeAssistant, client: TecoWebClient, defs: list[dict], interval: int,
                 config_entry=None) -> None:
        super().__init__(hass, _LOGGER, config_entry=config_entry, name=DOMAIN,
                         update_interval=timedelta(seconds=interval))
        self.client = client
        self.defs = defs
        self.pages = list(dict.fromkeys(d["p"] for d in defs))
        self._cmd_lock = asyncio.Lock()

    async def _async_update_data(self) -> dict[str, dict[str, str]]:
        data: dict[str, dict[str, str]] = dict(self.data or {})
        errors = 0
        for page in self.pages:
            try:
                data[page] = parse_values(await self.client.read_page(page))
            except InvalidAuth as err:
                # HA pak sám nabídne zadání nového jména a hesla (reauth)
                raise ConfigEntryAuthFailed(f"Přihlášení k PLC selhalo: {err}") from err
            except CannotConnect as err:
                raise UpdateFailed(f"PLC je nedostupné: {err}") from err
            except TecoError as err:
                errors += 1
                data.pop(page, None)
                _LOGGER.debug("Stránku %s se nepodařilo načíst: %s", page, err)
            await asyncio.sleep(REQUEST_GAP)
        if errors == len(self.pages):
            raise UpdateFailed("Žádnou stránku PLC se nepodařilo načíst")
        return data

    def raw(self, d: dict) -> str | None:
        return (self.data or {}).get(d["p"], {}).get(d["n"])

    async def _read(self, page: str) -> dict[str, str]:
        vals = parse_values(await self.client.read_page(page))
        if not vals:
            raise HomeAssistantError(f"Stránka {page} nevrátila data")
        new = dict(self.data or {})
        new[page] = vals
        self.async_set_updated_data(new)
        return vals

    # ------------------------------------------------------------------ příkazy
    async def async_command(self, d: dict, target) -> None:
        """Provede příkaz z HA. Příkazy jdou po jednom, s kontrolou výsledku."""
        async with self._cmd_lock:
            try:
                if d.get("m") == "sw":
                    await self._switch(d, str(target))
                elif d.get("m") == "seq":
                    await self._seq(d, str(target))
                elif d.get("m") == "step":
                    await self._step(d, target)
                else:
                    raise HomeAssistantError(f"{d['k']}: entitu nelze ovládat")
            except TecoError as err:
                raise HomeAssistantError(f"{d['name']}: {err}") from err

    async def _post(self, page: str, name: str, value: str) -> None:
        status = await self.client.write(page, name, value)
        if status not in (200, 302):
            raise HomeAssistantError(f"Zápis {name} vrátil HTTP {status}")

    async def _switch(self, d: dict, target: str) -> None:
        await self._post(d["p"], d["n"], target)
        await asyncio.sleep(SWITCH_WAIT)
        vals = await self._read(d["p"])
        if vals.get(d["n"]) != target:
            raise HomeAssistantError(f"{d['name']}: hodnota se nezměnila ({vals.get(d['n'])})")

    async def _seq(self, d: dict, target: str) -> None:
        vals = await self._read(d["p"])
        if vals.get(d["n"]) == target:
            return
        steps = d["sOn"] if target == "1" else d["sOff"]
        for i, (name, value) in enumerate(steps):
            if i:
                await asyncio.sleep(SEQ_WAIT)
            await self._post(d["p"], name, value)
        await asyncio.sleep(SWITCH_WAIT)
        vals = await self._read(d["p"])
        if vals.get(d["n"]) != target:
            raise HomeAssistantError(f"{d['name']}: PLC změnu nepřijalo ({vals.get(d['n'])})")

    async def _step(self, d: dict, target) -> None:
        """Dokrokuje hodnotu šipkami: stisk = zápis opačné hodnoty bitu šipky, pak kontrola."""
        circ = d["d"] == "select"
        tgt = to_min(target) if circ else float(target)

        def diff(a, b):
            x = a - b
            if circ:
                x = ((x % 1440) + 1440) % 1440
                if x > 720:
                    x -= 1440
            return x

        eps = 0.5 if circ else 0.001
        vals = await self._read(d["p"])
        last = prev_abs = last_bit = None
        step_seen = None
        noprog = presses = 0
        while True:
            raw = vals.get(d["n"])
            cur = to_min(raw) if circ else float(raw) if raw not in (None, "") else float("nan")
            if cur != cur:
                raise HomeAssistantError(f"{d['name']}: nečitelná hodnota {raw}")
            delta = diff(tgt, cur)
            if last is not None:
                moved = diff(cur, last)
                if abs(moved) < eps:
                    noprog += 1
                    if noprog >= 2:
                        raise HomeAssistantError(f"{d['name']}: hodnota se nemění (limit PLC?), zůstává {raw}")
                else:
                    noprog = 0
                    step_seen = abs(moved)
                    if abs(delta) > prev_abs + eps:              # šipky jdou opačně: vrátit krok a skončit
                        back = d["dn"] if last_bit == d["up"] else d["up"]
                        await self._post(d["p"], back, "0" if vals.get(back) == "1" else "1")
                        await asyncio.sleep(STEP_WAIT)
                        await self._read(d["p"])
                        raise HomeAssistantError(f"{d['name']}: šipky jdou opačným směrem, vráceno zpět")
            est = step_seen or float(d.get("st") or 1)
            if abs(delta) < eps or abs(delta) <= est / 2 + eps / 10:
                return
            if presses >= MAX_PRESSES:
                raise HomeAssistantError(f"{d['name']}: překročen limit stisků, zůstává {raw}")
            bit = d["up"] if delta > 0 else d["dn"]
            presses += 1
            last, prev_abs, last_bit = cur, abs(delta), bit
            await self._post(d["p"], bit, "0" if vals.get(bit) == "1" else "1")
            await asyncio.sleep(STEP_WAIT)
            vals = await self._read(d["p"])
