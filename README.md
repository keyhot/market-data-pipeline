# Bitcoin Room

[![CI](https://github.com/keyhot/market-data-pipeline/actions/workflows/ci.yml/badge.svg)](https://github.com/keyhot/market-data-pipeline/actions/workflows/ci.yml)

A 24/7 livestream where live Bitcoin and Ethereum prices drive a small pixel-art room, and a
prediction model has to show its win/loss record in public.

![A dark pixel-art control room at dusk. A worn robot with a monitor for a head points at a
Bitcoin chart that says "Robot's guess: up, 15 min left". A man in a desk chair says "Ethereum
has gone up 9 times in a row!" Small screens show the robot's record, the last 24 hours and
the trader's practice trades. A city stands in the window](docs/images/room-3d.webp)

*Example data. The 3D room on made-up prices and events. The art and the code are the real
thing. Made offline with [`tools/readme_shots.py`](tools/readme_shots.py).*

The robot is the model: it guesses, and its face shows how that went. The person is the
trader, a separate program that trades with practice money. This 3D room is what the page
shows by default. It is new and has not been on the live stream yet. An older
[painted room](#the-two-rooms) takes over by itself if the 3D one cannot run.

> **Honest status.** The model loses money. Its walk-forward backtest returned **-63.3%**
> while simply holding Bitcoin returned **+18.4%**. That number is published on purpose and
> was never quietly retuned. The goal is a model that wins. This is version zero, and its
> record stays in the log either way. See [the numbers explained](docs/README-details.md#reading-the-numbers).

## How it works in 5 steps

1. **Collect prices.** The app saves one-minute Bitcoin and Ethereum prices from Binance and
   daily stock prices from Yahoo Finance in a Postgres database.
2. **Spot unusual moves.** Fixed rules flag big moves, volatility spikes, gaps, streaks and
   odd trading volume. Each flag becomes a *world event*.
3. **Remember everything.** Events go into a log that is only ever added to, never edited. Wins,
   losses and outages stay forever.
4. **Predict, then check.** A machine-learning model (LightGBM) guesses whether the price will
   be higher in 15 minutes and saves the guess first. Fifteen minutes later the guess is
   scored as a win or a loss in the log.
5. **Show it.** The room page draws the current state from the log. A "director" picks scenes
   and says short lines in plain words from fixed phrase banks (no LLM, no API cost).
   Streaming software (OBS) broadcasts the page.

```mermaid
flowchart LR
    A["Binance and Yahoo Finance<br/>price candles"] --> B[("Postgres<br/>price bars")]
    B --> C["Salience rules<br/>flag unusual moves"]
    C --> D[("world_events<br/>append-only log")]
    B --> E["LightGBM model<br/>guesses 15 min ahead"]
    E --> F["Signals<br/>saved before the outcome"]
    F --> G["Resolver<br/>marks win or loss"]
    G --> D
    W["Watchdog<br/>records outages"] --> D
    D --> H["project_state<br/>log folded into current state"]
    H --> I["Room page /world<br/>3D (default) or painted"]
    B --> I
    H --> J["Director<br/>scene and phrase"]
    I --> K["OBS"]
    J --> K
    K --> L["Livestream"]
```

Because the state of the room is computed from the log, refreshing the page restores the same
world, not a similar one. The fold function, `project_state()`, is property-tested for that.

## The two rooms

The same facts can be drawn in two ways. Python decides what happened, how big it was and what
is said about it. The page only draws.

**The 3D room** is the default. It is real 3D geometry (three.js) drawn as pixel art. Nine screens carry live
numbers. The city outside follows the hour and has its own weather, which turns to storm when
the market does. When a guess is judged or something big happens, the picture can cut to a
close-up for a few seconds.

![Four moments of the 3D room. Top left: a clear day. Top right: a rainy night. Bottom left:
red light after Bitcoin dropped 5 percent, the robot points at the fall and the trader leans
forward, worried. Bottom right: a close-up of the smiling robot beside a chart stamped
"RIGHT"](docs/images/room-3d-day.webp)

*Example data. Day, rain at night, a top alert, and a close-up of a guess that was right.*

**The painted room** (PixiJS, over one painted picture) is the older one and the safety net:
if the 3D room cannot start, is too slow or breaks, the page goes to the painted room by
itself.

![The painted room: two candlestick screens, a small green robot saying "Ethereum has gone up
9 times in a row!", four glass tubes, a person at the desk, and a status bar along the
bottom](docs/images/room-painted.webp)

*Example data. The painted room on the same made-up facts as the first picture.*

![Nine close-ups of the 3D robot's head, three by three, each with its face on the screen and its name underneath: content, happy, focused, thinking, surprised, worried, alarmed, sad and asleep](docs/images/robot-faces.webp)

*Example data. The robot's nine faces, one per tile. The mood comes from recent events in the
log: happy after a win, worried or alarmed when the market moves hard, sad after a loss,
asleep when nothing is happening.*

To see the painted room, open `/world?renderer=pixi`. To go back to it for good, set
`WORLD_RENDERER=pixi` in `.env` and run `docker compose up -d api`. `WORLD_CLOSEUPS=off` keeps
the 3D room and stops its close-ups.

## More pages

![Two candlestick charts, BTCUSDT and ETHUSDT, with arrows showing the model's calls. Green
arrows are wins, red are losses, grey are not resolved yet](docs/images/charts.webp)

*Example data. The `/charts` page. Each arrow is one model call at the minute it was made.
Green is a win, red is a loss, grey is still waiting for its 15 minutes to pass.*

## What's inside

| Folder | What it holds |
|---|---|
| `api/` | The FastAPI app, its routes, and the HTML pages (both rooms, charts, overlays) with their JavaScript. The painted room is in `static/world/`, the 3D room in `static/world3d/`. |
| `core/` | What everything else shares: database connections and the migration ledger, the read and write functions the other folders call, logging, error types and the watchlist loader. |
| `ingestion/` | Price, news and event providers (Binance REST and websocket, Yahoo Finance), the fetchers that use them, optional CSV snapshots, the fear and greed index, and an opt-in recorder of forced liquidations. |
| `storage/` | The Postgres writers. Every write is an idempotent upsert, except the event log, which only grows. |
| `scheduler/` | Timed background jobs that ingest the watchlist, plus market-hours rules. |
| `world/` | The core idea: salience rules, event types, the resolver, `project_state()`, and what both rooms show: moods, wording, weather and time of day. |
| `model/` | LightGBM features, training, backtest and prediction, plus the research experiments. |
| `stream/` | The live stream: `director/` (scene switching and commentary, optional text-to-speech), `broadcast/` (the YouTube Live lifecycle), `music/` (the music bed's credits manifest and player), `obs/` (OBS control, the scene spec and the stream-event writer), the watchdog and the uptime (soak) report. |
| `ops/` | Alerting (rules, mailer, the timer runner), the nightly Postgres backup, the smoke test and the parity check. |
| `config/` | Data files only: the watchlist, the freqtrade dry-run config and music credits. |
| `db/` | `init.sql`, the database schema, and `migrations/` (the `migrate_NNN.sql` files). |
| `scripts/` | Research scripts and reports, the backfills, and one-file shims at the old paths the host timer and cron still run. |
| `director/`, `broadcast/` | One-file shims at old paths. The code is in `stream/`. |
| `tools/` | Art and QA tools (the room lab for both rooms, scene capture, screenshot gates, the character sheet, the boot check), and the script that makes this README's screenshots. |
| `tests/` | The offline test suite and the opt-in integration tests. |
| `docs/` | Design docs that must stay next to the code, and the README images. |

## Run it locally

You need Docker with Compose. For development you also need Python 3.11 or newer and
[Poetry](https://python-poetry.org/) 2.

```bash
cp .env.example .env                # local-development defaults
docker compose up -d --build        # starts Postgres, the API and the scheduler
./ops/smoke_test.sh                 # optional: waits for a stored bar and checks the API
```

Then open:

- <http://localhost:8000/world> for the 3D room (it needs a browser with a working graphics
  card; without one the page shows the painted room)
- <http://localhost:8000/world?renderer=pixi> for the painted room
- <http://localhost:8000/charts?interval=1m> for the candlestick charts
- <http://localhost:8000/dashboard> for the watchlist

The scheduler container pulls public Binance and Yahoo Finance data. No API key is needed.
The 3D room also shows the Crypto Fear & Greed Index from
[alternative.me](https://alternative.me/crypto/fear-and-greed-index/), fetched at most every
30 minutes and only while that room is open. `FEAR_GREED_ENABLED=0` turns it off.
Two of its screens need optional services: the trader's trades and the lost bets.
A new database has no memory yet, so the room fills in as events arrive. To give it a past,
replay the same rules over 60 days of history:

```bash
poetry install
poetry run python scripts/backfill_world_events.py --days 60 --dry-run   # drop --dry-run to write
```

To run the API outside Docker, keep Postgres from Compose running and start the server:

```bash
docker compose up -d postgres
poetry run uvicorn api.main:app --reload
```

The model, the stream and the optional services (director, broadcast, trader) are covered in
[docs/README-details.md](docs/README-details.md).

## Tests

```bash
poetry run pytest
```

Use `poetry run pytest`, not bare `pytest`. The default run is offline. It needs no network
and no database: providers, the OBS client and the store are injected fakes, and the suite
refuses any database connection ([`tests/db_guard.py`](tests/db_guard.py)).

The tests in `tests/integration/` are opt-in. They are skipped unless you set
`MDP_TEST_DATABASE_URL` to a throwaway Postgres whose database is named `mdp_test_*` and whose
port is not 5432. `DATABASE_URL` and the `localhost:5432` default are never used. Some of them
also need `POSTGRES_DISPOSABLE=1`. CI does this against a fresh `postgres:16` service and
also runs `ruff check .` ([`ci.yml`](.github/workflows/ci.yml)).

## Learn more

- [docs/README-details.md](docs/README-details.md): the full technical write-up that used to
  be this page. It has the model, the numbers glossary, the stream, every endpoint, the
  settings, and what is not done yet.
- [docs/world-memory.md](docs/world-memory.md): the append-only contract for `world_events`.
- [docs/postgres-schema-spike.md](docs/postgres-schema-spike.md): the design for the Postgres
  storage layer, where every write is an idempotent upsert.
- [docs/freqai-takeaways.md](docs/freqai-takeaways.md): design rules taken from freqtrade's
  FreqAI docs. Ideas only, no code copied.
- [`.env.example`](.env.example): the settings, with comments.

Planning notes and experiment write-ups live in an Obsidian vault outside this repo.
