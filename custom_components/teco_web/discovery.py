"""Rozbor stránek Tecomat WebMaker: XML (hodnoty) + XSL (vzhled).

Čistý Python bez závislostí na Home Assistant, aby šel testovat samostatně.
Přepis prototypu proto/tecoweb-parse.js (ověřeno na stránkách skutečného regulátoru:
všech 26 dvojic šipek z toku Node-RED v6 se našlo správně, levá šipka = nahoru).
"""
from __future__ import annotations

from dataclasses import dataclass, field
import html
import math
import re

NAME_RE = re.compile(r"^__([A-Z])(\d+)(?:\.(\d+))?_([A-Z]+)(?:\[(\d+)\])?_(.*)$")
INPUT_RE = re.compile(r'<INPUT\s+NAME="([^"]*)"\s+VALUE="([^"]*)"\s*/>')
ACCESS_RE = re.compile(r'<ACCESS\s+PAGE_LEVEL="(\d+)"\s+USER_LEVEL="(\d+)"(?:\s+UCID="(\d+)")?')
XSLREF_RE = re.compile(r'<\?xml-stylesheet[^>]*href="([^"]+)"')
TAG_RE = re.compile(r"<(/?)([a-zA-Z:]+)((?:[^>\"']|\"[^\"]*\"|'[^']*')*)>")
UNIT_RE = re.compile(
    r"^(°C|°|%|kWh|MWh|Wh|kW|W|h|min|s|bar|kPa|Pa|l/min|m3/h|m³/h|V|A|Hz|K|ppm|l|m3|m³|°C/h|K/h|Kč|EUR|€|dní|dny|den)$",
    re.I,
)
NUM_TYPES = {"REAL", "LREAL", "INT", "UINT", "DINT", "UDINT", "SINT", "USINT", "WORD", "BYTE", "DWORD"}
ARROW_VALUE_TYPES = NUM_TYPES | {"TIME", "TOD"}
TEXT_TAGS = {"div", "span", "p", "td", "a", "option"}
ELEM_TAGS = {"input", "div", "a", "span", "p", "td", "img", "select", "option", "textarea", "button"}


def reg_key(name: str) -> str:
    """Klíč registru bez formátu: __R2399.1_BOOL_i -> r2399_1 (stejný registr = stejná proměnná)."""
    m = re.match(r"^__[A-Z](\d+)(?:\.(\d+))?_", name)
    if not m:
        return re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")
    return "r" + m.group(1) + ("_" + m.group(2) if m.group(2) is not None else "")


def parse_name(name: str) -> dict:
    m = NAME_RE.match(name)
    if not m:
        return {"reg": None, "bit": None, "type": "UNKNOWN", "fmt": ""}
    return {
        "reg": int(m.group(2)),
        "bit": int(m.group(3)) if m.group(3) is not None else None,
        "type": m.group(4),
        "fmt": m.group(6),
    }


def parse_values(xml: str) -> dict[str, str]:
    """Hodnoty proměnných ze stránky (stačí i odpověď s hlavičkou x-tecomat: data)."""
    return {html.unescape(n): html.unescape(v) for n, v in INPUT_RE.findall(xml)}


@dataclass
class Var:
    idx: int
    name: str
    value: str
    reg: int | None
    bit: int | None
    type: str
    fmt: str
    role: str = "hidden"
    label: str | None = None
    unit: str | None = None
    states: dict[str, str] | None = None
    pos: dict | None = None
    layer: str = ""
    arrow_of: str | None = None

    @property
    def key(self) -> str:
        return reg_key(self.name)


@dataclass
class Page:
    name: str
    title: str
    access: dict | None
    xsl: str | None
    links: list[str]
    vars: list[Var]
    arrows: list[dict] = field(default_factory=list)  # {"value", "up", "down"}
    has_password: bool = False


def _style_num(style: str, key: str) -> float | None:
    m = re.search(r"(?:^|;|\s)" + key + r":\s*(-?\d+(?:\.\d+)?)px", style or "")
    return float(m.group(1)) if m else None


def _attr(attrs: str, name: str) -> str | None:
    m = re.search(r'(?:^|\s)' + name + r'="([^"]*)"', attrs)
    return m.group(1) if m else None


def parse_xml(xml: str) -> dict:
    acc = ACCESS_RE.search(xml)
    xsl = XSLREF_RE.search(xml)
    title = re.search(r'<PAGE\s+TITLE="([^"]*)"', xml)
    return {
        "inputs": [(html.unescape(n), html.unescape(v)) for n, v in INPUT_RE.findall(xml)],
        "access": {"page": int(acc.group(1)), "user": int(acc.group(2)), "ucid": acc.group(3)} if acc else None,
        "xsl": xsl.group(1) if xsl else None,
        "title": title.group(1).strip() if title else "",
    }


