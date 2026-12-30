// Buildings anywhere in the world, with their heights, from Overture Maps' open tiles: one big file on Amazon that a page may read parts of.
// The file's layout: PMTiles 3 (github.com/protomaps/PMTiles) holding Mapbox vector tiles 2.1, both read here.

const HOME = "https://overturemaps-extras-us-west-2.s3.us-west-2.amazonaws.com", Z = 14, MOST = 80, FLOOR_M = 3.3, KEEP = 30 * 864e5, SHELF = "buildings-1";
export const CREDIT = "Buildings © OpenStreetMap contributors, Microsoft, Google and others, Overture Maps Foundation";

const fetched = async (url, a, n) => { const r = await fetch(url, { headers: a === undefined ? {} : { Range: `bytes=${a}-${a + n - 1}` }, signal: AbortSignal.timeout(30000) }); if (!r.ok) throw new Error(`${url} ${r.status}`); return r; };
const bytes = async (url, a, n) => new Uint8Array(await (await fetched(url, a, n)).arrayBuffer());
const unzip = async (b, kind) => (kind === 2 ? new Uint8Array(await new Response(new Blob([b]).stream().pipeThrough(new DecompressionStream("gzip"))).arrayBuffer()) : b);

/** Reads the numbers of a packed file one after the other. */
class Reader {
  constructor(b, at = 0, end = b.length) { this.b = b; this.at = at; this.end = end; this.d = new DataView(b.buffer, b.byteOffset, b.byteLength); }
  int() { let v = 0, k = 1, c; do { c = this.b[this.at++]; v += (c & 127) * k; k *= 128; } while (c > 127); return v; }
  part() { const n = this.int(), r = new Reader(this.b, this.at, this.at + n); this.at += n; return r; }
  skip(kind) { if (kind === 0) this.int(); else if (kind === 1) this.at += 8; else if (kind === 2) this.at += this.int(); else this.at += 4; }
  text() { return new TextDecoder().decode(this.b.subarray(this.at, this.end)); }
  *fields() { while (this.at < this.end) { const t = this.int(); yield [t >> 3, t & 7]; } }
}

const hilbert = (z, x, y) => {                              // a tile's number in the file
  let id = (4 ** z - 1) / 3;
  for (let s = 2 ** (z - 1); s >= 1; s /= 2) { const rx = x & s ? 1 : 0, ry = y & s ? 1 : 0; id += s * s * ((3 * rx) ^ ry); if (!ry) { if (rx) { x = s - 1 - x; y = s - 1 - y; } [x, y] = [y, x]; } }
  return id;
};
function directory(b) {
  const r = new Reader(b), n = r.int(), l = Array.from({ length: n }, () => ({})); let id = 0;
  for (const e of l) e.id = id += r.int();
  for (const e of l) e.run = r.int();
  for (const e of l) e.size = r.int();
  l.forEach((e, i) => { const v = r.int(); e.at = v ? v - 1 : l[i - 1].at + l[i - 1].size; });
  return l;
}

let book = null;
/** The newest file's front page: only the last two months are kept there, so its name has to be asked for. */
async function openBook() {
  const list = await (await fetched(`${HOME}/?list-type=2&prefix=tiles/&delimiter=/`)).text(), url = `${HOME}/tiles/${[...list.matchAll(/<Prefix>tiles\/([\d.-]+)\/<\/Prefix>/g)].map((m) => m[1]).sort().pop()}/buildings.pmtiles`;
  const h = await bytes(url, 0, 16384), d = new DataView(h.buffer), num = (k) => Number(d.getBigUint64(k, true)), pack = h[97];
  const page = async (at, size) => directory(await unzip(at + size <= h.length ? h.subarray(at, at + size) : await bytes(url, at, size), pack)), leaves = new Map();
  return { url, root: await page(num(8), num(16)), leaf: num(40), data: num(56), zip: h[98], page: (e) => { if (!leaves.has(e.at)) leaves.set(e.at, page(num(40) + e.at, e.size)); return leaves.get(e.at); } };
}
async function tile(x, y) {
  book ||= openBook().catch((e) => { book = null; throw e; });
  const b = await book, id = hilbert(Z, x, y); let l = b.root;
  for (let deep = 0; deep < 4; deep++) {
    let lo = 0, hi = l.length - 1; while (lo < hi) { const m = (lo + hi + 1) >> 1; if (l[m].id <= id) lo = m; else hi = m - 1; }
    const e = l[lo]; if (!e || e.id > id) return null;
    if (e.run) return id < e.id + e.run ? unzip(await bytes(b.url, b.data + e.at, e.size), b.zip) : null;
    l = await b.page(e);
  }
  return null;
}

