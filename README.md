# CNO Notifier

A small local Python tool that watches a [Crazy Ninja Odds](https://crazyninjaodds.com)
tool for **one sportsbook at a time** and pings your phone (via Telegram) the
moment a qualifying opportunity appears. It polls gently, filters for what you
care about, tags every alert by tool and book, and messages you before you'd ever
spot it by refreshing the page.

It can watch any one of these CNO tools — you pick which with `ACTIVE_TOOL`:

| Tool | What it flags | Alert tag |
|---|---|---|
| **Low Hold** | Low-hold two-way holds (Value% / ROI%) | `[Low Hold \| FanDuel]` |
| **Free Bet Converter** | Free-bet promo value (Conversion% / EV%) | `[Free Bet \| FanDuel]` |
| **Odds Boost** | Profit-boost value (HV% / EV%) | `[Odds Boost \| FanDuel]` |
| **Risk-Free Bet** | Risk-free promo value (Conversion% / EV%) | `[Risk-Free \| FanDuel]` |

You watch **one tool and one book at a time**:
- `ACTIVE_TOOL` in `.env` picks the tool (default **Low Hold**). Switch tools by
  changing that one line.
- `SPORTSBOOK` picks the book — any book CNO lists (default **FanDuel**).

(Advanced: leave `ACTIVE_TOOL` blank to poll several tools at once in a gentle
round-robin, controlled by the `*_ENABLED` flags.)

---

## How it works (in three sentences)

1. Every cycle it submits your exact filters (odds range, liquidity, mainlines,
   boost %, etc.) to your active tool, for your one book.
2. It keeps only the rows that clear a floor you choose (Low Hold: Value% **or**
   ROI% ≥ floor; the promo tools: Conversion% ≥ floor — HV% for Odds Boost).
3. When a new qualifying opportunity appears it sends a readable Telegram alert
   tagged by tool and book — and it won't spam you about the same one every cycle.

Each tool is an old **ASP.NET WebForms** page with no JSON API: the tool GETs the
page (to grab fresh hidden tokens), fills your filters, "presses" the Update
button, POSTs it back, and parses the results table with BeautifulSoup. Two
requests per poll.

---

## Setup

You need **Python 3.9+**. From a terminal:

```bash
cd cno-lowhold-notifier
python -m venv .venv
.venv\Scripts\Activate.ps1        # Windows PowerShell
# source .venv/bin/activate         # macOS/Linux/Git Bash
pip install -r requirements.txt
copy .env.example .env             # Windows  (cp on macOS/Linux)
```

Then open `.env`, set your `SPORTSBOOK`, and fill in your Telegram token + chat id
(see below). Run `python main.py --list-books` to see the exact book names.

### Getting your Telegram bot token + chat id

1. Message **@BotFather**, send `/newbot`, follow the prompts → it gives you a
   **token** like `123456789:AAExample`. Put it in `TELEGRAM_BOT_TOKEN`.
2. Send any message to your new bot so it can message you back.
3. Open `https://api.telegram.org/bot<YOUR_TOKEN>/getUpdates` in a browser and find
   `"chat":{"id":123456789,...}` — that number is your `TELEGRAM_CHAT_ID`.

---

## Running it

```bash
python main.py                    # run forever, send real Telegram alerts
python main.py --dry-run          # run forever, print alerts to console (no send)
python main.py --once             # one pass over all enabled tools, print, exit
python main.py --once --show-all  # one pass, print EVERY fetched row (eyeball vs CNO)
python main.py --tool "Free Bet"  # limit to one tool (matches its name/tag)
python main.py --interval 60      # override seconds between full cycles
python main.py --list-books       # print the sportsbook names CNO offers, then exit
python main.py --test-notify      # send ONE fake alert to verify Telegram, then exit
```

A good first run: `python main.py --once --show-all --tool "Free Bet"` to see a
tool's whole board, then `python main.py --dry-run` to watch everything without
touching Telegram. **Stop it** with `Ctrl+C`.

---

## Configuration (all in `.env`, never in code)

`.env.example` documents every key. The important ones:

**Shared (apply to all tools)**

| Key | What it does | Default |
|---|---|---|
| `ACTIVE_TOOL` | The one tool to watch (`Low Hold`/`Free Bet`/`Odds Boost`/`Risk-Free`). Blank = poll several via `*_ENABLED` | `Low Hold` |
| `SPORTSBOOK` | The one book to watch, by its exact CNO name | `FanDuel` |
| `HEDGE_BOOK_WHITELIST` | Only alert when the hedge book is one you can bet (blank = allow all) | `DraftKings,FanDuel,BetMGM,Caesars,Fanatics` |
| `POLL_INTERVAL` | Seconds to sleep between full cycles | `120` |
| `STAGGER_SECONDS` | Gap between tools within a cycle | `3` |
| `IMPROVE_DELTA` | Re-alert a seen opp only if its metric climbs by ≥ this | `0.5` |
| `NOTIFIER` | `telegram` or `console` | `telegram` |

**Per tool** — each has an `*_ENABLED` flag and its own filters. Turn any tool off
with e.g. `BOOST_ENABLED=false`. Two fields are **required** for their tool to
return anything:

- `BOOST_PCT` — the size of *your* profit-boost promo (e.g. `50` for +50%). Odds
  Boost returns nothing without it.
- `RISKFREE_REWARD` — must carry a `%` or `$` (e.g. `100%`). Risk-Free returns
  nothing otherwise.

Alert floors (set negative on quiet days to catch the least-bad rows):
`MIN_VALUE_PCT` / `MIN_ROI_PCT` (Low Hold), and `FREEBET_MIN_CONVERSION_PCT` /
`BOOST_MIN_HV_PCT` / `RISKFREE_MIN_CONVERSION_PCT` (promo tools — the primary
Conversion%/HV% column, which is what you care about, not EV%).

### Any sportsbook, one at a time

`SPORTSBOOK` accepts **any** book CNO lists — FanDuel is only the default. Run
`python main.py --list-books` for exact names. Matching is forgiving about
case/spacing and accepts an unambiguous partial (e.g. `circa`), so you rarely need
the exact spelling; ambiguous names (e.g. `hard rock`) are refused with the list.

### The Massachusetts hedge whitelist

The primary bet is on your `SPORTSBOOK`; the **hedge** is on another book, often an
exchange (Novig, ProphetX, Kalshi) you may not be able to use. `HEDGE_BOOK_WHITELIST`
drops any alert whose hedge book isn't on your list, so you're never pinged for a
bet you can't place. Each cycle the log shows how many were dropped. Expect a big
drop — most hedges are on exchanges. Verify each book's MA legality yourself.

---

## Troubleshooting

- **No alerts.** Check there's anything to alert on: `python main.py --once --show-all
  --tool "Free Bet"`. If the whitelist is dropping everything, loosen
  `HEDGE_BOOK_WHITELIST` (or blank it). If floors are `0.0` and nothing is +EV,
  that's correct — lower a `*_MIN_CONVERSION_PCT` / `BOOST_MIN_HV_PCT` to confirm alerting works.
- **Odds Boost / Risk-Free never return rows.** Set `BOOST_PCT` and make
  `RISKFREE_REWARD` carry a `%` (see above) — the log warns at startup if these look wrong.
- **`sportsbook 'X' not found`.** Run `--list-books` and copy an exact name.
- **`results table (GridView1) not found`.** CNO changed a page. The parser in
  `fetcher.py` looks for a table whose id contains `GridView1`.
- **Rate-limited / errors.** The loop backs off automatically. Be a good citizen:
  raise `POLL_INTERVAL`. This is a free hobbyist site; don't hammer it.

Everything is also written to `LOG_FILE` (`cno_notifier.log`).

---

## Reality check (read this)

Positive-EV opportunities move **fast**. By the time an alert reaches your phone the
odds may have drifted and the edge shrunk or vanished. This tool shortens the gap
between "an edge appears" and "you know about it" — that's all. Always re-check the
live odds on both books before you bet, and treat every alert as "worth a look right
now," not "free money."

---

## Project layout

| File | Purpose |
|---|---|
| `models.py` | `Signal` record + HTML-cell parsing (shared by all tools) |
| `tools.py` | One `ToolSpec` per CNO tool: URL, fields, floors — the per-tool data |
| `fetcher.py` | Generic GET/POST/parse for any tool, driven by a `ToolSpec` |
| `evfilter.py` | Hedge whitelist + per-tool "qualifies" floor |
| `dedup.py` | `AlertTracker` — alert once, re-alert on improvement/return (one per tool) |
| `notifier.py` | Pluggable notifiers (Telegram + console), tool+book-tagged alerts |
| `config.py` | Loads all settings from `.env` (shared + per-tool) |
| `main.py` | CLI + round-robin polling loop over all enabled tools |

To add another CNO tool, add a `ToolSpec` builder in `tools.py` and register it —
no other file needs to change. To add a notification channel, add a `Notifier`
subclass in `notifier.py`.
