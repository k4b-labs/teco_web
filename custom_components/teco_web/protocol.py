"""Rozpoznání přihlašovací stránky a výpočet hesla (čistý Python, bez HA a aiohttp)."""
from __future__ import annotations

from dataclasses import dataclass, asdict
import hashlib
import html
import re
from urllib.parse import quote, urljoin


@dataclass
class LoginForm:
    """Jak se přihlásit. Ukládá se do nastavení integrace."""

    method: str = "form"            # none | basic | form
    action: str = ""                # cesta, kam se posílá formulář (např. /syswww/LOGIN.XML)
    login_page: str = ""            # cesta přihlašovací stránky (kvůli cookie)
    user_field: str = "USER"
    pass_field: str = "PASS"
    cookie_name: str = ""           # např. SoftPLC
    hash: str = "plain"             # plain | sha1_cookie | md5_cookie | sha256_cookie | sha1 | md5 | sha256
    extra_fields: dict | None = None

    def as_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> "LoginForm":
        return cls(**{k: v for k, v in d.items() if k in cls.__dataclass_fields__})


def decode_body(raw: bytes, content_type: str | None = None) -> str:
    """Dekóduje odpověď podle deklarace v XML / hlavičce (stránky PLC bývají windows-1250)."""
    head = raw[:300].decode("latin-1", "replace")
    m = re.search(r'encoding="([^"]+)"', head, re.I) or re.search(r"charset=([\w-]+)", content_type or "", re.I) \
        or re.search(r'charset="?([\w-]+)', head, re.I)
    enc = (m.group(1) if m else "utf-8").lower()
    if enc in ("windows-1250", "cp1250", "win-1250"):
        enc = "cp1250"
    try:
        text = raw.decode(enc, "replace")
    except LookupError:
        text = raw.decode("utf-8", "replace")
    return text.lstrip("﻿")


def parse_set_cookie(headers: list[str]) -> dict[str, str]:
    out: dict[str, str] = {}
    for h in headers:
        m = re.match(r"\s*([^=;\s]+)=([^;]*)", h)
        if m:
            out[m.group(1)] = m.group(2)
    return out


def stylesheet_href(text: str) -> str | None:
    m = re.search(r'<\?xml-stylesheet[^>]*href="([^"]+)"', text)
    return m.group(1) if m else None


def script_srcs(text: str) -> list[str]:
    return re.findall(r'<script[^>]*src="([^"]+)"', text, re.I)


def find_form(markup: str) -> dict | None:
    """Najde přihlašovací formulář (v HTML nebo v XSL): action, metodu, pole jména a hesla."""
    forms = list(re.finditer(r"<form\b([^>]*)>([\s\S]*?)</form>", markup, re.I))
    for i, fm in enumerate(forms):
        attrs, body = fm.group(1), fm.group(2)
        inputs = re.findall(r"<input\b([^>]*)>", body, re.I)
        if not any(re.search(r'type="password"', a, re.I) for a in inputs) and len(forms) == 1:
            # XSL: pole jsou ve vlastních šablonách (xsl:apply-templates) mimo <form>
            inputs = re.findall(r"<input\b([^>]*)>", markup, re.I)
        pw = user = None
        hidden = {}
        for a in inputs:
            typ = (re.search(r'type="([^"]*)"', a, re.I) or [None, "text"])[1].lower()
            name = (re.search(r'name="([^"]*)"', a, re.I) or [None, None])[1]
            if not name or "{" in name:
                continue
            if typ == "password" and not pw:
                pw = name
            elif typ in ("text", "email", "") and not user:
                user = name
            elif typ == "hidden":
                val = (re.search(r'value="([^"]*)"', a, re.I) or [None, ""])[1]
                if "{" not in val:
                    hidden[name] = html.unescape(val)
        if pw:
            action = (re.search(r'action="([^"]*)"', attrs, re.I) or [None, ""])[1]
            method = (re.search(r'method="([^"]*)"', attrs, re.I) or [None, "POST"])[1].upper()
            onsubmit = (re.search(r'onsubmit="([^"]*)"', attrs, re.I) or [None, ""])[1]
            return {"action": html.unescape(action), "method": method, "user": user, "password": pw,
                    "hidden": hidden, "onsubmit": onsubmit}
    return None


def detect_hash(scripts: str) -> str:
    """Zjistí ze skriptů přihlašovací stránky, jak se upravuje heslo před odesláním.

    Teco (SoftPLC): PASS = sha1Hash(unescape(cookie SoftPLC) + heslo).
    """
    s = scripts
    uses_cookie = "document.cookie" in s
    for algo, pats in (("sha1", (r"sha1", r"hex_sha1")), ("sha256", (r"sha256",)), ("md5", (r"\bmd5", r"hex_md5"))):
        if any(re.search(p + r"\w*\s*\(", s, re.I) for p in pats) and re.search(r"PASS|pass|password", s):
            return algo + ("_cookie" if uses_cookie else "")
    return "plain"


def hash_password(scheme: str, password: str, cookie_value: str) -> str:
    from urllib.parse import unquote

    if scheme == "plain":
        return password
    algo, _, salt = scheme.partition("_")
    data = (unquote(cookie_value) + password) if salt == "cookie" else password
    h = hashlib.new(algo)
    h.update(data.encode("latin-1", "replace"))
    return h.hexdigest()


def login_body(form: LoginForm, username: str, password: str, cookie_value: str) -> str:
    fields = dict(form.extra_fields or {})
    fields[form.user_field] = username
    fields[form.pass_field] = hash_password(form.hash, password, cookie_value)
    return "&".join(quote(k, safe="") + "=" + quote(v, safe="") for k, v in fields.items())


def login_error_code(text: str) -> int | None:
    """Teco login.xml: <ACER VALUE="1"/> = špatné jméno nebo heslo."""
    m = re.search(r'<ACER\s+VALUE="(\d+)"', text)
    return int(m.group(1)) if m else None


def page_from_location(location: str) -> str | None:
    m = re.search(r"/?([A-Za-z0-9_]+)\.XML(?:\?|$)", location or "", re.I)
    return m.group(1).upper() if m else None


def is_login_location(location: str) -> bool:
    return bool(re.search(r"login", location or "", re.I))


def join(base: str, path: str) -> str:
    return urljoin(base, path)
