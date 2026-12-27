# ruff: noqa: E501  (long lines are JavaScript inside strings)
"""The rules of hour, weather and event light in the 3D room (S24 R4b). Python decides which
hour and weather it is; the page only draws. What it looks like is judged by eye; here is
that every value has a drawing, that nothing jumps, and what keeps lightning and the beacon
safe to look at."""

import json

import pytest

from tests.room3d_node import run_room3d
from tests.world_node import needs_node
from world.daylight import PHASES, mix_at
from world.weather import KINDS

pytestmark = needs_node

AIR = """
const { makeAir } = await R("air.js"), H = await R("hours.js"), { LIGHTNING, REACH, lookOf, makeLightning, makeWeather } = await R("weather.js"), { NAMES, PAL, IDX } = await R("palette.js");
const symbols = ["BTCUSDT", "ETHUSDT"], air = (time = null) => makeAir({ symbols, time });
const big = (severity, payload = {}) => ({ event_type: "big_move", symbol: "BTCUSDT", severity, payload });
"""


def run(body, **given):
    return run_room3d(AIR + "".join(f"const {name} = {json.dumps(value)};\n" for name, value in given.items()) + body)


def test_every_weather_python_can_send_has_its_own_drawing():
    got = run("""out(kinds.map((kind) => JSON.stringify(lookOf({ kind, intensity: .7, wind: 0 }))));""", kinds=list(KINDS))
    assert len(set(got)) == len(KINDS)


def test_every_hour_python_can_send_has_its_own_colours():
    """And at night in clear weather every colour is itself: the picture that was approved."""
    got = run("""
      const table = (mix) => [...H.tables(H.sharesOf({ mix }))], all = phases.map((p) => table({ [p]: 1 }));
      out({ hours: H.HOURS, looks: Object.keys(H.LOOKS), different: new Set(all.map(String)).size, night: all[0].slice(0, NAMES.length).every((v, i) => v === i) });""", phases=list(PHASES))
    assert got["hours"] == got["looks"] == list(PHASES) and got["different"] == len(PHASES) and got["night"]


@pytest.mark.parametrize("weather", [None, {}, {"kind": "frogs", "intensity": 1, "wind": 1}, {"kind": "toString"}, {"kind": 7}, "rain",
                                     {"kind": "clear", "intensity": "x", "wind": None}])
def test_an_unknown_weather_is_clear(weather):
    assert run("""out(JSON.stringify(lookOf(weather)) === JSON.stringify(lookOf({ kind: "clear", intensity: 0, wind: 0 })));""", weather=weather)


@pytest.mark.parametrize("time", [None, {}, {"mix": None}, {"mix": {"noon": 1}}, {"mix": {"day": "x"}}, {"mix": {"day": -2}}, {"mix": "day"}, "day"])
def test_an_unknown_hour_is_night(time):
    assert run("out(H.sharesOf(time));", time=time) == [1, 0, 0, 0]


def test_numbers_out_of_range_do_no_harm():
    got = run("""const w = lookOf({ kind: "storm", intensity: 1e9, wind: -4 }), v = lookOf({ kind: "rain", intensity: NaN, wind: 1e9 });
      out([w.rain, w.wind, v.wind, Object.values({ ...w, ...v }).every(Number.isFinite)]);""")
    assert got == [1, 0, 1, True]


def test_at_every_moment_of_a_day_and_in_any_weather_the_window_is_in_palette_colours():
    got = run("""
      let high = 0, tables = 0;
      for (const mix of mixes) for (const [gloom, flat] of [[0, 0], [1, 1], [.4, .7]]) { high = Math.max(high, ...H.tables(H.sharesOf({ mix }), { gloom, flat })); tables++; }
      out({ high, tables, n: NAMES.length, unknown: Object.values(H.LOOKS).flatMap((l) => [...Object.values(l.walls), ...Object.values(l.near), l.fog, l.gleam, ...[l.sky, l.cloud, l.orb, l.snow, l.bolt, l.flake].join(" ").split(" ")]).filter((n) => !(n in PAL)) });""",
              mixes=[mix_at(i / 4) for i in range(96)])
    assert got["tables"] == 288 and got["high"] < got["n"] and got["unknown"] == []