const WANT = new Set(["id", "building_id", "height", "min_height", "num_floors", "is_underground"]);
/** The buildings of one tile: [{id, of: the building a part belongs to, h, low, rings: [outline, holes...] in fractions of the world's map}]. */
export function parse(b, x, y) {
  const out = [], n = 2 ** Z;
  for (const top = new Reader(b), it = top.fields(); ;) {
    const { value: f, done } = it.next(); if (done) break;
    if (f[0] !== 3) { top.skip(f[1]); continue; }
    const layer = top.part(), feats = [], keys = [], vals = []; let extent = 4096, name = "";
    for (const [k, w] of layer.fields()) {
      if (k === 1) { const p = layer.part(); name = p.text(); } else if (k === 2) feats.push(layer.part()); else if (k === 3) keys.push(layer.part().text()); else if (k === 4) vals.push(layer.part()); else if (k === 5) extent = layer.int(); else layer.skip(w);
    }
    const value = (r) => { const q = new Reader(r.b, r.at, r.end), t = q.int(), k = t >> 3; return k === 1 ? q.part().text() : k === 2 ? q.d.getFloat32(q.at, true) : k === 3 ? q.d.getFloat64(q.at, true) : k === 6 ? ((v) => (v % 2 ? -(v + 1) / 2 : v / 2))(q.int()) : q.int(); };
    if (name !== "building" && name !== "building_part") continue;
    for (const r of feats) {
      const p = {}; let type = 0, shape = null;
      for (const [k, w] of r.fields()) {
        if (k === 2) { const t = r.part(); while (t.at < t.end) { const a = keys[t.int()], v = t.int(); if (WANT.has(a)) p[a] = value(vals[v]); } } else if (k === 3) type = r.int(); else if (k === 4) shape = r.part(); else r.skip(w);
      }
      if (type !== 3 || !shape || p.is_underground) continue;
      const rings = []; let cx = 0, cy = 0, ring = null;
      const step = () => { const v = shape.int(); return v % 2 ? -(v + 1) / 2 : v / 2; };
      while (shape.at < shape.end) {
        const c = shape.int(), op = c & 7;
        for (let i = 0; i < c >> 3; i++) { if (op === 7) { rings.push(ring); break; } cx += step(); cy += step(); if (op === 1) ring = []; ring.push([(x + cx / extent) / n, (y + cy / extent) / n]); }
      }
      let one = null; const h = p.height > 0 ? p.height : p.num_floors > 0 ? p.num_floors * FLOOR_M : null;
      for (const q of rings) {                              // outlines turn one way, holes the other
        if (!q || q.length < 3) continue;
        let a = 0; q.forEach((u, i) => { const v = q[(i + 1) % q.length]; a += (u[0] - q[0][0]) * (v[1] - q[0][1]) - (v[0] - q[0][0]) * (u[1] - q[0][1]); });
        if (a > 0) out.push(one = { id: p.id, of: name === "building" ? null : p.building_id, h, low: p.min_height > 0 ? p.min_height : 0, area: a / 2, rings: [q] }); else if (a < 0 && one) { one.rings.push(q); one.area += a / 2; }
      }
    }
  }
  return out;
}

