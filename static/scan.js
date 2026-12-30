// The real shapes of roofs and stadiums from USGS's laser scans of the US: open point clouds on Amazon, cut into tiles from coarse to fine (EPT) that a page may read.
const HOME = "https://s3-us-west-2.amazonaws.com/usgs-lidar-public", R = 6378137, FINEST = .75, COARSEST = 2.6, MOST = 1400, POINTS = 5e6;
export const CREDIT = "Roof shapes from USGS laser scans";

const X = (lon) => lon * Math.PI / 180 * R, Y = (lat) => Math.asinh(Math.tan(lat * Math.PI / 180)) * R;
const json = async (u) => { const r = await fetch(u, { signal: AbortSignal.timeout(20000) }); if (!r.ok) throw new Error(`${u} ${r.status}`); return r.json(); };
const middle = (l) => { l.sort((a, b) => a - b); return l[l.length >> 1]; };
const within = (ring, x, y) => { let on = false; for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) { const [a, b] = ring[i], [c, d] = ring[j]; if ((b > y) !== (d > y) && x < (c - a) * (y - b) / (d - b) + a) on = !on; } return on; };

/** Whether a map isn't too wide for this: its cells would be too coarse to show a roof. */
export const fits = ([w, s, e, n]) => { const k = Math.cos((s + n) / 2 * Math.PI / 180); return Math.max((X(e) - X(w)) * k, (Y(n) - Y(s)) * k) <= MOST * COARSEST; };

/** The tiles of one scan over the box, as deep as POINTS allows: {urls, count: points in the box, about} or null. */
async function tiles(name, box) {
  const m = await json(`${HOME}/${name}/ept.json`), b = m.bounds, side = b[3] - b[0], all = [], area = (box[2] - box[0]) * (box[3] - box[1]);
  if (m.dataType !== "laszip") return null;
  const share = (key) => {                                  // how much of a tile is in the box
    const [d, i, j] = key.split("-").map(Number), s = side / 2 ** d, x = b[0] + i * s, y = b[1] + j * s;
    return Math.max(0, Math.min(x + s, box[2]) - Math.max(x, box[0])) * Math.max(0, Math.min(y + s, box[3]) - Math.max(y, box[1])) / (s * s);
  };
  for (let todo = ["0-0-0-0"]; todo.length;) {
    const got = await Promise.all(todo.map((k) => json(`${HOME}/${name}/ept-hierarchy/${k}.json`))); todo = [];
    for (const page of got) for (const [k, n] of Object.entries(page)) { const s = share(k); if (!s) continue; if (n < 0) todo.push(k); else all.push({ k, n: n * s, d: +k.split("-")[0] }); }
  }
  const ground = area * Math.cos(2 * Math.atan(Math.exp((box[1] + box[3]) / 2 / R)) - Math.PI / 2) ** 2; let use = [], count = 0;
  for (let d = 0; ; d++) { const l = all.filter((q) => q.d === d), n = l.reduce((s, q) => s + q.n, 0); if (!l.length && d > 30 || count + n > POINTS || count > ground / FINEST ** 2 * 2.5) break; use.push(...l); count += n; }
  return count > ground / COARSEST ** 2 / 2 ? { urls: use.map((q) => `${HOME}/${name}/ept-data/${q.k}.laz`), count, ground } : null;
}

/**
 * The height of whatever stands there, over the box [west, south, east, north]: {name, year, box: in web map meters, nx, ny, top: Float32Array from the north-west, in our land's meters} or null where there's no scan.
 * land(lat, lon): the height of the bare ground in our own map; it lines the two up, and tells feet from meters.
 */
export async function load([w, s, e, n], land, told = () => {}) {
  if (!fits([w, s, e, n])) return null;
  const box = [X(w), Y(s), X(e), Y(n)], lon = (w + e) / 2 * 100, lat = (s + n) / 2 * 100, k = Math.cos(lat / 100 * Math.PI / 180);
  if (lat < 1300 || lat > 7200 || (lon > -6400 && lon < 14400)) return null;                                        // nowhere near the US
  const list = await json(new URL("./scans.json?v=1", import.meta.url)), near = list.filter(([, , l]) => l.some((f) => { const r = []; for (let i = 0; i < f.length; i += 2) r.push([f[i], f[i + 1]]); return within(r, lon, lat); }));
  for (const [name, year] of near.slice(0, 5)) {
    const t = await tiles(name, box).catch((x) => (console.error(x), null)); if (!t) continue;
    const cell = Math.max(FINEST, 1.25 * Math.sqrt(t.ground / t.count), Math.max(box[2] - box[0], box[3] - box[1]) * k / MOST), nx = Math.round((box[2] - box[0]) * k / cell), ny = Math.round((box[3] - box[1]) * k / cell), team = 3; let done = 0;
    const parts = await Promise.all(Array.from({ length: team }, (_, i) => new Promise((ok, no) => {
      const q = new Worker(new URL("./scan-worker.js?v=1", import.meta.url)), end = (f, x) => { q.terminate(); f(x); };
      q.onerror = (x) => end(no, new Error(x.message)); q.onmessage = ({ data: m }) => { if (m.done) told(++done / t.urls.length); else if (m.error) end(no, new Error(m.error)); else end(ok, m); };
      q.postMessage({ box, nx, ny, urls: t.urls.filter((_, j) => j % team === i) });
    })));
    const g = settle(parts, nx, ny, box, land); if (g) return { name, year, box, nx, ny, top: g };
  }
  return null;
}

