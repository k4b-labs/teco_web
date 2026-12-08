"""Komunikace s webovým serverem PLC Tecomat: přihlášení, čtení stránek, zápis."""
from __future__ import annotations

import asyncio
import logging
from typing import Any
from urllib.parse import quote

import aiohttp

from . import protocol as P
from .discovery import Page, parse_page

_LOGGER = logging.getLogger(__name__)
TIMEOUT = aiohttp.ClientTimeout(total=15)


class TecoError(Exception):
    """Obecná chyba komunikace."""


class CannotConnect(TecoError):
    """PLC není dostupné."""


class InvalidAuth(TecoError):
    """Špatné jméno nebo heslo."""


class UnknownLogin(TecoError):
    """Nepodařilo se rozpoznat způsob přihlášení."""


def normalize_base(host: str) -> str:
    host = host.strip().rstrip("/")
    if not host.startswith(("http://", "https://")):
        host = "http://" + host
    return host + "/"


class TecoWebClient:
    """Klient jednoho PLC. Cookie si drží sám (nesdílí ji s jinými integracemi)."""

    def __init__(self, session: aiohttp.ClientSession, host: str, username: str, password: str,
                 login: dict | None = None) -> None:
        self._session = session
        self.base = normalize_base(host)
        self._user = username
        self._password = password
        self.login_form = P.LoginForm.from_dict(login) if login else None
        self._cookies: dict[str, str] = {}
        self._lock = asyncio.Lock()        # jeden požadavek na PLC najednou
        self._login_lock = asyncio.Lock()
        self.start_page: str | None = None

    # ------------------------------------------------------------------ HTTP
    async def _request(self, method: str, path: str, body: str | None = None, data_header: bool = False,
                       auth: bool = True) -> tuple[int, dict, bytes]:
        url = P.join(self.base, path)
        headers: dict[str, str] = {}
        if self._cookies:
            headers["Cookie"] = "; ".join(f"{k}={v}" for k, v in self._cookies.items())
        if data_header:
            headers["x-tecomat"] = "data"
        if body is not None:
            headers["Content-Type"] = "application/x-www-form-urlencoded"
        basic = None
        if auth and self.login_form and self.login_form.method == "basic":
            basic = aiohttp.BasicAuth(self._user, self._password)
        try:
            async with self._lock:
                async with self._session.request(method, url, data=body, headers=headers, allow_redirects=False,
                                                 timeout=TIMEOUT, auth=basic) as resp:
                    raw = await resp.read()
                    self._cookies.update(P.parse_set_cookie(resp.headers.getall("Set-Cookie", [])))
                    return resp.status, dict(resp.headers), raw
        except (aiohttp.ClientError, asyncio.TimeoutError, OSError) as err:
            raise CannotConnect(f"{url}: {err}") from err

    # ------------------------------------------------------------------ zjištění přihlášení
    async def detect_login(self) -> P.LoginForm:
        """Zjistí, jak se PLC přihlašuje (bez odeslání hesla)."""
        self._cookies.clear()
        path = "/"
        for _ in range(6):
            status, headers, raw = await self._request("GET", path, auth=False)
            loc = headers.get("Location")
            if status in (301, 302, 303, 307, 308) and loc and P.join(self.base, loc) != P.join(self.base, path):
                path = P.join(P.join(self.base, path), loc)
                continue
            break
        text = P.decode_body(raw, headers.get("Content-Type"))
        if status == 401:
            return P.LoginForm(method="basic")
        if status == 200 and "<INPUT NAME=" in text:
            self.start_page = P.page_from_location(path)
            return P.LoginForm(method="none")
        markup = text
        xsl = P.stylesheet_href(text)
        if xsl:
            s2, h2, r2 = await self._request("GET", P.join(P.join(self.base, path), xsl), auth=False)
            if s2 == 200:
                markup = P.decode_body(r2, h2.get("Content-Type"))
        form = P.find_form(markup)
        if not form:
            raise UnknownLogin(f"Na stránce {path} není přihlašovací formulář")
        scripts = markup
        for src in P.script_srcs(markup):
            s3, h3, r3 = await self._request("GET", P.join(P.join(self.base, path), src), auth=False)
            if s3 == 200:
                scripts += "\n" + P.decode_body(r3, h3.get("Content-Type"))
        cookie_name = next(iter(self._cookies), "")
        if "SoftPLC" in self._cookies:
            cookie_name = "SoftPLC"
        login = P.LoginForm(
            method="form",
            action=P.join(P.join(self.base, path), form["action"] or path).replace(self.base, "/"),
            login_page=P.join(self.base, path).replace(self.base, "/"),
            user_field=form["user"] or "USER",
            pass_field=form["password"],
            cookie_name=cookie_name,
            hash=P.detect_hash(scripts),
            extra_fields=form["hidden"] or None,
        )
        _LOGGER.debug("Rozpoznané přihlášení: %s", login)
        return login

    # ------------------------------------------------------------------ přihlášení
    async def login(self) -> str | None:
        """Přihlásí se; vrátí úvodní stránku (kam PLC přesměruje)."""
        async with self._login_lock:
            if self.login_form is None:
                self.login_form = await self.detect_login()
            lf = self.login_form
            if lf.method == "none":
                return self.start_page
            if lf.method == "basic":
                status, headers, raw = await self._request("GET", "/")
                if status == 401:
                    raise InvalidAuth
                self.start_page = P.page_from_location(headers.get("Location", "")) or self.start_page
                return self.start_page
            self._cookies.clear()
            await self._request("GET", lf.login_page or "/", auth=False)
            cookie_value = self._cookies.get(lf.cookie_name, "") if lf.cookie_name else ""
            body = P.login_body(lf, self._user, self._password, cookie_value)
            status, headers, raw = await self._request("POST", lf.action, body=body, auth=False)
            loc = headers.get("Location", "")
            text = P.decode_body(raw, headers.get("Content-Type"))
            if status in (301, 302, 303) and loc and not P.is_login_location(loc):
                self.start_page = P.page_from_location(loc) or self.start_page
                return self.start_page
            if status == 200 and "<INPUT NAME=" in text:
                return self.start_page
            code = P.login_error_code(text)
            if code == 1 or P.is_login_location(loc) or status in (401, 403) or code is not None:
                raise InvalidAuth(f"PLC odmítlo přihlášení (HTTP {status}, ACER {code})")
            raise UnknownLogin(f"Neočekávaná odpověď na přihlášení: HTTP {status}, Location {loc}")

    async def login_try_variants(self) -> str | None:
        """Pro průvodce: zkusí rozpoznaný způsob, při neúspěchu i heslo bez úprav."""
        if self.login_form is None:
            self.login_form = await self.detect_login()
        first = self.login_form
        try:
            return await self.login()
        except InvalidAuth:
            if first.method != "form" or first.hash == "plain":
                raise
        self.login_form = P.LoginForm(**{**first.as_dict(), "hash": "plain"})
        try:
            return await self.login()
        except InvalidAuth:
            self.login_form = first
            raise

    # ------------------------------------------------------------------ čtení a zápis
    async def _authed(self, method: str, path: str, body: str | None = None, data_header: bool = False):
        for attempt in range(2):
            status, headers, raw = await self._request(method, path, body=body, data_header=data_header)
            loc = headers.get("Location", "")
            if (status in (301, 302, 303) and P.is_login_location(loc)) or status == 401:
                if attempt == 0:
                    _LOGGER.debug("Přihlášení vypršelo (%s), přihlašuji znovu", path)
                    await self.login()
                    continue
                raise InvalidAuth("PLC opakovaně vyžaduje přihlášení")
            return status, headers, raw
        raise InvalidAuth

    async def read_page(self, page: str, full: bool = False) -> str:
        """Načte stránku <page>.XML. full=False: jen data (rychlejší)."""
        status, headers, raw = await self._authed("GET", f"/{page}.XML", data_header=not full)
        if status != 200:
            raise TecoError(f"{page}: HTTP {status}")
        return P.decode_body(raw, headers.get("Content-Type"))

    async def write(self, page: str, name: str, value: Any) -> int:
        """Zapíše hodnotu proměnné (stejně jako formulář na stránce). Vrátí HTTP status."""
        body = quote(name, safe="") + "=" + quote(str(value), safe="")
        status, _, _ = await self._authed("POST", f"/{page}.XML", body=body)
        return status

    # ------------------------------------------------------------------ prohledání stránek
    async def crawl(self, start: str | None, extra: list[str] | None = None, max_pages: int = 100,
                    gap: float = 0.5, progress=None, fetch_xsl: bool = True, follow_links: bool = True,
                    budget: float | None = None) -> tuple[dict[str, Page], dict[str, str]]:
        """Projde stránky (jen čte). fetch_xsl=False: jen hodnoty, bez vzhledu (rychlé).

        budget: časový limit v sekundách; po něm se skončí s tím, co je hotové.
        """
        loop = asyncio.get_running_loop()
        t0 = loop.time()
        queue = list(dict.fromkeys(p.upper() for p in ([start or self.start_page or "UVOD"] + (extra or []))))
        done: dict[str, Page] = {}
        failed: dict[str, str] = {}
        xsl_cache: dict[str, str] = {}
        while queue and len(done) + len(failed) < max_pages:
            if budget and loop.time() - t0 > budget:
                _LOGGER.warning("Prohledávání stránek PLC přerušeno po %.0f s (hotovo %d, ve frontě %d)",
                                loop.time() - t0, len(done), len(queue))
                for p in queue:
                    failed.setdefault(p, "časový limit")
                break
            page = queue.pop(0)
            if page in done or page in failed:
                continue
            t_page = loop.time()
            try:
                xml = await self.read_page(page, full=fetch_xsl)
                if "<INPUT NAME=" not in xml:
                    failed[page] = "bez dat"
                    continue
                xsl = None
                if fetch_xsl:
                    href = P.stylesheet_href(xml) or f"{page}.XSL"
                    key = href.split("?")[0].upper()
                    if key not in xsl_cache:
                        st, h, raw = await self._authed("GET", P.join(self.base, href.lstrip("/")))
                        xsl_cache[key] = P.decode_body(raw, h.get("Content-Type")) if st == 200 else ""
                    xsl = xsl_cache[key]
                parsed = parse_page(page, xml, xsl)
            except InvalidAuth:
                raise
            except TecoError as err:
                failed[page] = str(err)
                _LOGGER.debug("Stránka %s: %s", page, err)
                continue
            except Exception as err:  # noqa: BLE001 - chybná stránka nesmí zastavit prohledávání
                _LOGGER.warning("Stránku %s se nepodařilo rozebrat: %s", page, err)
                failed[page] = "rozbor: " + str(err)
                continue
            acc = parsed.access
            if acc and acc["page"] > acc["user"]:
                failed[page] = f"úroveň přístupu {acc['page']} > {acc['user']}"
            else:
                done[page] = parsed
            _LOGGER.debug("Stránka %s: %d proměnných, %.1f s", page, len(parsed.vars), loop.time() - t_page)
            if follow_links:
                for link in parsed.links:
                    L = link.upper()
                    if L not in done and L not in failed and L not in queue:
                        queue.append(L)
            if progress:
                progress(len(done) + len(failed), len(queue))
            await asyncio.sleep(gap)
        return done, failed