def test_sky_and_city_wear_the_colours_of_one_hour_at_every_moment_of_the_day():
    """Colour by colour on its own way, the window was rose pieces between blue towers at 06:00, 08:00 and 18:00."""
    got = run("""
      const pure = H.HOURS.map((_, k) => String(H.tables(H.HOURS.map((_, i) => +(i === k)))));
      out(mixes.map((mix) => pure.indexOf(String(H.tables(H.sharesOf({ mix }))))));""", mixes=[mix_at(i / 12) for i in range(288)])
    assert set(got) == {0, 1, 2, 3} and sum(a != b for a, b in zip(got, got[1:])) == 4


def test_the_window_changes_over_as_one_piece_dot_by_dot_and_only_forwards():
    got = run("""
      const { PATTERN, DOTS, TURNED, WIDE, ROW, HOURS } = H, a = air({ mix: { day: 1 } }), size = WIDE * ROW.count, pure = HOURS.map((_, k) => String(H.tables(HOURS.map((_, i) => +(i === k))).map((v, i) => (i === TURNED ? 0 : v))));
      const V = () => ({ value: { set() {} } }), u = { uAir: V(), uSky: V(), uBusy: V(), uDrift: V(), uWet: V(), uBolt: V(), uOrb: V() }, data = a.hour.texture.image.data, seen = [];
      const look = () => { a.set(u); const dots = data[TURNED], half = (k) => pure.indexOf(String(data.slice(k * size, (k + 1) * size).map((v, i) => (i === TURNED ? 0 : v)))); seen.push([dots, half(0), dots ? half(1) : null]); };
      a.tell({ time: { mix: { day: 1 } } }); look(); a.tell({ time: { mix: { day: .5, dusk: .5 } } }); for (let i = 0; i < 300; i++) { a.tick(.2); look(); } const tie = seen.splice(0).every(([d, f]) => d === 0 && f === 2);
      a.tell({ time: { mix: { day: .49, dusk: .51 } } }); let t = 0; while (a.wears.from !== 3 && t < 300) { a.tick(.2); t += .2; look(); }
      out({ tie, t, dots: seen.map((s) => s[0]), whole: seen.every(([d, f, n]) => d ? f === 2 && n === 3 : f === 2 || f === 3), last: seen.at(-1), order: [...PATTERN].sort((x, y) => x - y).join() === [...Array(DOTS).keys()].join() });""")
    assert got["tie"] and got["whole"] and got["order"] and 20 < got["t"] < 60 and got["last"] == [0, 3, None]
    on_the_way = got["dots"][:-1]
    assert on_the_way == sorted(on_the_way) and set(on_the_way) == set(range(16))


def test_the_first_weather_and_hour_are_there_at_once_and_a_change_takes_10_to_20_seconds():
    got = run("""
      const a = air(), room = (kind, mix) => ({ weather: { kind, intensity: 1, wind: 1 }, time: { mix } }), t = {};
      a.tell(room("clear", { day: 1 })); const first = [a.shares[2], a.weather.now.rain];
      a.tell(room("storm", { night: 1 }));
      for (let i = 1; i <= 30 * 60; i++) { a.tick(1 / 30); if (a.weather.now.rain > .95) t.rain ??= i / 30; if (a.shares[0] > .95) t.night ??= i / 30; if (i === 30) t.soon = a.weather.now.rain; }
      out({ first, ...t, end: [a.shares[0], a.weather.now.rain] });""")
    assert got["first"] == [1, 0] and got["soon"] < 0.25 and got["end"] == [1, 1]
    assert 10 <= got["rain"] <= 20 and 10 <= got["night"] <= 20


def test_the_light_is_not_long_between_two_hours_and_a_whole_hour_stays_whole():
    got = run("""out([[1, 0, 0, 0], [0, 0, 1, 0], [.5, .5, 0, 0], [0, .7, .3, 0], [0, .3, .7, 0]].map((s) => H.settled(s)));""")
    assert got[:3] == [[1, 0, 0, 0], [0, 0, 1, 0], [0.5, 0.5, 0, 0]]
    assert all(sum(s) == pytest.approx(1) for s in got) and got[3][2] < 0.08 and got[4][1] < 0.08


def test_the_page_knows_the_hour_before_the_first_state():
    got = run("""const a = air({ mix: { day: 1 } }); a.tick(1 / 30); out(a.shares);""")
    assert got == [0, 0, 1, 0]


