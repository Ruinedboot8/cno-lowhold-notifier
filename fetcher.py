"""Talk to any CNO tool page and return typed `Signal` records.

Every CNO tool here is an old ASP.NET WebForms page with no clean JSON API. It
POSTs a bundle of hidden state (__VIEWSTATE / __EVENTVALIDATION) back to itself
and returns an HTML page with the results table inside. Those hidden tokens are
minted fresh per page load and the server rejects stale ones, so each fetch must:

    1. GET the page              -> grab fresh hidden tokens + a session cookie
    2. Fill in our filters        -> from the tool's ToolSpec (see tools.py)
    3. "Press" the Update button  -> the results table only renders on that postback
    4. POST it back               -> full-page response containing the results table
    5. Parse the GridView1 table  -> list[Signal]

One CNOFetcher is bound to one ToolSpec, so the same code drives all four tools.
"""
from __future__ import annotations

import re
from typing import Optional

import requests
from bs4 import BeautifulSoup

from config import Config
from models import Signal
from tools import ToolSpec


class FetchError(RuntimeError):
    """Raised when we reach CNO but can't make sense of the response."""


class CNOFetcher:
    def __init__(self, config: Config, spec: ToolSpec):
        self.cfg = config
        self.spec = spec
        self.session = requests.Session()
        self.session.headers.update({"User-Agent": config.user_agent})
        self.last_skipped = 0

    # -- public API ---------------------------------------------------------
    def fetch(self) -> list[Signal]:
        html = self._get_page(self.spec.url)
        form, soup = self._harvest_form(html)
        self._apply_filters(form, soup)
        result_html = self._post_form(form)
        return self._parse_rows(result_html)

    def list_sportsbooks(self) -> list[str]:
        """The sportsbook names this tool's page offers (for --list-books)."""
        soup = BeautifulSoup(self._get_page(self.spec.url), "html.parser")
        return [label for label, _ in self._sportsbook_options(soup)]

    # -- steps --------------------------------------------------------------
    def _get_page(self, url: str) -> str:
        r = self.session.get(url, timeout=self.cfg.request_timeout)
        r.raise_for_status()
        return r.text

    def _harvest_form(self, html: str) -> tuple[dict, BeautifulSoup]:
        """Read every existing form field into a dict so we resubmit a *complete*
        form (ASP.NET validates that posted values match what it rendered).

        Note: unchecked checkboxes/radios are intentionally absent — that's how a
        real browser posts them. Fields we want to set that aren't here (e.g. an
        unselected radio group) are resolved from the page via `_set`'s fallback.
        """
        soup = BeautifulSoup(html, "html.parser")
        form: dict[str, str] = {}

        for inp in soup.find_all("input"):
            name = inp.get("name")
            if not name:
                continue
            itype = (inp.get("type") or "text").lower()
            if itype in ("text", "hidden", "password"):
                form[name] = inp.get("value", "")
            elif itype in ("checkbox", "radio"):
                if inp.has_attr("checked"):
                    form[name] = inp.get("value", "on")

        for sel in soup.find_all("select"):
            name = sel.get("name")
            if not name:
                continue
            chosen = first = None
            for opt in sel.find_all("option"):
                val = opt.get("value", "")
                if first is None:
                    first = val
                if opt.has_attr("selected"):
                    chosen = val
            form[name] = chosen if chosen is not None else (first or "")

        return form, soup

    def _apply_filters(self, form: dict, soup: BeautifulSoup) -> None:
        spec = self.spec

        # sportsbook: resolve the human name to this page's dropdown value
        self._set(form, soup, spec.sportsbook_fragment,
                  self._resolve_sportsbook_value(soup))

        # the tool's static filters (devig, profit strategy, sort, result count,
        # and tool-specific fields like boost type/percentage or reward)
        for fragment, value in spec.static_filters.items():
            self._set(form, soup, fragment, value)

        # mainline checkboxes: "on" to tick, absent to untick
        for frag in spec.mainline_fragments:
            key = self._find_key(form, frag) or self._find_name_in_soup(soup, frag)
            if key is None:
                continue
            if spec.mainlines_only:
                form[key] = "on"
            else:
                form.pop(key, None)

        # Trigger a full postback by "pressing" the Update button — the results
        # table only renders on this postback.
        form["__EVENTTARGET"] = ""
        form["__EVENTARGUMENT"] = ""
        update_key = self._find_button(form, soup, suffix="ButtonUpdate")
        if update_key:
            form[update_key] = "Update"
        # the disabled decoy button must never be submitted
        for k in list(form):
            if k.endswith("ButtonUpdate_Faux"):
                del form[k]

    def _post_form(self, form: dict) -> str:
        r = self.session.post(
            self.spec.url,
            data=form,
            timeout=self.cfg.request_timeout,
            headers={"Referer": self.spec.url,
                     "Content-Type": "application/x-www-form-urlencoded"},
        )
        r.raise_for_status()
        return r.text

    def _parse_rows(self, html: str) -> list[Signal]:
        soup = BeautifulSoup(html, "html.parser")
        table = soup.find("table", id=re.compile("GridView1"))
        if table is None:
            raise FetchError(
                f"results table (GridView1) not found in {self.spec.name} response")

        signals: list[Signal] = []
        skipped = 0
        for tr in table.find_all("tr"):
            tds = tr.find_all("td")
            if not tds:
                continue  # header row (uses <th>)
            cells = [td.get_text(" ", strip=True) for td in tds]
            # capture the raw UTC timestamp from the <datetime utc='...'> tag
            dt_tag = tr.find("datetime")
            if dt_tag and dt_tag.get("utc"):
                cells[3] = dt_tag.get("utc")
            try:
                signals.append(Signal.from_cells(
                    cells, tool=self.spec.tag, book=self.cfg.sportsbook,
                    metric_name=self.spec.metric_name, ev_label=self.spec.ev_label))
            except (ValueError, IndexError):
                skipped += 1
                continue
        self.last_skipped = skipped
        return signals

    # -- helpers ------------------------------------------------------------
    @staticmethod
    def _norm(s: str) -> str:
        """Lowercase and collapse whitespace, keeping punctuation."""
        return " ".join(s.split()).lower()

    def _sportsbook_options(self, soup: BeautifulSoup) -> list[tuple[str, str]]:
        """Every (name, dropdown-value) pair this page's sportsbook select offers."""
        sel = soup.find("select", attrs={"name": re.compile(self.spec.sportsbook_fragment)})
        if sel is None:
            raise FetchError(
                f"sportsbook dropdown not found on {self.spec.name} page")
        return [(opt.get_text(strip=True), opt.get("value", ""))
                for opt in sel.find_all("option")]

    def _resolve_sportsbook_value(self, soup: BeautifulSoup) -> str:
        """Turn the human name in SPORTSBOOK (e.g. 'FanDuel') into its dropdown
        value. Any book CNO lists works. Matching is forgiving about case/spacing
        and accepts an unambiguous partial; ambiguous/unknown names raise with the
        full list so you can fix .env. Read live so we survive CNO renumbering.
        """
        options = self._sportsbook_options(soup)
        wanted = self._norm(self.cfg.sportsbook)
        if not wanted:
            raise FetchError("SPORTSBOOK is blank in .env — set it to one book name")

        for label, value in options:            # exact (normalised) match wins
            if self._norm(label) == wanted:
                return value
        partial = [(label, value) for label, value in options
                   if wanted in self._norm(label)]
        if len(partial) == 1:
            return partial[0][1]

        names = ", ".join(label for label, _ in options)
        if len(partial) > 1:
            hits = ", ".join(label for label, _ in partial)
            raise FetchError(
                f"sportsbook {self.cfg.sportsbook!r} is ambiguous — matches {hits}. "
                f"Use one exact name. All books: {names}")
        raise FetchError(
            f"sportsbook {self.cfg.sportsbook!r} not found. Available: {names}")

    @staticmethod
    def _find_key(form: dict, fragment: str) -> Optional[str]:
        for k in form:
            if fragment in k:
                return k
        return None

    @staticmethod
    def _find_name_in_soup(soup: BeautifulSoup, fragment: str) -> Optional[str]:
        el = soup.find(attrs={"name": re.compile(re.escape(fragment))})
        return el.get("name") if el else None

    def _set(self, form: dict, soup: BeautifulSoup, fragment: str, value: str) -> None:
        """Set a field by name-fragment. Falls back to the page when the field
        isn't in the harvested form (e.g. an initially-unselected radio group)."""
        key = self._find_key(form, fragment) or self._find_name_in_soup(soup, fragment)
        if key is not None:
            form[key] = value

    def _find_button(self, form: dict, soup: BeautifulSoup, suffix: str) -> Optional[str]:
        for k in form:
            if k.endswith(suffix):
                return k
        el = soup.find("input", attrs={"name": re.compile(re.escape(suffix) + "$")})
        return el.get("name") if el else None
