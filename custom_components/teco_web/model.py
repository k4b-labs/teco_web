"""Z nalezených stránek a šablon sestaví seznam entit (čistý Python, testovatelné bez HA).

Popis entity má stejné schéma jako uzel "Definice entit" v toku Node-RED:
  p stránka, n proměnná, k klíč (-> entity_id <druh>.<předpona><k>), d druh (sensor, binary_sensor,
  switch, number, select), name, t typ hodnoty (f číslo, b ano/ne, t čas, s text, dur hh:mm:ss -> min),
  u/dc/sc/ic jednotka / device_class / state_class / ikona, inv obrácená logika, off vypnutá v HA,
  w zapisovatelná, m způsob zápisu (sw přepínač, step šipky up/dn, seq posloupnost sOn/sOff),
  mn/mx/st rozsah a krok, lab popisky voleb (select z bitu).
"""
from __future__ import annotations

from dataclasses import asdict
import json
import os
import re
import unicodedata

from .discovery import NUM_TYPES, Page, Var, reg_key

TEMPLATE_DIR = os.path.join(os.path.dirname(__file__), "templates")
SERVICE_RE = re.compile(r"servis|heslo|password|login|přihlášení", re.I)


def slug(text: str) -> str:
    t = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "_", t).strip("_")


def load_templates() -> list[dict]:
    out = []
    for f in sorted(os.listdir(TEMPLATE_DIR)):
        if f.endswith(".json"):
            with open(os.path.join(TEMPLATE_DIR, f), encoding="utf-8") as fh:
                out.append(json.load(fh))
    return out


# ---------------------------------------------------------------- uložení výsledku prohledání
def pages_to_store(pages: dict[str, Page]) -> dict:
    return {name: {**{k: v for k, v in asdict(p).items() if k != "vars"},
                   "vars": [{k: v for k, v in asdict(x).items() if k not in ("pos", "layer", "value")} for x in p.vars]}
            for name, p in pages.items()}


def pages_from_store(data: dict) -> dict[str, Page]:
    pages = {}
    for name, p in data.items():
        vs = [Var(value="", pos=None, layer="", **v) for v in p["vars"]]
        pages[name] = Page(name=p["name"], title=p["title"], access=p.get("access"), xsl=p.get("xsl"),
                           links=p.get("links", []), vars=vs, arrows=p.get("arrows", []),
                           has_password=p.get("has_password", False))
    return pages


# ---------------------------------------------------------------- výběr šablony
def match_template(pages: dict[str, Page], templates: list[dict]) -> dict | None:
    found = {reg_key(v.name) for p in pages.values() for v in p.vars}
    best, best_score = None, 0.0
    for t in templates:
        keys = {reg_key(e["n"]) for e in t["entities"]}
        if not keys:
            continue
        score = len(keys & found) / len(keys)
        if score >= t.get("match_min", 0.6) and score > best_score:
            best, best_score = t, score
    return best


def _states_name(v: Var) -> str | None:
    """Dva různé texty stavů (např. "Zimní / Letní") poslouží jako název."""
    if not v.states or len(v.states) != 2:
        return None
    vals = [x.split(" / ")[0] for x in v.states.values()]
    if vals[0] == vals[1] or any(len(x) < 2 or re.match(r"^[%°]|^\d", x) for x in vals):
        return None
    return " / ".join(vals)


def _service_page(p: Page) -> bool:
    return p.has_password or any(v.role == "edit" and v.label and SERVICE_RE.search(v.label) for v in p.vars)


def _auto_def(page: Page, v: Var, allow_control: bool) -> dict | None:
    """Popis entity odvozený jen ze stránky (proměnná, která v šabloně není)."""
    states = " / ".join(v.states.values()) if v.states else ""
    if re.search(r"odhl[áa]sit|logout", states, re.I):
        return None                                  # tlačítko Odhlásit nikdy
    reg = "R" + str(v.reg) + (f".{v.bit}" if v.bit is not None else "")
    base = v.label or _states_name(v)
    d: dict = {"p": page.name, "n": v.name, "k": reg_key(v.name), "name": (base or page.title or page.name) + " · " + reg,
               "auto": 1}
    writable = allow_control and not _service_page(page)
    arrow = next((a for a in page.arrows if a["value"] == v.name), None)
    if v.type == "BOOL":
        d["t"] = "b"
        d["d"] = "switch" if (v.role == "switch" and writable) else "binary_sensor"
        if d["d"] == "switch":
            d.update(w=1, m="sw")
    elif v.type in NUM_TYPES:
        d["t"] = "f"
        unit = None if v.unit == "h" else v.unit
        if unit:
            d["u"] = unit
        if unit == "°C":
            d["dc"] = "temperature"
        if arrow and writable:
            d.update(d="number", up=arrow["up"], dn=arrow["down"], mn=-50, mx=150,
                     st=1 if re.search(r"\.0f$|_d$|_i$", v.name) else 0.1, w=1, m="step")
        else:
            d.update(d="sensor", sc="measurement")
    elif v.type == "TIME" and "ss" in v.fmt:
        d.update(d="sensor", t="dur", u="min", dc="duration", sc="measurement")
    elif v.type == "TIME":
        if arrow and writable:
            d.update(d="select", t="t", up=arrow["up"], dn=arrow["down"], st=30, w=1, m="step")
        else:
            d.update(d="sensor", t="s")
    else:
        d.update(d="sensor", t="s")
    return d