const lonOf = (x) => x * 360 - 180, latOf = (y) => Math.atan(Math.sinh(Math.PI * (1 - 2 * y))) * 180 / Math.PI;
/** Every building once, its parts in place of its outline where they are mapped, in latitude and longitude. */
export function tidy(all) {
  const box = (q) => { let a = Infinity, b = Infinity, c = -Infinity, d = -Infinity; for (const [x, y] of q.rings[0]) { a = Math.min(a, x); b = Math.min(b, y); c = Math.max(c, x); d = Math.max(d, y); } return [a, b, c, d]; }, eps = 2 ** -Z / 2000;
  const seen = new Map();                                   // one on the edge of two tiles comes twice, each time cut off a little past the edge
  for (const q of all) {
    q.box = box(q); const l = seen.get(q.id) || []; if (!l.length) seen.set(q.id, l);
    const inside = (a, b) => a[0] >= b[0] - eps && a[1] >= b[1] - eps && a[2] <= b[2] + eps && a[3] <= b[3] + eps;
    if (l.some((o) => inside(q.box, o.box) && q.area <= o.area * 1.02)) continue;
    seen.set(q.id, [...l.filter((o) => !(inside(o.box, q.box) && o.area <= q.area * 1.02)), q]);
  }
  const parts = new Map(), list = [...seen.values()].flat();
  for (const q of list) if (q.of && q.h) parts.set(q.of, (parts.get(q.of) || 0) + q.area);
  const whole = new Map(); for (const q of list) if (!q.of) whole.set(q.id, (whole.get(q.id) || 0) + q.area);
  const out = [];
  for (const q of list) {
    const cut = parts.get(q.of || q.id) >= .6 * (whole.get(q.of || q.id) || 0);
    if (q.of ? !cut || !q.h : cut) continue;
    const lat = latOf(q.rings[0][0][1]), m2 = q.area * (40075017 * Math.cos(lat * Math.PI / 180)) ** 2, h = q.h || (m2 < 60 ? 3 : m2 < 400 ? 5 : 8);
    if (h > q.low) out.push({ h, low: q.low, guess: !q.h, m2, rings: q.rings.map((r) => r.map(([x, y]) => [latOf(y), lonOf(x)])) });
  }
  return out;
}

/** Buildings inside [west, south, east, north]: [{h: top and low: bottom in meters over the ground, guess: no height is known, m2, rings: [[[lat, lon], ...], holes...]}]. */
export async function load([w, s, e, n], told = () => {}) {
  const N = 2 ** Z, X = (lo) => Math.floor((lo + 180) / 360 * N), Y = (la) => Math.floor((1 - Math.asinh(Math.tan(la * Math.PI / 180)) / Math.PI) / 2 * N), jobs = [];
  for (let y = Y(n); y <= Y(s); y++) for (let x = X(w); x <= X(e); x++) jobs.push([x, y]);
  if (jobs.length > MOST) throw new Error("This map is too wide for buildings. Try one up to about 10 miles across.");
  const shelf = await globalThis.caches?.open(SHELF).catch(() => null), all = []; let done = 0;
  const get = async ([x, y]) => {
    const key = `https://buildings.invalid/${x}/${y}`, old = await shelf?.match(key);
    if (old && Date.now() - old.headers.get("X-Made") < KEEP) return new Uint8Array(await old.arrayBuffer());
    const b = (await tile(x, y).catch(() => tile(x, y))) || new Uint8Array(0);      // asked once more if it fails
    shelf?.put(key, new Response(b, { headers: { "X-Made": Date.now() } })).catch(() => {});
    return b;
  };
  try { await Promise.all(Array.from({ length: 6 }, async () => { for (let j; (j = jobs.pop());) { all.push(...parse(await get(j), ...j)); told(++done); } })); }
  catch (x) { console.error(x); throw new Error("The buildings couldn't be downloaded. Try again in a minute."); }
  return tidy(all).filter((q) => q.rings[0].some(([la, lo]) => la > s && la < n && lo > w && lo < e));
}
