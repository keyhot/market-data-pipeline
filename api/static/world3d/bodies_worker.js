// /world in three.js: makes the trader's bodies off the page's thread: a module worker, no
// three.js, so it needs no import map. In: {specs: [...], rest}. Out, one message each:
// {type: "body", spec, head, buf} (buf is handed over), {type: "error", spec, message},
// then {type: "done"}. After each it rests `rest` times as long as it took.
import { pack } from "./pack.js";
import { forget, makeBody } from "./trader_core.js";

const LONGEST = 10000;                 // ms: the page takes 30 s without a word for a fault

self.onmessage = async ({ data: { specs, rest = 0 } }) => {
  for (const [i, spec] of specs.entries()) {
    const from = performance.now();
    try {
      const { head, buf } = pack(makeBody(spec));
      self.postMessage({ type: "body", spec, head, buf }, [buf]);
    } catch (e) {
      self.postMessage({ type: "error", spec, message: String(e?.stack || e).slice(0, 600) });
    }
    if (rest && i + 1 < specs.length) await new Promise((go) => { setTimeout(go, Math.min(LONGEST, rest * (performance.now() - from))); });
  }
  forget();
  self.postMessage({ type: "done" });
};
