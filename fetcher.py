"""Talk to the CNO Low Hold page and return typed Opportunity records (Milestone 1).

Why this is more than a simple GET: the Low Hold page is an old ASP.NET WebForms
page. It has no clean JSON API. Instead it POSTs a bundle of hidden state
(__VIEWSTATE / __EVENTVALIDATION) back to itself and gets an HTML page back with
the results table inside. Those hidden tokens are minted fresh on every page load
and the server rejects stale ones, so each fetch must:

    1. GET the page            -> grab fresh hidden tokens + a session cookie
    2. Fill in our filters      -> DraftKings, odds range, liquidity, mainlines...
    3. POST it back             -> full-page response containing the results table
    4. Parse the table          -> list[Opportunity]
"""
from __future__ import annotations

import re
from typing import Optional

import requests
from bs4 import BeautifulSoup

from config import Config
from models import Opportunity

# Fragments of the ASP.NET control names we care about. We match by fragment so a
# change to the outer container prefix (ctl00$ctl00$...) doesn't break us.
F_SPORTSBOOK = "DropDownListSportsbookSite_All"
F_SORTBY = "DropDownListSortBy"
F_MIN_ODDS = "TextBoxMinimumOdds"
F_MAX_ODDS = "TextBoxMaximumOdds"
F_MIN_LIQ = "TextBoxMinimumLiquidity"
F_LOWHOLD_MAIN = "CheckBoxIsMain"
F_HEDGE_MAIN = "CheckBoxHedgeBook_IsMain"
F_MAX_RESULTS = "TextBoxMaximumResultCount"

SORT_VALUES = {"value%": "1", "value": "1", "roi%": "2", "roi": "2"}


class FetchError(RuntimeError):
    """Raised when we reach CNO but can't make sense of the response."""


class CNOFetcher:
    def __init__(self, config: Config):
        self.cfg = config
        self.session = requests.Session()
        self.session.headers.update({"User-Agent": config.user_agent})

    # -- public API ---------------------------------------------------------
    def fetch_opportunities(self) -> list[Opportunity]:
        html = self._get_page()
        form, soup = self._harvest_form(html)
        self._apply_filters(form, soup)
        result_html = self._post_form(form)
        return self._parse_rows(result_html)

    # -- steps --------------------------------------------------------------
    def _get_page(self) -> str:
        r = self.session.get(self.cfg.cno_url, timeout=self.cfg.request_timeout)
        r.raise_for_status()
        return r.text

    def _harvest_form(self, html: str) -> tuple[dict, BeautifulSoup]:
        """Read every existing form field into a dict so we resubmit a *complete*
        form (ASP.NET validates that posted values match what it rendered)."""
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
                # unchecked boxes are simply absent from a real browser POST
                if inp.has_attr("checked"):
                    form[name] = inp.get("value", "on")

        for sel in soup.find_all("select"):
            name = sel.get("name")
            if not name:
                continue
            chosen = None
            first = None
            for opt in sel.find_all("option"):
                val = opt.get("value", "")
                if first is None:
                    first = val
                if opt.has_attr("selected"):
                    chosen = val
            form[name] = chosen if chosen is not None else (first or "")

        return form, soup

    def _apply_filters(self, form: dict, soup: BeautifulSoup) -> None:
        cfg = self.cfg
        self._set(form, F_SPORTSBOOK, self._resolve_sportsbook_value(soup))
        self._set(form, F_SORTBY, SORT_VALUES.get(cfg.sort_by.strip().lower(), "1"))
        self._set(form, F_MIN_ODDS, str(cfg.min_odds))
        self._set(form, F_MAX_ODDS, str(cfg.max_odds))
        self._set(form, F_MIN_LIQ, str(cfg.min_liquidity))
        self._set(form, F_MAX_RESULTS, str(cfg.max_results))

        # mainline checkboxes: present+"on" to tick, absent to untick
        for frag in (F_LOWHOLD_MAIN, F_HEDGE_MAIN):
            key = self._find_key(form, frag) or self._find_name_in_soup(soup, frag)
            if key is None:
                continue
            if cfg.mainlines_only:
                form[key] = "on"
            else:
                form.pop(key, None)

        # Trigger a normal full postback by "pressing" the Update button.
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
            self.cfg.cno_url,
            data=form,
            timeout=self.cfg.request_timeout,
            headers={"Referer": self.cfg.cno_url,
                     "Content-Type": "application/x-www-form-urlencoded"},
        )
        r.raise_for_status()
        return r.text

    def _parse_rows(self, html: str) -> list[Opportunity]:
        soup = BeautifulSoup(html, "html.parser")
        table = soup.find("table", id=re.compile("GridView1"))
        if table is None:
            raise FetchError("results table (GridView1) not found in POST response")

        opportunities: list[Opportunity] = []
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
                opportunities.append(Opportunity.from_cells(cells))
            except (ValueError, IndexError):
                skipped += 1
                continue
        self.last_skipped = skipped
        return opportunities

    # -- helpers ------------------------------------------------------------
    def _resolve_sportsbook_value(self, soup: BeautifulSoup) -> str:
        """Turn the human name 'DraftKings' into its dropdown value (e.g. '2').

        Reading it from the live page means we don't break if CNO renumbers books.
        """
        sel = soup.find("select", attrs={"name": re.compile(F_SPORTSBOOK)})
        if sel is None:
            raise FetchError("sportsbook dropdown not found on page")
        wanted = self.cfg.sportsbook.strip().lower()
        available = []
        for opt in sel.find_all("option"):
            label = opt.get_text(strip=True)
            available.append(label)
            if label.lower() == wanted:
                return opt.get("value", "")
        raise FetchError(
            f"sportsbook {self.cfg.sportsbook!r} not found. Available: {', '.join(available)}"
        )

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

    def _set(self, form: dict, fragment: str, value: str) -> None:
        key = self._find_key(form, fragment)
        if key is not None:
            form[key] = value

    def _find_button(self, form: dict, soup: BeautifulSoup, suffix: str) -> Optional[str]:
        for k in form:
            if k.endswith(suffix):
                return k
        el = soup.find("input", attrs={"name": re.compile(re.escape(suffix) + "$")})
        return el.get("name") if el else None
