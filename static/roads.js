// Roads and trails colored by their score, and the best places on them, for the "Analyze an area" page.
// Lines are {road: true or false (a trail), line: [[lat, lon], ...]}. Parks bring their own; elsewhere they come from OpenStreetMap.

const SERVERS = ["https://overpass-api.de/api/interpreter", "https://overpass.private.coffee/api/interpreter"];
const KEEP = 30 * 864e5, SHELF = "roads-1", M = 111320;
const MOST_KM2 = 300;                                      // streets and driveways only in a box up to this size: there are too many

/** Public roads inside [west, south, east, north]. */
export async function load([w, s, e, n]) {
  const km2 = (e - w) * Math.cos((s + n) / 2 * Math.PI / 180) * (n - s) * 111.32 ** 2, small = km2 <= MOST_KM2;
  const box = [s, w, n, e].map((v) => v.toFixed(4)).join(",");
  const body = "data=" + encodeURIComponent(`[out:json][timeout:60][bbox:${box}];way[highway~"^(trunk|primary|secondary|tertiary|unclassified|road${small ? "|residential|living_street|service" : ""})$"][service!~"^(driveway|parking_aisle|drive-through|emergency_access)$"][access!~"^(private|no)$"];out geom qt;`);
  const shelf = await globalThis.caches?.open(SHELF).catch(() => null), key = `https://roads.invalid/${box}`, old = await shelf?.match(key);
  const read = (elements) => elements.filter((q) => q.geometry).map((q) => ({ road: true, line: q.geometry.map((p) => [p.lat, p.lon]) }));
  if (old && Date.now() - old.headers.get("X-Made") < KEEP) return read(await old.json());
  for (const url of SERVERS) {
    try {
      const r = await fetch(url, { method: "POST", headers: { "Content-Type": "application/x-www-form-urlencoded" }, body, signal: AbortSignal.timeout(65000) });
      if (!r.ok) throw new Error(`${url} ${r.status}`);
      const j = await r.json(); if (/error/.test(j.remark || "")) throw new Error(j.remark);      // out of time or memory: only a part came
      shelf?.put(key, new Response(JSON.stringify(j.elements), { headers: { "X-Made": Date.now() } })).catch(() => {});
      return read(j.elements);
    } catch (x) { console.error(x); }
  }
  if (old) return read(await old.json());
  throw new Error("The road map is busy or can't be reached. Try again in a minute.");
}

/**
 * Cuts the lines where their score changes. cells: tenths of a dB on the area's grid, null where nothing is scored.
 * Returns {bands: Map(whole dB -> lines), road: [{lat, lon, v}], trail: [...]}, with v in tenths of a dB for every place looked at.
 */
export function rate(d, cells, lines) {
  const [w, s, e, n] = d.bounds, k = Math.cos((s + n) / 2 * Math.PI / 180) * M, step = Math.max(8, d.spacing_m / 2), out = { bands: new Map(), road: [], trail: [] };
  const at = (la, lo) => { const i = Math.floor((lo - w) / (e - w) * d.nx), j = Math.floor((n - la) / (n - s) * d.ny); return i >= 0 && j >= 0 && i < d.nx && j < d.ny ? cells[j * d.nx + i] : null; };
  for (const q of lines) {
    const seen = q.road ? out.road : out.trail;
    let now = null, run = null;
    const add = (la, lo, v) => {
      const b = v === null ? null : Math.max(-6, Math.min(6, Math.round(v / 10)));
      run?.push([la, lo]);                                  // the last piece reaches to here
      if (b !== now) {
        now = b; run = b === null ? null : [[la, lo]];
        if (run) (out.bands.get(b) || out.bands.set(b, []).get(b)).push(run);
      }
      if (v !== null) seen.push({ lat: la, lon: lo, v });
    };
    q.line.forEach(([la, lo], i) => {
      if (!i) { add(la, lo, at(la, lo)); return; }
      const [a, o] = q.line[i - 1], m = Math.max(1, Math.ceil(Math.hypot((la - a) * M, (lo - o) * k) / step));
      for (let j = 1; j <= m; j++) { const y = a + (la - a) * j / m, x = o + (lo - o) * j / m; add(y, x, at(y, x)); }
    });
  }
  return out;
}

/** The best few of the places looked at, at least `apart` meters from each other. */
export function best(seen, many, apart) {
  const out = [];
  for (const p of [...seen].sort((a, b) => b.v - a.v)) {
    const k = Math.cos(p.lat * Math.PI / 180);
    if (out.every((q) => Math.hypot(p.lat - q.lat, (p.lon - q.lon) * k) * M >= apart)) out.push(p);
    if (out.length === many) break;
  }
  return out;
}