def parse_xsl(xsl: str) -> dict:
    res: dict = {"title": "", "links": [], "texts": [], "refs": [], "has_password": False}
    t = re.search(r"<title>([\s\S]*?)</title>", xsl, re.I)
    if t:
        res["title"] = html.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]*>", " ", t.group(1))).strip())
    links: list[str] = []
    for m in re.finditer(r'href="([^"?#]+\.XML)(?:\?[^"]*)?"', xsl, re.I):
        if m.group(1) not in links:
            links.append(m.group(1))
    for m in re.finditer(r"location(?:\.href)?\s*=\s*['\"]([^'\"?#]+\.XML)", xsl, re.I):
        if m.group(1) not in links:
            links.append(m.group(1))
    res["links"] = links
    res["has_password"] = bool(re.search(r'type="password"', xsl, re.I))

    cond_stack: list[dict] = []
    form_stack: list[dict] = []
    for m in TAG_RE.finditer(xsl):
        close, tag, attrs = m.group(1) == "/", m.group(2).lower(), m.group(3)
        self_close = attrs.rstrip().endswith("/")
        if tag == "xsl:if":
            if close:
                if cond_stack:
                    cond_stack.pop()
                continue
            test = _attr(attrs, "test")
            cm = re.search(r"INPUT\[(\d+)\]/@VALUE\s*(!?=)\s*'?([^'\"]*?)'?\s*$", html.unescape(test or ""))
            cond_stack.append({"n": int(cm.group(1)), "op": cm.group(2), "v": cm.group(3)} if cm else {"n": None})
            continue
        if tag == "form":
            if close:
                if form_stack:
                    form_stack.pop()
                continue
            st = _attr(attrs, "style") or ""
            if not self_close:
                form_stack.append({"top": _style_num(st, "top"), "left": _style_num(st, "left")})
            continue
        if close or tag not in ELEM_TAGS:
            continue
        st = _attr(attrs, "style") or ""
        form = form_stack[-1] if form_stack else None
        top, left = _style_num(st, "top"), _style_num(st, "left")
        if top is None and form:
            top, left = form["top"], form["left"]
        hidden = bool(re.search(r"visibility:\s*hidden|display:\s*none", st))
        img_m = re.search(r"background-image:\s*url\(([^)]*)\)", st)
        img = img_m.group(1) if img_m else None
        conds = [dict(c) for c in cond_stack if c["n"] is not None]
        text = ""
        if not self_close and tag in TEXT_TAGS:
            tm = re.match(r"^([^<]*)<", xsl[m.end(): m.end() + 400])
            if tm:
                text = re.sub(r"\s+", " ", html.unescape(tm.group(1))).strip()
        base = {
            "tag": tag, "top": top, "left": left, "width": _style_num(st, "width"), "height": _style_num(st, "height"),
            "hidden": hidden, "img": img, "conds": conds, "font": _style_num(st, "font-size"),
        }
        val_ref = re.search(r'value="\{INPUT\[(\d+)\]/@VALUE\}"', attrs)
        name_ref = re.search(r'name="\{INPUT\[(\d+)\]/@NAME\}"', attrs)
        type_attr = _attr(attrs, "type") or ""
        readonly = "readonly" in attrs
        if tag == "input" and type_attr == "hidden" and name_ref:
            res["refs"].append({**base, "n": int(name_ref.group(1)), "kind": "post", "post": _attr(attrs, "value")})
        elif tag == "input" and val_ref:
            res["refs"].append({**base, "n": int(val_ref.group(1)), "kind": "edit" if (not readonly and name_ref) else "display"})
        elif tag == "select" and name_ref:
            res["refs"].append({**base, "n": int(name_ref.group(1)), "kind": "select"})
        elif tag == "option":
            res["refs"].append({**base, "n": None, "kind": "option", "post": _attr(attrs, "value"), "text": text})
        else:
            if "imgsub" in attrs:
                last = res["refs"][-1] if res["refs"] else None
                if last and last["kind"] == "post" and "btn_img" not in last:
                    last["btn_img"] = img or ""
                    last["hidden"] = last["hidden"] or hidden
                    if base["width"]:
                        last["width"], last["height"] = base["width"], base["height"]
            if text and top is not None:
                res["texts"].append({**base, "text": text})
            elif top is not None and conds:
                res["refs"].append({**base, "n": None, "kind": "shape", "text": text})
    return res


def _layer(conds: list[dict], skip: int | None = None) -> str:
    return ",".join(str(n) for n in sorted({c["n"] for c in conds if c["n"] != skip}))