def test_lightning_is_rare_slow_and_only_in_a_storm():
    """Viewer safety: at least 8 s apart, no jump in brightness, whatever the weather does meanwhile."""
    got = run("""
      const { rng } = await R("kit.js"), starts = []; let step = 0, calm = 0, high = 0;
      for (let seed = 1; seed < 6; seed++) { const l = makeLightning(rng(seed)); let was = 0, last = null;
        for (let i = 0; i < 30 * 1800; i++) { const storm = Math.floor(i / 97) % 3 ? 1 : 0, now = l.tick(1 / 30, storm); if (was === 0 && now > 0) { if (last !== null) starts.push(i / 30 - last); last = i / 30; } step = Math.max(step, Math.abs(now - was)); high = Math.max(high, now); was = now; }
        const quiet = makeLightning(rng(seed)); for (let i = 0; i < 9000; i++) calm = Math.max(calm, quiet.tick(1 / 30, 0)); }
      out({ n: starts.length, least: Math.min(...starts), step, calm, high, rise: LIGHTNING.rise });""")
    assert got["n"] > 300 and got["least"] >= 8 and got["calm"] == 0 and 0.9 < got["high"] <= 1
    assert got["rise"] >= 0.9 and got["step"] < 0.07


def test_lightning_never_lights_the_whole_window_nor_turns_it_white():
    """It reaches a circle in the window, the window is a sixth of the picture, and its tones stay close to the cloud's."""
    got = run("""
      const { CITY } = await R("shaders.js"), { NAMES: N } = await R("palette.js");
      const lum = (i) => [1, 3, 5].map((k) => parseInt(PAL[N[i]].slice(k, k + 2), 16) / 255).map((v) => (v <= .04045 ? v / 12.92 : ((v + .055) / 1.055) ** 2.4)).reduce((s, v, k) => s + v * [.2126, .7152, .0722][k], 0);
      const jump = H.HOURS.map((h, k) => { const t = H.tables(H.HOURS.map((_, i) => +(i === k)), { gloom: 1, flat: 1 }), at = (c) => lum(t[H.ROW.sky * H.WIDE + c]); return at(H.COL.bolt + 2) - at(H.COL.cloud + 1); });
      out({ share: Math.PI * REACH ** 2 / (960 * 480), uses: CITY.includes(`/${REACH.toFixed(1)}`), jump });""")
    assert got["share"] < 0.03 and got["uses"]
    # Night is what the stream shows most: there it stays under a tenth of white. By day the sky is bright already.
    assert got["jump"][0] < 0.25 and max(got["jump"]) < 0.65


def test_an_event_lights_its_own_chart_by_tier_and_all_of_it_goes_back_to_rest():
    got = run("""
      const res = [4, 5, 8, 14].map((severity) => { const a = air(); a.happens(big(severity)); const t = { chart: 0, other: 0, rack: 1, beacon: 0, step: 0 }; let was = [0, 0], end = 0;
        for (let i = 1; i <= 30 * 8; i++) { if (i === 30) a.told(); a.tick(1 / 30); const l = a.lamps(), b = Math.abs(a.light.beacon); t.chart = Math.max(t.chart, l.chart1[0] - 1); t.other = Math.max(t.other, l.chart2[0] - 1); t.rack = Math.max(t.rack, a.hurry); t.beacon = Math.max(t.beacon, b);
          t.step = Math.max(t.step, Math.abs(b - was[1]), Math.abs(l.chart1[0] - 1 - was[0]) / 1.5); was = [l.chart1[0] - 1, b]; if (l.chart1[0] > 1 || b > 0 || a.hurry > 1) end = i / 30; }
        return { ...t, end }; });
      out(res);""")
    none, one, two, three = got
    assert none["chart"] == none["beacon"] == 0 and none["rack"] == 1 and none["end"] == 0
    assert 0 < one["chart"] < two["chart"] < three["chart"] and one["beacon"] == two["beacon"] == 0 < three["beacon"]
    assert 1 < one["rack"] < two["rack"] < three["rack"] and all(t["other"] == 0 for t in got)
    assert 4.5 < three["end"] < 5.4 and all(t["step"] < 0.12 for t in got)      # up 0.7, stays 2.6, down 1.8 s


def test_the_beacon_stays_until_the_robot_has_told_it_and_no_longer_than_15_seconds():
    got = run("""
      out([null, 1, 9, 40].map((told) => { const a = air(); a.happens(big(14, { return: -.05 })); let full = 0, end = 0, step = 0, was = 0;
        for (let i = 1; i <= 30 * 60; i++) { if (told !== null && i === told * 30) a.told(); a.tick(1 / 30); const b = -a.light.beacon; if (b > .99) full = i / 30; if (b > 0) end = i / 30; step = Math.max(step, Math.abs(b - was)); was = b; }
        return [full, end, step]; }));""")
    never, soon, later, late = got
    assert 14.5 < never[0] <= 15.1 and never[1] < 17 and late == never
    assert 3 < soon[0] < 3.5 and soon[1] < 5.4                        # as short as it always was, not shorter
    assert 8.9 < later[0] < 9.2 and later[1] < 11
    assert all(step < 0.12 for _, _, step in got)


