// /world in three.js: every question to the server ends. One that is accepted and never
// answered would hold a connection for good, and OBS gives all its pages six per host (KI-013).
export const ASK_MS = 10000;

/** Fetches `url` and reads the answer with `read(response)`, both within ASK_MS; else it throws. */
export async function ask(url, read, options = {}) {
  const stop = new AbortController(), timer = setTimeout(() => stop.abort(), ASK_MS);
  try {
    return await read(await fetch(url, { ...options, signal: stop.signal }));
  } finally {
    clearTimeout(timer);
  }
}
/** The `data` of an answer, or null if the server says no. Read to the end either way (KI-118). */
export const askData = (url) => ask(url, async (response) => {
  if (response.ok) return (await response.json()).data;
  await response.text();
  return null;
});