def _sub_layer(a: str, b: str) -> bool:
    if not a:
        return True
    bs = set((b or "").split(","))
    return all(x in bs for x in a.split(","))


def parse_page(page: str, xml: str, xsl: str | None) -> Page:
    X = parse_xml(xml)
    S = parse_xsl(xsl) if xsl else {"title": "", "links": [], "texts": [], "refs": [], "has_password": False}
    vs = [Var(idx=i + 1, name=n, value=v, **parse_name(n)) for i, (n, v) in enumerate(X["inputs"])]
    extra = {v.idx: {"roles": set(), "posts": {}, "state_texts": {}, "cond_use": 0, "display_pos": False} for v in vs}

    def V(n):
        return vs[n - 1] if n and 0 < n <= len(vs) else None

    def set_pos(v: Var, r: dict, layer: str):
        if v.pos is None and r["top"] is not None:
            v.pos = {"top": r["top"], "left": r["left"], "w": r["width"] or 0, "h": r["height"] or 0}
            v.layer = layer

    for r in S["refs"]:
        v = V(r["n"]) if r["n"] is not None else None
        if v:
            e = extra[v.idx]
            lay = _layer(r["conds"], r["n"])
            if r["kind"] == "display":
                e["roles"].add("display")
                if not e["display_pos"]:
                    v.pos = None
                    set_pos(v, r, lay)
                    e["display_pos"] = True
            elif r["kind"] in ("edit", "select"):
                e["roles"].add(r["kind"])
                set_pos(v, r, lay)
            elif r["kind"] == "post":
                e["roles"].add("post")
                set_pos(v, r, lay)
                own = [c for c in r["conds"] if c["n"] == r["n"]]
                key = ("eq" if own[-1]["op"] == "=" else "ne") + own[-1]["v"] if own else "any"
                e["posts"].setdefault(key, set()).add(r.get("btn_img", ""))
        for c in r["conds"]:
            if V(c["n"]):
                extra[c["n"]]["cond_use"] += 1
    for t in S["texts"]:
        for c in t["conds"]:
            v = V(c["n"])
            if not v:
                continue
            extra[v.idx]["cond_use"] += 1
            if c is t["conds"][-1]:
                key = c["v"] if c["op"] == "=" else "!" + c["v"]
                extra[v.idx]["state_texts"].setdefault(key, []).append(t["text"])
                if v.pos is None:
                    v.pos = {"top": t["top"], "left": t["left"], "w": t["width"] or 0, "h": t["height"] or 0}
                    v.layer = _layer(t["conds"][:-1])
    for r in S["refs"]:
        if r["kind"] == "shape" and r["conds"]:
            v = V(r["conds"][-1]["n"])
            if v and v.pos is None:
                v.pos = {"top": r["top"], "left": r["left"], "w": r["width"] or 0, "h": r["height"] or 0}
                v.layer = _layer(r["conds"][:-1])

    # role
    for v in vs:
        e = extra[v.idx]
        if "edit" in e["roles"]:
            v.role = "edit"
        elif "select" in e["roles"]:
            v.role = "select"
        elif "post" in e["roles"]:
            i0, i1 = e["posts"].get("eq0", set()), e["posts"].get("ne0", set())
            same = bool(i0) and bool(i1) and i0 <= i1
            one_empty = ("" in i0) != ("" in i1)
            v.role = "button" if (same or one_empty or not i0 or not i1) else "switch"
        elif "display" in e["roles"]:
            v.role = "display"
        elif e["cond_use"]:
            v.role = "indicator"
        if e["state_texts"]:
            v.states = {k: " / ".join(dict.fromkeys(t)) for k, t in e["state_texts"].items()}

    # popisky (v rámci stejné vrstvy stránky)
    state_vars = {v.idx for v in vs if v.states}
    texts, seen = [], set()
    for t in S["texts"]:
        last = t["conds"][-1] if t["conds"] else None
        is_state = bool(last and last["n"] in state_vars)
        layer = _layer(t["conds"][:-1] if is_state else t["conds"])
        k = (t["text"], t["top"], t["left"], layer)
        if k in seen:
            continue
        seen.add(k)
        texts.append({**t, "layer": layer, "is_state": is_state})

    def is_num(s):
        return re.match(r"^[-+]?\d+([.,]\d+)?$", s) is not None

    LT = [t for t in texts if not (t["top"] < 45 and (t["font"] or 0) >= 30) and not re.match(r"^odhl[áa]sit$", t["text"], re.I)
          and not t["is_state"] and not UNIT_RE.match(t["text"]) and not is_num(t["text"]) and len(t["text"]) >= 2]
    UT = [t for t in texts if UNIT_RE.match(t["text"])]
    clean = lambda s: re.sub(r"^[-–\s]+", "", s)  # noqa: E731
    for v in vs:
        if v.role == "hidden":
            continue
        if v.states and len(v.states) == 1:
            v.label = clean(next(iter(v.states.values())).split(" / ")[0])
        if not v.pos:
            continue
        if not v.label:
            cy = v.pos["top"] + min(v.pos["h"] or 30, 60) / 2
            cx = v.pos["left"] + (v.pos["w"] or 60) / 2
            row = col = None
            rs = cs = 1e9
            for t in LT:
                if not _sub_layer(t["layer"], v.layer):
                    continue
                tw = t["width"] or len(t["text"]) * (t["font"] or 16) * 0.55
                ty = t["top"] + (t["font"] or 16) * 0.6
                dy, dx = abs(ty - cy), v.pos["left"] - (t["left"] + tw)
                if dy <= 25 and -10 < dx < 450 and dx + dy * 4 < rs:
                    rs, row = dx + dy * 4, t
                tcx, up = t["left"] + tw / 2, v.pos["top"] - t["top"]
                if 15 < up < 320 and abs(tcx - cx) < max(70, tw / 2):
                    sc = up + abs(tcx - cx) * 2
                    if sc < cs:
                        cs, col = sc, t
            parts = []
            if row:
                parts.append(row["text"])
            if col and (not row or col["text"] != row["text"]) and (not row or rs > 40 or cs < 120):
                parts.append(col["text"])
            if parts:
                v.label = " – ".join(clean(p) for p in parts)
        if v.role in ("display", "edit"):
            best, bs = None, 1e9
            for t in UT:
                if not _sub_layer(t["layer"], v.layer):
                    continue
                dx, dy = t["left"] - v.pos["left"], abs(t["top"] - v.pos["top"])
                if 0 < dx < (v.pos["w"] or 80) + 60 and dy < 25 and dx + dy * 3 < bs:
                    bs, best = dx + dy * 3, t["text"]
            if best:
                v.unit = best

    # šipky: vzor [šipka][šipka][hodnota] ve stejné vrstvě, jinak dvě nejbližší tlačítka
    buttons = [b for b in vs if b.role == "button" and b.pos and (b.pos["w"] or 0) * (b.pos["h"] or 0) < 120 * 120]
    cand = []
    for v in vs:
        if v.role != "display" or not v.pos or v.type not in ARROW_VALUE_TYPES:
            continue
        cy = v.pos["top"] + 15
        same = [b for b in buttons if b.layer == v.layer]
        row = sorted([b for b in same if abs(b.pos["top"] + (b.pos["h"] or 40) / 2 - cy) < 25 and b.pos["left"] < v.pos["left"]],
                     key=lambda b: -b.pos["left"])
        pair = None
        if len(row) >= 2 and v.pos["left"] - (row[0].pos["left"] + (row[0].pos["w"] or 40)) < 60 \
                and row[0].pos["left"] - (row[1].pos["left"] + (row[1].pos["w"] or 40)) < 40:
            pair = [row[1], row[0]]
        else:
            cx = v.pos["left"] + (v.pos["w"] or 60) / 2
            near = sorted(
                [(math.hypot(b.pos["left"] + (b.pos["w"] or 40) / 2 - cx, b.pos["top"] + (b.pos["h"] or 40) / 2 - cy), b) for b in same],
                key=lambda x: x[0])
            near = [x for x in near if x[0] < 160]
            if len(near) >= 2:
                pair = sorted([near[0][1], near[1][1]], key=lambda b: (b.pos["left"], b.pos["top"]))
        if pair:
            cand.append((v, pair[0], pair[1]))
    owner: dict[str, tuple[str, float]] = {}
    for v, a, b in cand:
        for x in (a, b):
            d = abs(v.pos["left"] - x.pos["left"])
            if x.name not in owner or owner[x.name][1] > d:
                owner[x.name] = (v.name, d)
    arrows = []
    for v, a, b in cand:
        if owner[a.name][0] == v.name and owner[b.name][0] == v.name:
            arrows.append({"value": v.name, "up": a.name, "down": b.name})
            a.role = b.role = "arrow"
            a.arrow_of = b.arrow_of = v.name

    links = [re.sub(r"\.XML$", "", l, flags=re.I) for l in S["links"]]
    return Page(
        name=page,
        title=S["title"] or X["title"] or page,
        access=X["access"],
        xsl=X["xsl"],
        links=[l for l in links if l.upper() != page.upper()],
        vars=vs,
        arrows=arrows,
        has_password=S["has_password"],
    )