/** One grid out of the workers' grids: empty cells filled from beside them, single stray points taken out, heights moved to our ground. Null if it doesn't fit our ground. */
export function settle(parts, nx, ny, box, land) {
  const top = parts[0].top, low = parts[0].low; let empty = 0;
  for (const p of parts.slice(1)) for (let i = 0; i < top.length; i++) { if (p.top[i] > top[i]) top[i] = p.top[i]; if (p.low[i] < low[i]) low[i] = p.low[i]; }
  const pairs = [], step = Math.max(1, Math.floor(top.length / 40000)) | 1;
  for (let i = 0; i < top.length; i += step) if (low[i] < 1e8) { const [la, lo] = place({ nx, ny, box }, i % nx, Math.floor(i / nx)); pairs.push([low[i], land(la, lo)]); }
  if (pairs.length < 50) return null;
  const miss = (f) => { const m = middle(pairs.map(([a, b]) => b - a * f)); return [m, middle(pairs.map(([a, b]) => Math.abs(b - a * f - m))), f]; }, m = miss(1), ft = miss(.3048006), [move, off, unit] = Math.abs(ft[0]) + ft[1] < Math.abs(m[0]) + m[1] - 3 ? ft : m;
  if (Math.abs(move) > 60 || off > 6) return null;
  for (let i = 0; i < top.length; i++) if (top[i] < -1e8) { top[i] = NaN; empty++; } else top[i] = top[i] * unit + move;
  if (empty > .6 * top.length) return null;
  for (let turn = 0; empty && turn < 60; turn++) {          // water and black roofs send nothing back
    const old = top.slice(); empty = 0;
    for (let j = 0; j < ny; j++) for (let i = 0; i < nx; i++) {
      const q = j * nx + i; if (old[q] === old[q]) continue; let a = 0, c = 0;
      for (const [x, y] of [[-1, 0], [1, 0], [0, -1], [0, 1]]) { const u = i + x, v = j + y; if (u < 0 || v < 0 || u >= nx || v >= ny) continue; const h = old[v * nx + u]; if (h === h) { a += h; c++; } }
      if (c) top[q] = a / c; else empty++;
    }
  }
  const out = top.slice(), nine = new Float32Array(9);
  for (let j = 1; j < ny - 1; j++) for (let i = 1; i < nx - 1; i++) { let c = 0; for (let y = -1; y < 2; y++) for (let x = -1; x < 2; x++) nine[c++] = top[(j + y) * nx + i + x]; nine.sort(); if (nine[4] === nine[4]) out[j * nx + i] = nine[4]; }
  const flat = slide(slide(out, nx, ny, Math.min), nx, ny, Math.max);                                                  // without anything under 5 cells wide
  for (let i = 0; i < out.length; i++) if (out[i] > flat[i] + SPIKE) out[i] = flat[i];
  return out;
}
const SPIKE = 6;                                            // meters: masts, cranes and flocks of birds higher than this over what's around them are left out; they wouldn't print either
/** The least or the most of 5 x 5 cells around each. */
function slide(h, nx, ny, best) {
  const a = new Float32Array(h.length), b = new Float32Array(h.length);
  for (let j = 0; j < ny; j++) for (let i = 0; i < nx; i++) { let v = h[j * nx + i]; for (let k = -2; k < 3; k++) if (i + k >= 0 && i + k < nx) v = best(v, h[j * nx + i + k]); a[j * nx + i] = v; }
  for (let j = 0; j < ny; j++) for (let i = 0; i < nx; i++) { let v = a[j * nx + i]; for (let k = -2; k < 3; k++) if (j + k >= 0 && j + k < ny) v = best(v, a[(j + k) * nx + i]); b[j * nx + i] = v; }
  return b;
}
/** Latitude and longitude of a cell's middle. */
const place = ({ nx, ny, box }, i, j) => [Math.atan(Math.sinh((box[3] - (j + .5) / ny * (box[3] - box[1])) / R)) * 180 / Math.PI, (box[0] + (i + .5) / nx * (box[2] - box[0])) / R * 180 / Math.PI];

const FLAT = 1.2, WIDE = 350, NEW = 2.5;                    // meters a roof may vary and still be drawn flat; square meters under which it always is; lower than this over the ground, the building wasn't there yet
/**
 * Gives buildings (from buildings.js) their scanned heights. Those with a shape worth showing get `roof`: {nx, ny, west, north, east, south, h: Float32Array of meters over the building's ground}, which goes past the walls.
 */
