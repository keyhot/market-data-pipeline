// MACD, the usual 12, 26 and 9 candles: how far a quick average of the price is from a slow
// one (`line`), the average of that (`signal`), and what is between them (`gap`).
const FAST = 12, SLOW = 26, SIGNAL = 9;

// Candles it takes before the first value has forgotten where the averages began.
export const WARM_UP = SLOW * 3 + SIGNAL;

const average = (values, n) => {
  const k = 2 / (n + 1);
  let last = values[0];
  return values.map((v) => (last += (v - last) * k));
};

/** `candles`: [{slot, c}], oldest first -> [{slot, line, signal, gap}] without the warm-up, or null when there are too few. */
export function macdOf(candles) {
  if (candles.length <= WARM_UP) return null;
  const closes = candles.map(({ c }) => c), slow = average(closes, SLOW);
  const line = average(closes, FAST).map((v, i) => v - slow[i]), signal = average(line, SIGNAL);
  return candles.map(({ slot }, i) => ({ slot, line: line[i], signal: signal[i], gap: line[i] - signal[i] })).slice(WARM_UP);
}