def build_entities(pages: dict[str, Page], templates: list[dict], allow_control: bool = True,
                   all_variables: bool = False) -> tuple[list[dict], dict | None]:
    """Vrátí (seznam popisů entit, použitá šablona)."""
    occ: dict[str, list[tuple[Page, Var]]] = {}
    for p in pages.values():
        for v in p.vars:
            occ.setdefault(reg_key(v.name), []).append((p, v))

    def pick(rk: str, prefer: str | None) -> tuple[Page, Var] | None:
        lst = occ.get(rk)
        if not lst:
            return None
        for p, v in lst:
            if prefer and p.name.upper() == prefer.upper():
                return p, v
        return max(lst, key=lambda pv: (pv[1].label is not None, pv[1].role in ("display", "switch")))

    def actual_name(page: Page, name: str) -> str:
        rk = reg_key(name)
        return next((v.name for v in page.vars if reg_key(v.name) == rk), name)

    tpl = match_template(pages, templates)
    out: list[dict] = []
    used: set[str] = set()
    protect: set[str] = set()
    if tpl:
        for e in tpl["entities"]:
            if e.get("up"):
                protect.update({reg_key(e["up"]), reg_key(e["dn"])})
            for s in (e.get("sOn") or []) + (e.get("sOff") or []):
                protect.add(reg_key(s[0]))
        for e in tpl["entities"]:
            rk = reg_key(e["n"])
            pv = pick(rk, e.get("p"))
            if not pv:
                continue
            page, var = pv
            used.add(rk)
            if e.get("skip"):
                continue
            if "d" in e:                                     # úplná definice ze šablony
                d = {**e, "p": page.name, "n": var.name}
                for f in ("up", "dn"):
                    if d.get(f):
                        d[f] = actual_name(page, d[f])
                for f in ("sOn", "sOff"):
                    if d.get(f):
                        d[f] = [[actual_name(page, s[0]), s[1]] for s in d[f]]
            else:                                            # jen název: zbytek ze stránky
                d = _auto_def(page, var, allow_control)
                if not d:
                    continue
                d.update(k=e["k"], name=e["name"])
                d.pop("auto", None)
                for f in ("off", "src", "u", "dc", "sc", "ic"):      # co šablona určuje, má přednost
                    if f in e:
                        d[f] = e[f]
                if reg_key(var.name) in protect and d.get("w"):
                    d = {**d, "d": "binary_sensor" if var.type == "BOOL" else "sensor"}
                    for f in ("w", "m", "up", "dn", "mn", "mx", "st"):
                        d.pop(f, None)
            if not allow_control and d.get("w"):
                d["d"] = {"switch": "binary_sensor", "number": "sensor", "select": "sensor"}.get(d["d"], d["d"])
                if d["d"] == "sensor" and d.get("t") == "t":
                    d["t"] = "s"
                if d["d"] == "sensor" and d.get("lab"):
                    d["d"] = "binary_sensor"
                d.pop("w", None)
            out.append(d)
    # ostatní proměnné (nejsou v šabloně):
    #  - se šablonou: jen s volbou "Přidat i ostatní nalezené proměnné", vždy jako zakázané,
    #  - bez šablony: pojmenované zapnuté, nepojmenované jen s volbou a zakázané.
    for rk, lst in occ.items():
        if rk in used or rk in protect or not re.match(r"^r\d", rk):
            continue
        page, var = pick(rk, None)
        if var.role in ("arrow", "button", "hidden"):
            continue
        named = bool(var.label or _states_name(var)) and var.role in ("display", "switch", "indicator", "edit")
        # se šablonou jen s volbou "Přidat i ostatní…", bez šablony stačí, že proměnná má název
        if not (all_variables or (tpl is None and named)):
            continue
        d = _auto_def(page, var, allow_control)
        if not d:
            continue
        if tpl is not None or not named:
            d["off"] = 1
        out.append(d)
    # jedinečné klíče
    seen: set[tuple[str, str]] = set()
    uniq = []
    for d in out:
        if (d["d"], d["k"]) in seen:
            continue
        seen.add((d["d"], d["k"]))
        uniq.append(d)
    return uniq, tpl