export function raise(list, scan, land) {
  const { nx, ny, box, top } = scan, ax = nx / (box[2] - box[0]), ay = ny / (box[3] - box[1]); let shaped = 0;
  const done = list.map((q) => {
    const rings = q.rings.map((r) => r.map(([la, lo]) => [(X(lo) - box[0]) * ax, (box[3] - Y(la)) * ay])), r = rings[0], xs = r.map((p) => p[0]), ys = r.map((p) => p[1]);
    const i0 = Math.floor(Math.min(...xs)) - 1, i1 = Math.ceil(Math.max(...xs)) + 1, j0 = Math.floor(Math.min(...ys)) - 1, j1 = Math.ceil(Math.max(...ys)) + 1;
    if (i0 < 0 || j0 < 0 || i1 > nx || j1 > ny) return q;
    const w = i1 - i0, d = j1 - j0, h = new Float32Array(w * d).fill(NaN); let got = [];
    for (let j = 0; j < d; j++) {                           // the cells whose middle is inside
      const y = j + j0 + .5, cut = []; for (const l of rings) l.forEach(([a, b], i) => { const [c, e] = l[(i + 1) % l.length]; if ((b > y) !== (e > y)) cut.push(a + (y - b) / (e - b) * (c - a)); }); cut.sort((a, b) => a - b);
      for (let c = 0; c + 1 < cut.length; c += 2) for (let i = Math.max(0, Math.ceil(cut[c] - .5 - i0)); i + i0 + .5 < cut[c + 1] && i < w; i++) { const t = top[(j + j0) * nx + i + i0]; if (t === t) { h[j * w + i] = t; got.push(t); } }
    }
    if (got.length < 4) return q;
    const inner = [];                                       // without the outermost cells, which are half street
    for (let j = 1; j < d - 1; j++) for (let i = 1; i < w - 1; i++) { const p = j * w + i; if (h[p] === h[p] && h[p - 1] === h[p - 1] && h[p + 1] === h[p + 1] && h[p - w] === h[p - w] && h[p + w] === h[p + w]) inner.push(p); }
    if (inner.length >= 6) { const t = inner.map((p) => h[p]); h.fill(NaN); inner.forEach((p, i) => { h[p] = t[i]; }); got = t; }
    const ground = q.rings[0].reduce((s, [la, lo]) => s + land(la, lo), 0) / r.length, mid = middle(got), wall = mid - ground, tall = got[Math.floor(got.length * .9)] - ground, off = got.reduce((s, t) => s + Math.abs(t - mid), 0) / got.length;
    if (wall < NEW && off < FLAT || !q.guess && q.h > 15 && tall < .6 * q.h) return q;      // or was still being built
    if (got.length < 40 || q.m2 < WIDE || off < Math.max(FLAT, .03 * wall)) return { ...q, h: Math.max(NEW, wall), low: 0, guess: false };
    let lack = true;
    while (lack) {                                          // carried on past the walls, so that they can be cut clean
      lack = false; const old = h.slice();
      for (let j = 0; j < d; j++) for (let i = 0; i < w; i++) {
        if (old[j * w + i] === old[j * w + i]) continue; let a = 0, c = 0;
        for (let y = -1; y < 2; y++) for (let x = -1; x < 2; x++) { const u = i + x, v = j + y; if (u < 0 || v < 0 || u >= w || v >= d) continue; const t = old[v * w + u]; if (t === t) { a += t; c++; } }
        if (c) h[j * w + i] = a / c; else lack = true;
      }
    }
    let peak = 0; for (let i = 0; i < h.length; i++) { h[i] = Math.max(.5, h[i] - ground); peak = Math.max(peak, h[i]); }
    shaped++; const [n, west] = place(scan, i0, j0), [so, east] = place(scan, i1 - 1, j1 - 1);
    return { ...q, h: peak, low: 0, guess: false, roof: { nx: w, ny: d, west, north: n, east, south: so, h } };
  });
  const size = done.reduce((s, q) => s + (q.roof ? q.roof.nx * q.roof.ny : 0), 0), by = Math.sqrt(size / CELLS);
  return { list: by > 1 ? done.map((q) => (q.roof ? { ...q, roof: coarser(q.roof, by) } : q)) : done, shaped };
}
const CELLS = 7e5;                                          // of roof in one view, more would turn it slow
/** A roof with its cells `by` times as wide. */
export function coarser(r, by) {
  const nx = Math.max(2, Math.round((r.nx - 1) / by) + 1), ny = Math.max(2, Math.round((r.ny - 1) / by) + 1), h = new Float32Array(nx * ny);
  for (let j = 0; j < ny; j++) for (let i = 0; i < nx; i++) h[j * nx + i] = r.h[Math.round(j / (ny - 1) * (r.ny - 1)) * r.nx + Math.round(i / (nx - 1) * (r.nx - 1))];
  return { ...r, nx, ny, h };
}
