# CNO Low-Hold +EV Notifier

A small local Python tool that watches the [Crazy Ninja Odds "Low Hold"](https://crazyninjaodds.com/site/tools/low-hold.aspx)
tool and pings your phone (via Telegram) the moment a low-hold opportunity clears
a Value% / ROI% floor you set. These edges appear and vanish in seconds as live
odds move, so this is a **low-latency alerting** tool: it polls gently, filters for
what you care about, and messages you before you'd ever spot it by refreshing the page.

---

## What it does (in three sentences)

1. Every 45 seconds (configurable) it asks the CNO Low Hold page for your exact
   filter — DraftKings low-hold, odds −300 to +100, ≥ $1,000 liquidity, mainlines only.
2. It keeps only the rows whose **Value%** or **ROI%** clears a floor you choose
   (default `0` = genuinely positive EV; you can lower it on quiet days).
3. When a new qualifying opportunity appears, it sends you a readable Telegram
   alert — and it won't spam you about the same one every cycle.

---

## How the CNO endpoint was found (so you can re-grab it if it breaks)

The Low Hold page is an old **ASP.NET WebForms** page. It has **no clean JSON API**.
Instead, when you change a filter and the table updates, the page POSTs a big bundle
of hidden form state back **to itself** and gets an HTML page back with the results
table inside it.

If the tool ever breaks because CNO changed their page, here's how it was originally
reverse-engineered:

1. Open <https://crazyninjaodds.com/site/tools/low-hold.aspx> in Chrome/Edge.
2. Press **F12** → **Network** tab. Tick **Preserve log**, click the **Fetch/XHR** filter.
3. Set the filters on the page and let the table reload. Watch the Network list.
4. The request that carries the data is a **POST to `low-hold.aspx` itself**. Its
   **Response/Preview** starts with an ASP.NET partial-postback blob
   (`1|#||4|...|updatePanel|...`) and contains a `<table id="...GridView1">` with the rows.
5. The important form fields (discovered by reading the page's HTML) are:
   - `...DropDownListSportsbookSite_All` — the low-hold sportsbook (DraftKings = value `2`)
   - `...TextBoxMinimumOdds`, `...TextBoxMaximumOdds`, `...TextBoxMinimumLiquidity`
   - `...CheckBoxIsMain` (low-hold mainline) and `...CheckBoxHedgeBook_IsMain` (hedge mainline)
   - `...DropDownListSortBy` — Value% = `1`, ROI% = `2`
   - `...ButtonUpdate` — the button we "press" to submit
   - plus ASP.NET's hidden `__VIEWSTATE`, `__VIEWSTATEGENERATOR`, `__EVENTVALIDATION`

The tool never hardcodes fragile numbers like "DraftKings = 2": on every fetch it
reads the live dropdown and resolves your sportsbook **by name**, so it survives CNO
renumbering their books. It resolves the field names by fragment for the same reason.

> **How a fetch works in code** (`fetcher.py`): GET the page (grab fresh hidden
> tokens + session cookie) → fill in your filters → POST it back → parse the
> returned HTML table with BeautifulSoup. Two requests per poll.

---

## Setup

You need **Python 3.9+**. From a terminal:

```bash
cd cno-lowhold-notifier

# 1. create + activate a virtual environment
python -m venv .venv
# Windows PowerShell:
.venv\Scripts\Activate.ps1
# Windows Git Bash:      source .venv/Scripts/activate
# macOS/Linux:           source .venv/bin/activate

# 2. install dependencies
pip install -r requirements.txt

# 3. create your config from the template
copy .env.example .env        # Windows
# cp .env.example .env         # macOS/Linux/Git Bash
```

Then open `.env` and fill in your Telegram token + chat id (next section).

---

## Configuration

Every setting lives in `.env` (copy it from `.env.example`). **Never edit the code
to change behaviour, and never commit `.env`** — it holds your bot token. Here's
every value:

| Key | What it does | Default |
|---|---|---|
| `SPORTSBOOK` | Low-hold sportsbook, by its name as shown on CNO | `DraftKings` |
| `MIN_ODDS` | Minimum odds filter | `-300` |
| `MAX_ODDS` | Maximum odds filter | `100` |
| `MIN_LIQUIDITY` | Minimum liquidity filter | `1000` |
| `MAINLINES_ONLY` | Tick both the low-hold and hedge "main line" boxes | `true` |
| `SORT_BY` | `Value%` or `ROI%` (results come best-first) | `Value%` |
| `MAX_RESULTS` | Rows requested per poll (best-first, so top is what matters) | `100` |
| `MIN_VALUE_PCT` | Value% floor — a row alerts if its Value% is **≥** this | `0.0` |
| `MIN_ROI_PCT` | ROI% floor — a row alerts if its ROI% is **≥** this | `0.0` |
| `HEDGE_BOOK_WHITELIST` | Only alert when the **hedge** book is one of these (comma-separated, exact CNO names). Blank = allow all. | `DraftKings,FanDuel,BetMGM,Caesars,Fanatics` |
| `IMPROVE_DELTA` | Re-alert a known opp only if its Value% climbs by ≥ this many points | `0.5` |
| `POLL_INTERVAL` | Seconds between polls | `45` |
| `MAX_BACKOFF` | Cap (seconds) on the back-off after repeated failures | `600` |
| `REQUEST_TIMEOUT` | Per-request timeout (seconds) | `45` |
| `NOTIFIER` | `telegram` or `console` | `telegram` |
| `TELEGRAM_BOT_TOKEN` | Your bot token from @BotFather | *(empty)* |
| `TELEGRAM_CHAT_ID` | Your numeric chat id | *(empty)* |
| `LOG_FILE` | File to append logs to | `cno_notifier.log` |

### Getting your Telegram bot token + chat id

1. In Telegram, message **@BotFather**. Send `/newbot`, follow the prompts, and it
   gives you a **token** like `123456789:AAExampleTokenString`. Put that in
   `TELEGRAM_BOT_TOKEN`.
2. Send any message (e.g. "hi") to your new bot so it's allowed to message you back.
3. Get your **chat id**: in a browser, open
   `https://api.telegram.org/bot<YOUR_TOKEN>/getUpdates` (paste your token in place
   of `<YOUR_TOKEN>`). Look for `"chat":{"id":123456789,...}` — that number is your
   `TELEGRAM_CHAT_ID`.

---

## Running it

```bash
python main.py               # run forever, send real Telegram alerts
python main.py --dry-run     # run forever, print alerts to the console (no sending)
python main.py --once        # one fetch+filter cycle, print qualifying rows, exit
python main.py --once --show-all   # one cycle, print EVERY fetched row (eyeball vs CNO site)
python main.py --interval 60 # override the poll interval for this run
python main.py --test-notify # send ONE fake alert via your notifier to verify it works, then exit
```

After filling in your Telegram token, run `python main.py --test-notify` — you should
get a test message on your phone within a second. If it doesn't arrive, the log tells
you why (bad token, wrong chat id, etc.) without waiting for a real +EV row.

**Stop it** with `Ctrl+C`.

A good first run is `python main.py --once --show-all` — it prints the whole board so
you can compare it against the CNO site and confirm the filter matches. Then
`python main.py --dry-run` to watch it work without touching Telegram.

---

## How to change your filters (no code)

Edit `.env` and restart. Common changes:

- **Different low-hold book:** `SPORTSBOOK=BetMGM` (any single book CNO supports —
  e.g. DraftKings, FanDuel, BetMGM, Caesars, Fanatics — using its exact CNO name).
- **Wider odds:** `MIN_ODDS=-400`, `MAX_ODDS=150`.
- **Less liquidity required:** `MIN_LIQUIDITY=500`.

### Only alert on hedges you can actually bet (Massachusetts whitelist)

The low-hold book is the side you'd bet on your configured `SPORTSBOOK`; the **hedge**
is on some *other* book, and CNO often hedges to exchanges (Novig, ProphetX, Kalshi)
you may not be able to use in your state. `HEDGE_BOOK_WHITELIST` drops any alert whose
hedge book isn't on your list, so you're never pinged for a bet you can't place:

```ini
HEDGE_BOOK_WHITELIST=DraftKings,FanDuel,BetMGM,Caesars,Fanatics
# HEDGE_BOOK_WHITELIST=            # blank = allow all hedge books (filter off)
```

Each cycle the log shows how many were dropped (e.g. `Whitelist: dropped 81 of 100`),
so you can tell if it's too strict. Expect a big drop — most hedges are on exchanges.
Verify each book's current MA legality yourself; this list changes over time.

### Quiet days — loosening the EV floor

Some days there are simply **no positive** low holds. That's expected. To still see
the least-bad ones, lower a floor to a negative number:

```ini
MIN_ROI_PCT=-0.5     # alert on anything with ROI% at or above -0.5%
# MIN_ROI_PCT=-0.2   # stricter: only within 0.2% of break-even
```

A row alerts if it clears **either** floor (`Value% ≥ MIN_VALUE_PCT` **or**
`ROI% ≥ MIN_ROI_PCT`), so you can tune them independently. Set both back to `0.0`
to go back to "only genuinely +EV."

---

## Troubleshooting

- **No alerts ever come.** First check there's anything to alert on:
  `python main.py --once --show-all`. If the top rows are all negative and your
  floors are `0.0`, that's correct — there's nothing +EV right now. Loosen
  `MIN_ROI_PCT` (see above) to confirm alerting works.
- **Telegram alerts don't arrive** but the console log says "sent". Make sure you
  messaged your bot at least once, and that `TELEGRAM_CHAT_ID` is the numeric id from
  `getUpdates`. Run `--dry-run` to confirm the tool itself is finding rows.
- **`sportsbook 'X' not found`** in the log. CNO renamed a book. Run
  `--once --show-all` won't help here; instead open the site and copy the book's
  exact display name into `SPORTSBOOK`.
- **`results table (GridView1) not found`.** CNO changed their page structure. Re-run
  the Network-tab steps above; the parser in `fetcher.py` looks for a table whose id
  contains `GridView1`.
- **Errors / timeouts in the log.** The loop already handles these: it logs the error
  and backs off (doubling the wait up to `MAX_BACKOFF`) instead of crashing. If it's
  constant, you may be rate-limited — raise `POLL_INTERVAL`.
- **Getting rate-limited.** Be a good citizen: increase `POLL_INTERVAL` (e.g. `90`).
  This is a free hobbyist site; don't hammer it.

Everything the tool does is also written to `LOG_FILE` (`cno_notifier.log`) so you can
review what fired overnight.

---

## Reality check (read this)

Positive-EV low holds move **fast**. By the time an alert reaches your phone, the odds
may already have drifted and the edge may be gone or smaller. This tool shortens the
gap between "an edge appears" and "you know about it" — that's all. It is a **latency
tool, not a guarantee**. Always re-check the live odds on both books before you bet,
and treat every alert as "worth a look right now," not "free money."

---

## Project layout

| File | Milestone | Purpose |
|---|---|---|
| `models.py` | 1 | `Opportunity` record + HTML-cell parsing |
| `fetcher.py` | 1 | GET/POST the CNO page, parse the results table |
| `evfilter.py` | 2 | `find_positive_ev()` — the Value%/ROI% floors |
| `dedup.py` | 3 | `AlertTracker` — alert once, re-alert on improvement/return |
| `notifier.py` | 4 | Pluggable notifiers (Telegram + console) |
| `main.py` | 3-5 | CLI, polling loop, logging, back-off |
| `config.py` | 5 | Loads all settings from `.env` |

To add a new notification channel (Discord, desktop, SMS), add a `Notifier` subclass
in `notifier.py` and one line in `build_notifier()`. Nothing else changes.
