# README details

This page holds the technical detail that used to sit in the top-level
[README](../README.md). It is kept in step with the code; the measured numbers carry the
date they were measured. Start with the README if you are new here.

Contents: [what you're looking at](#what-youre-looking-at) |
[why the record is public](#why-the-track-record-is-public) |
[the two rooms](#the-two-rooms) | [architecture](#architecture) | [running it](#running-it) | [the model](#the-model) |
[reading the numbers](#reading-the-numbers) | [the stream](#the-stream) |
[endpoints](#endpoints) | [configuration](#configuration) | [testing](#testing) |
[what's not done yet](#whats-not-done-yet)

---

A 24/7 livestream where real Bitcoin and Ethereum market data drives a small, persistent
world. Two inhabitants share a room and watch the candles. When the market moves, the room
notices. When it doesn't, the room doesn't either — you can leave it on the way you'd leave
a fireplace on.

The inhabitant whose job is to predict the market is, right now, losing. Its walk-forward
backtest returned **−63.3%** against **+18.4%** buy-and-hold, and after costs it loses money.
That number is published deliberately and is not quietly retuned — it got *worse* when the
harness's own trade accounting was fixed (KI-001/KI-040, 2026-08-23), and the worse number
replaced the flattering one. The goal is a model that
wins; this is version zero, and version zero's record stays in the log forever either way.

## What you're looking at

A persistent room with two inhabitants:

- **MODEL** — a LightGBM classifier that issues directional calls. Every prediction is
  written down *before* the outcome is known and resolved afterwards.
- **TRADER** — an independent freqtrade dry-run sidecar that takes its own positions. It is
  not an executor of MODEL's calls, so when the two disagree the disagreement is real. It's
  an opt-in service; when it isn't running, TRADER renders as dormant and the room is still
  complete.

Around them: candlestick charts, the model's record, and the latest world events.

The register is a calm baseline that swells when the market does, then decays back. A
director picks scenes and writes commentary from deterministic phrase banks keyed to event
severity — **no LLM, no API cost**. The lines are in plain words ("Bitcoin", not
"BTCUSDT"; "right" and "wrong"). The phrases match the events, the events come from the
data, and the data is real.

## The two rooms

`/world` has two renderers. Both draw the same Python state: mood, size of an event, wording,
weather and time of day are decided in `world/`, and the pages decide none of it.

| | 3D room | Painted room |
|---|---|---|
| Role | the default | the fallback and the way back |
| Setting | nothing, or `WORLD_RENDERER=three` | `WORLD_RENDERER=pixi`, or `?renderer=pixi` on the URL |
| Drawn with | three.js 0.188.0, real geometry drawn as pixel art | PixiJS 8.19.0 over one painted picture |
| Code | `api/static/world3d/` | `api/static/world/` |
| Shown on the live stream | not yet | yes |

Both libraries are served from this repo, never from a CDN.

What the 3D room adds:

- **Nine screens with live numbers.** Bitcoin and Ethereum candles with the model's open
  guess drawn ahead of the last one; fear and greed; latest events; the model's last 100
  guesses; the last 24 hours; today's swings against a usual day; bets lost in the last hour
  (forced liquidations); the trader's practice trades. A screen with nothing to say says so.
- **A robot and a trader who act.** The robot walks to a chart, points, and shows how a guess
  went. The trader sits, watches, works, rests and tenses up. Lines appear in speech bubbles.
- **A city in the window** with day, dusk, night and dawn, and weather. The hours are fixed
  and run in `WORLD_TIMEZONE`.
- **Close-ups**, 5 to 9 seconds long and at most 14% of any hour. `WORLD_CLOSEUPS=off` stops
  them.

If the 3D room fails to load, breaks, runs too slowly or finds no graphics card, the page
goes to the painted room by itself and the reason is logged. If the API stops answering, the
screens drop their old numbers after 150 seconds and fill again when it is back.

The 3D room was run for two hours inside OBS on the project's own machine and settings. It
held 30 frames a second and used 0.75 CPU cores, against 1.07 for the painted room. It has
not been run for longer than three hours, together with the video encoder, or in front of a
real newcomer.

## Why the track record is public

Most "AI trading" content is survivorship: the profitable runs get shown and the losing ones
get quietly retrained into something else. You never see the version that lost, so you can't
tell whether anything was actually learned.

Here the opposite is enforced structurally. Predictions are recorded before their outcome and
resolved against realized bars afterwards. Wins and losses both land permanently in
`world_events`, which is **append-only** — application code never updates or deletes a row
([`docs/world-memory.md`](world-memory.md)). Nothing resets between streams.

**The goal is a model that makes money.** The append-only log isn't a commitment to keep
losing — it's what makes getting better mean something. Every version is measured against a
record that can't be quietly edited afterwards, so when a later model does beat costs, the
improvement is a verifiable step from a published starting point rather than a claim. And if
a change makes things worse, that's in the log too.

The room reacts to whatever the record currently says. Right now that means a model in a
losing stretch, and the world is honest about it.

Downtime is treated the same way. When the stream drops, the watchdog writes the outage
into the log rather than erasing it — and it distinguishes *degraded* from *down*, so the
uptime report can't overstate itself.

The first unattended 24-hour soak (2026-08-21 → 08-22) measured **99.96% uptime** — 38
seconds down — with the public broadcast live for all 86,400 seconds. The report counts
**6 outages, of which 5 were zero-duration notices**, and **4 ingest reconnects, of which
1 was the watchdog's own relaunch**. Those two artifacts are named in the report (KI-036,
KI-035) rather than rounded into a nicer number.

## Architecture

```
  Binance websocket (1m klines)  +  Yahoo Finance (equities)
                    │
                    ▼
            Postgres  ──►  price_bars, signals, news, corporate events
                    │
                    ▼
            Salience engine        deterministic rules: volatility spikes,
                    │              gaps, streaks, volume anomalies
                    ▼
         world_events (append-only)  ◄── the world's memory
                    │
      ┌─────────────┼──────────────────────┬─────────────────────┐
      ▼             ▼                      ▼                     ▼
  LightGBM     project_state()         Director            Watchdog
  prediction   (pure fold)          scene + phrase       outages → events
      │             │                      │                     │
      └─► resolver ─┘                      ▼                     │
          win/loss                  room  /world                 │
                                    (PixiJS or three.js),        │
                                    overlays, charts             │
                                           │                     │
                                           ▼                     │
                                  OBS (driven over websocket) ◄──┘
                                           │
                                           ▼
                                        stream
```

`world_events` is the single source of truth. Everything the viewer sees is a projection
over it — `project_state()` is a pure fold whose determinism and chunk-invariance are
property-tested, so refreshing the page restores the same world rather than a similar one.

**Adding a data provider** means implementing `MarketDataProvider` from
`ingestion/providers.py` and injecting it into the fetchers. Binance slotted in beside
Yahoo Finance without touching the API or storage layers.

## Running it

Copy `.env.example` to `.env` first, then:

```bash
docker compose up -d --build        # Postgres + API + scheduler/ingester
./ops/smoke_test.sh                 # boots the stack and verifies it end to end
```

The API lands on `http://localhost:8000`. Open `/world` for the 3D room,
`/world?renderer=pixi` for the painted room, `/charts` for the candlestick grid, `/dashboard` for
the watchlist.

Three parts are opt-in Compose profiles: `--profile director` (scene switching and lines,
needs OBS), `--profile trader` (the freqtrade dry-run sidecar, needs its own secrets in
`.env`) and `--profile recorder` (records forced liquidations, which feed the "bets lost"
screen). Without them the room still works; the screens they feed say that nothing is known.

For development outside Docker:

```bash
poetry install
poetry run uvicorn api.main:app --reload
```

Give the room a past — replays the same salience rules over historical klines, flagging
each event `backfilled: true` so learned history stays distinct from witnessed history:

```bash
poetry run python scripts/backfill_world_events.py --days 60
```

### The model

```bash
python -m model.train    --symbol BTCUSDT --interval 1m   # LightGBM baseline
python -m model.backtest --symbol BTCUSDT --interval 1m   # walk-forward, fees + slippage
python -m model.predict  --symbol BTCUSDT --interval 1m   # one-shot signal write

# is the probability worth gating on? (walk-forward OOS, cached per artifact)
poetry run python scripts/confidence_report.py --symbol BTCUSDT [--refresh]
```

The feature pipeline is shared between training and inference and is property-tested for
no-lookahead. The backtest applies a purge gap and real costs, and the test suite includes
an oracle leak detector.

#### Reading the numbers

Every figure in this README is one of these. They're defined here so the honest ones stay
legible rather than impressive.

| Term | What it means here |
|---|---|
| **bps** | Basis point — one hundredth of a percent. 22 bps = 0.22%. Small moves are easier to compare in bps than in decimals. |
| **round trip** | The total cost of opening *and* closing one position: 0.1% Binance taker fee + 1 bp slippage, both sides = **22 bps**. Paid whether the call was right or wrong. |
| **position** | One entry and one exit. *Not* one bar: a signal that stays on for 20 consecutive minutes is one position, not twenty. Charging the round trip per bar instead was a real bug here (KI-040), and merging holds that overlap into the single position one unit of capital actually held was its sibling (KI-001). |
| **horizon** | How far ahead the model is asked to predict — currently 15 bars, i.e. 15 minutes. The label is "is the close 15 bars from now higher than the close now?" |
| **hit rate** | Share of positions where price rose over the hold the position actually had, before costs. **56.5%** here — and it still lost 63%, so on its own it says almost nothing (see the next row). It is also flattered by the market: an 82%-exposed long in a rising month is on the right side of most holds without any skill. The skill number is **signal precision**, the share of in-market bars whose 15-bar label was up: **49.3%**, a coin flip. (The 49.9% this row used to quote graded every position on the 15 bars after its *entry*, while it exits 15 bars after its *last* bar — KI-042.) |
| **edge** | Average profit per position *after* costs: **−19.2 bps**. This is the number that matters. A hit rate can sit at 50% while the edge is deeply negative, because being right by 6 bps and wrong by 6 bps both pay the same 22 bps toll. |
| **walk-forward / fold** | Train on a window, predict the window immediately after it, slide forward, repeat — 253 times here. It's the honest alternative to training and testing on the same period, because the model only ever sees the past. |
| **purge gap** | Rows skipped between a train window and its test window. Without it the last training labels — which look 15 bars ahead — would peek into the test set. |
| **buy-and-hold** | The do-nothing benchmark: buy at the start, sell at the end, pay the toll once. **+18.4%**. Any strategy has to beat this, not merely make money. |
| **exposure** (time in market) | Fraction of the bars over which capital was actually committed — a position is held from entry until `horizon` bars after its signal drops. The published BTC run is **82.0%** in the market. That reframes it: this is not a selective strategy, it's a near-permanent long that keeps paying to re-enter a position it barely leaves. |
| **exposure-matched null** | What a strategy with **no forecasting skill at all** would have returned at the same exposure and the same turnover: each fold's benchmark return scaled by that fold's time in market, charged one round trip per position, compounded across folds. This is what `run_backtest` reports as `null_total_return`. Beating buy-and-hold is not the bar; beating this is. An earlier *linear* form — total benchmark return scaled by overall exposure — reproduced the −63.3% headline to 0.0 points on the 36-day window it was written for, but overstates an 87%-exposed path by ~3.5x once the benchmark compounds 10x; it is superseded, and the correction is in the vault plan. |
| **calibration** | Whether a stated probability matches reality — of all the bars where the model says 0.9, do ~90% go up? Here they don't; realized frequency is flat near 0.50 at every stated probability, so `p` is a score, not a probability. |
| **Brier skill score** | Calibration in one number, against the baseline of always predicting the base rate. Positive = better than that baseline. **−0.35** = worse. |
| **ROC AUC** | Ranking quality, ignoring calibration: the chance a randomly chosen up-bar is scored above a randomly chosen down-bar. 0.5 is a coin flip. Pooled: **0.4965**. |
| **drawdown** | Worst peak-to-trough fall of the equity curve — how bad it got on the way, not just where it ended. |

### The stream

```bash
poetry run python -m stream.obs.control build              # scene from SCENE_SPEC, idempotent
poetry run python -m stream.obs.control configure-output   # RTMP from OBS_STREAM_KEY
poetry run python -m stream.obs.control start              # records a stream_started event
poetry run python -m stream.watchdog                       # or the systemd unit
```

Layout constants live in `stream/obs/scene.py`; every source is a browser source, so
**the pages are the scene**. `stream/soak_report.py` computes uptime from the recorded
events. The watchdog, scene spec and soak report are importable modules in `stream/`
(art tools in `tools/`). Run the soak report as `poetry run python -m stream.soak_report
--hours 24`, and the art tools as `poetry run python -m tools.measure_chair` and
`poetry run python -m tools.prepare_plate` (restructure P10 retired the old
`scripts/soak_report.py`, `scripts/measure_chair.py` and `scripts/prepare_plate.py`
wrappers). The old `scripts/stream_ctl.py`, `scripts/stream_watchdog.py`, `scripts/music_bed.py`,
`director/service.py` and `broadcast/service.py` paths are shims that run the same code
until the systemd units are edited (restructure P3); the commands above are the new forms.

## Endpoints

| Endpoint | Description |
|---|---|
| `GET /health` | Liveness, including Postgres connectivity |
| `GET /metrics` | Per-route request counts, latency, status codes, write counters |
| `GET /ticker/{symbol}/{range}` | OHLCV history for one symbol |
| `GET /tickers/{range}?symbols=A,B,C` | Concurrent batch fetch, up to 10 symbols |
| `GET /events/{symbol}/{type}` | Dividends, splits, actions |
| `GET /news/{symbol}` | Latest news |
| `GET /bars/{symbol}` | Stored price bars from Postgres |
| `GET /stream/bars/{symbol}` | SSE: bars stored after connect |
| `GET /stored/events/{symbol}/{type}`, `GET /stored/news/{symbol}` | Stored events and news |
| `GET /world/events` | Stored world events (`limit`, `event_type`, `symbol`, `since`) |
| `GET /world/state` | The log folded into current state — moods, tiers, reactions. `?room=1` adds what only the 3D room shows |
| `GET /stream/world/events` | SSE: world events stored after connect |
| `GET /signals/{symbol}` | Model signals with outcomes and rolling accuracy |
| `GET /world` | The room, SSE-updated. `?renderer=pixi` or `three` picks which one (3D when nothing is said), `?closeups=on` or `off` the 3D room's close-ups |
| `POST /world/heartbeat` | Each room page reports that it is still drawing; `/health` shows the result |
| `GET /music/now-playing` | The track the music bed is playing, with its credit |
| `GET /chart/{symbol}`, `GET /charts`, `GET /dashboard` | Candlestick pages and watchlist |
| `GET /overlay/signals`, `GET /overlay/events` | OBS browser sources |
| `GET /standby` | The procedural card the watchdog cuts to on a real drop — makes no network requests, by design and by test |

## Configuration

| Env var | Default | Meaning |
|---|---|---|
| `POSTGRES_WRITE_ENABLED` | on | Postgres is the source of truth; an uncached fetch fails with 503 if the write fails. Set `0` only for offline dev. |
| `CSV_WRITE_ENABLED` | on | Also snapshot fetches to `data/raw/*.csv`. |
| `SCHEDULER_ENABLED` | off | Background watchlist ingestion; skip-logic reads the `ingestion_runs` table. |
| `WS_INGEST_ENABLED` | off | Binance websocket 1m-kline ingester for crypto symbols. |
| `SALIENCE_ENABLED` | on | Turn the bar stream into world events. |
| `WORLD_RENDERER` | `three` | Which room `/world` serves: `three` (3D) or `pixi` (painted, the way back). `?renderer=` wins. An unknown name means `pixi`. |
| `PAGES_LOOK` | classic | How the stream's `/charts?interval=1m` and `/overlay/events` look: `classic`, or `pixel` like the 3D room. `?look=` wins. |
| `WORLD_CLOSEUPS` | on | 3D room only: short cuts to close-ups. `?closeups=` wins. |
| `WORLD_TIMEZONE` | `UTC` | 3D room only: the clock of the window, an IANA name such as `America/New_York`. Everyone who watches can see it. |
| `WORLD_TIME_OVERRIDE` | empty | 3D room only: pins the time of day for tests and screenshots. Leave it empty on air. |
| `FEAR_GREED_ENABLED` | on | The fear and greed screen of the 3D room. `0` means no request goes out and the screen says "no reading today". |
| `DIRECTOR_ENABLED` | on | Scene switching and commentary. The Compose service is opt-in (`--profile director`); `0` makes it exit at once. |
| `DIRECTOR_MUTED` | off | Global mute — suppressed lines are counted, never logged. |

An empty value for a room setting means the default. An unknown one is logged and means the
default too, except for `WORLD_RENDERER`: nobody has to type anything to get the 3D room, so a
mistyped name is taken as somebody reaching for the painted one. The rest of the settings (OBS,
YouTube, music, voices, the trader) are in [`.env.example`](../.env.example).

**Requests to other sites.** Prices come from Binance and Yahoo Finance. The 3D room shows the
Crypto Fear & Greed Index from
[alternative.me](https://alternative.me/crypto/fear-and-greed-index/), and names the source
next to the number, as its terms ask. A background thread fetches it at most every 30 minutes,
and only while a 3D room is asking for its facts. It sends no key and nothing about you beyond
what any web request carries. The painted room never triggers it.

Watchlist entries take an optional `market: crypto` (default `equity`). Equity jobs skip
outside Mon–Fri 9:30–16:00 ET; crypto jobs run 24/7. Crypto uses public Binance REST and
websocket endpoints — no API key. Every write is an idempotent upsert, and the ingester
REST-backfills the gap since the last stored bar on each reconnect, so restarts never lose
candles.

## Testing

```bash
poetry run pytest
```

About 4,300 tests (counted 2026-12-27), written test-first, including property-based tests on
the state projection and mutation checks on the watchdog backoff and the director's rate
limits. **No test touches the network** — providers, the OBS client, and the store are all injected seams. Integration
tests under `tests/integration/` are opt-in (KI-106). They run only when
`MDP_TEST_DATABASE_URL` names a throwaway Postgres (database `mdp_test_*`, port other than
5432) and are skipped otherwise. `DATABASE_URL` and the `localhost:5432` default are never
used. Some of them also need `POSTGRES_DISPOSABLE=1`. `poetry run pytest --collect-only -q`
gives the current number of tests.

> Use `poetry run pytest`, not bare `pytest` — the latter resolves to the Anaconda base
> environment and is missing dependencies.

## What's not done yet

Being candid:

- **The 3D room has not been on air.** It is in the code and tested, but it has not been
  shown on the live stream. The painted room has.
- **Sound needs files this repo does not hold.** The director can speak its lines with Piper
  (local text-to-speech), but the program and its voices are installed by hand; without them
  the lines are only shown. The music bed plays when `STREAM_AUDIO_DIR` points at the tracks
  listed in `config/music_tracks.json`.
- **There is no clip pipeline.** The world produces small moments worth cutting — a streak
  resolving, a volatility spike decaying — and nothing turns them into shorts.
- **The model doesn't win yet.** The walk-forward backtest (253 folds, 2026-07-18 →
  2026-08-22) took **519 positions**, **56.5%** of which saw price rise over their hold, and
  returned **−63.3%** against +18.4% buy-and-hold. ETHUSDT replicates: 57.5% over 485
  positions, −56.6% against +28.6%. At the bar level its entries are a coin flip (signal
  precision 49.3% / 51.0%). The average position earns **−19.2 bps** against a
  22 bps round trip.
  A separate, wider sweep — `scripts/confidence_report.py`, 251 folds and **50,200
  out-of-sample predictions per symbol** — says there is nothing to select from either:
  pooled ROC AUC **0.4965** (BTC) / 0.5123 (ETH), and gating on p > 0.8 buys +0.15 bps of
  selection value against that same 22 bps toll. The binding constraint is arithmetic, not
  tuning: the median 15-bar move is **6.5 bps** and the round trip costs 22.
  And on that window the loss is **turnover, not forecasting**: a null with no skill in it
  reproduces −63.3% to 0.0 points (ETH: 0.7), because 519 round trips at 22 bps compound to
  a −68.1% drag on a strategy that was long 82% of the time.
  `run_backtest` now reports `time_in_market`, a per-fold exposure-matched `null_return`,
  and `excess_vs_null`, so the strategy is scored against *its own* exposure and turnover
  instead of against a 100%-invested benchmark. Measured that way over 6.6 years of 15m
  bars (1,159 folds, three down years), the strategy still loses to buy-and-hold by two
  orders of magnitude at every exposure setting, and the share of folds beating their own
  null falls through chance — 613 → 571 → 548 of 1,159 — as capital is forced genuinely
  flat by a re-entry cooldown.
  With error bars, **no per-position edge is measurable in either direction**: −6.0 ± 7.1,
  +3.2 ± 9.4 and −7.4 ± 11.2 bps across the three exposure settings, all inside one
  standard error of zero. And scored against a *constant*-exposure null rather than one
  that inherits the model's own allocation, the full-exposure run finishes at **0.98× —
  below a path with no skill in it at all**. Full write-up in the vault plan.
  Earlier revisions of this README quoted 55.6% and −39.8%, from 3 folds and 264 trades on
  a harness that billed fees per in-market bar rather than per position; both figures are
  superseded, and the record of that is in the vault rather than deleted.

- **The model's stated confidence means nothing yet.** Across those 50,200 predictions,
  realized P(up) is flat at **0.47–0.50 in every predicted bucket** and the Brier skill score
  is **−0.35** — worse than predicting the base rate. The room used to react hardest to that
  number. It no longer does (KI-041, fixed): the size of a reaction to a judged guess now
  follows how far the price really moved.

## Where the design docs live

Planning, design records, and spikes live in an Obsidian vault outside this repo. Three
code-coupled docs stay here: [`docs/world-memory.md`](world-memory.md) (the append-only
contract), [`docs/postgres-schema-spike.md`](postgres-schema-spike.md), and
[`docs/freqai-takeaways.md`](freqai-takeaways.md).

## How the README screenshots are made

```bash
poetry run python tools/readme_shots.py                 # every picture in docs/images/
poetry run python tools/readme_shots.py --only room-3d  # one of them
```

The pictures show example data, not market data. The two rooms are photographed with the room
lab (`tools/room_lab.py`): it serves the real pages from memory, answers their questions with
made-up scenes run through the real Python code, and holds the page's clock still, so two runs
give the same picture. The 3D pictures are saved without loss at the size the room is drawn.
`robot-faces` is the `btc` close-up cut to the robot's head, once per face, with each face's
name under it; the crop is the same for every tile and each is scaled by a whole number.
`/charts?interval=1m` runs on the real FastAPI app on `127.0.0.1:8765`
with every storage read replaced by a seeded fake. (The painted room's design sheet,
`/world?gallery=1`, is still there to look at, but no longer in the README.) All of it goes through headless Chrome.

The script removes `DATABASE_URL` from the environment and makes `core.db.pool.get_pool`,
`psycopg.connect` and the pool constructor raise before the app is imported, so it cannot
reach a database. The scheduler, the Binance ingester and CSV snapshots are switched off. It
needs `google-chrome` on the path and a real graphics card; it refuses to draw without one.