def test_a_burst_of_events_keeps_the_light_up_and_cannot_make_it_strobe():
    got = run("""
      const a = air(); const seen = [], beacons = []; let was = 0, up = false, turns = 0, on = false;
      for (let i = 0; i < 30 * 120; i++) { if (i % 7 === 0) a.happens(big(14)); a.tick(1 / 30); const c = a.lamps().chart1[0], b = Math.max(...a.beacon()) > 0; seen.push(c); if (b && !on) beacons.push(i / 30); on = b; }
      out({ low: Math.min(...seen.slice(60)), high: Math.max(...seen), beacons });""")
    assert got["low"] == got["high"] == 2.5
    assert len(got["beacons"]) >= 5 and all(b - a >= 20 for a, b in zip(got["beacons"], got["beacons"][1:]))


def test_the_beacon_is_red_for_bad_news_and_amber_for_the_rest():
    got = run("""
      out([-.05, .05].map((r) => { const a = air(); a.happens(big(14, { return: r })); for (let i = 0; i < 24; i++) a.tick(1 / 30); return [...a.beacon(), a.light.beacon]; }));""")
    bad, good = got
    assert bad[1] < bad[0] * 0.1 and bad[3] < 0 and good[1] > good[0] * 0.2 and good[3] > 0


def test_the_light_for_the_figures_is_five_plain_numbers():
    got = run("""
      const at = (mix, kind = "clear") => { const a = air(); a.rest({ time: { mix }, weather: { kind, intensity: 1, wind: 1 } }); return a.light; };
      out({ night: at({ night: 1 }), dawn: at({ dawn: 1 }), day: at({ day: 1 }), dusk: at({ dusk: 1 }), storm: at({ day: 1 }, "storm") });""")
    assert got["night"] == {"level": 0, "tint": 0, "glow": 0, "beacon": 0, "window": 0}
    assert got["day"]["level"] == 1 and got["day"]["tint"] < 0 < got["dusk"]["tint"]
    assert 0 < got["dawn"]["level"] < 1 and 0 < got["storm"]["level"] < got["day"]["level"]
    # The violet of dusk reaches him from the window; noon and night have none of it.
    assert got["dusk"]["window"] == 1 and got["day"]["window"] == 0 < got["dawn"]["window"] < 0.5


def test_by_day_the_robot_is_a_step_darker_than_built_and_the_far_towers_have_tones_of_their_own():
    """Its cream paint was the palest thing in the room at noon, and the city one flat grey."""
    got = run("""
      const paint = (mix) => { const a = air(); a.rest({ time: { mix } }); return a.paint; }, t = H.tables([0, 0, 1, 0]), at = (name, step) => NAMES[t[step * H.WIDE + IDX[name]]];
      out({ night: paint({ night: 1 }), day: paint({ day: 1 }), near: ["k3", "a2", "a3", "b4"].map((n) => at(n, 0)), sky: [0, 1, 2, 3, 4, 5].map((c) => NAMES[t[H.ROW.sky * H.WIDE + c]]) });""")
    assert got["night"] == 1 and 0.6 < got["day"] < 0.75           # (6 / 7) ** 2: one step of eight
    assert len(set(got["near"])) >= 3 and not set(got["near"]) & set(got["sky"][1:])


def test_changing_the_weather_and_the_hour_never_bakes_the_room_again():
    got = run_room3d("""
      await load(); await clock.advance(1000); const picture = window.__world3d.picture(), before = picture.bakes;
      picture.air.tell({ weather: { kind: "storm", intensity: 1, wind: 1 }, time: { mix: { dusk: 1 } } }); picture.air.happens({ event_type: "big_move", symbol: "BTCUSDT", severity: 14, payload: {} });
      await clock.advance(20000); out({ before, after: picture.bakes, dusk: picture.air.shares[3], rain: picture.air.weather.now.rain, failed: window.__roomFailed ?? null });""")
    assert got["before"] == got["after"] == 1 and got["dusk"] > 0.9 and got["rain"] > 0.9 and got["failed"] is None
