// /world in three.js: how long Python's last answer may be believed (S24 T23). Python
// alone says whether a price is old, by its own clock, but it cannot say so to a page
// that no longer reaches it. So every price comes with `keeps`, the seconds it may be
// shown as fresh without another answer, and with `later`, the words for after that. Here
// is only the stopwatch. The facts as a whole have a `keeps` too, and a `later`: the same
// keys, as they are to be shown once nobody has answered for so long. It reads the wall clock (`Date.now`), which goes on while the
// machine sleeps; a clock that was set, either way, makes a price old for a minute at most.

// The small screens' rows about these coins, as Python words them for an old price.
function aged(panels, late) {
  const age = (row) => (late.includes(row.symbol) && row.later ? row.later : row);
  return panels && Object.fromEntries(Object.entries(panels).map(([name, panel]) => [name,
    panel?.rows ? { ...panel, rows: panel.rows.map(age) } : panel?.open ? { ...panel, open: panel.open.map(age) } : panel]));
}

export function makeTrust({ now = () => Date.now() } = {}) {
  let facts = null, at = 0, worn = "false";
  const over = (item) => Math.abs(now() - at) / 1000 > (item?.keeps ?? Infinity);
  const gone = () => Object.entries(facts?.screens ?? {}).filter(([, item]) => over(item)).map(([symbol]) => symbol);
  return {
    // Python has answered.
    heard(told) { facts = told; at = now(); worn = "false"; },
    // -> whether a price or the facts have grown old since the last call.
    tick() { const is = [over(facts), ...gone()].join(), changed = is !== worn; worn = is; return changed; },
    // `facts` as they may be shown now.
    faced(told) {
      if (told?.later && over(told)) told = { ...told, ...told.later, boards: { ...told.boards, ...told.later.boards }, panels: { ...told.panels, ...told.later.panels }, over: true };
      const late = gone();
      if (!told || !late.length) return told;
      const screens = { ...told.screens }, tubes = { ...told.tubes }, days = { range_24h: { ...told.range_24h }, change_24h: { ...told.change_24h } };
      for (const symbol of late) {
        if (screens[symbol]) screens[symbol] = { ...screens[symbol], old: screens[symbol].later };
        // Nor does anybody know how its day went on: no level, no words, no range.
        if (tubes[symbol]) tubes[symbol] = { ...tubes[symbol], value: null, short: null, mood: null, height: null };
        for (const by of Object.values(days)) delete by[symbol];
      }
      return { ...told, screens, tubes, ...days, panels: aged(told.panels, late) };
    },
  };
}
