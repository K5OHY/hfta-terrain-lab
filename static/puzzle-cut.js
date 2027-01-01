// Cuts a square of land into a puzzle for a 3D printer: jigsaw pieces, or flat layers that stack. Everything is in millimeters, north up (y).
// No page needed here: puzzle-worker.js runs it beside the page, and test_puzzle.py in Node.js. `M` is the Manifold library, already set up.

export const FLOOR = 4, STEP = .2;                         // solid ground under the lowest point; the printer's layer, which colors change on
const SEAT = .6, SEAT_GAP = .12, INK = .4;                 // how deep a stacked layer sits in the one below, its play there, and how deep numbers go
const THIN = .6, SMALL = 25;                               // layers: tips narrower than twice this are rounded off, and islands under this many square mm left out

/** Random numbers from 0 to 1 that are the same for the same puzzle number and edge, so a puzzle can be cut again. */
function dice(...key) {
  let s = 2166136261;
  for (const k of key) { s = Math.imul(s ^ k, 16777619); s ^= s >>> 13; }
  return () => { s = (s + 0x6d2b79f5) | 0; let t = Math.imul(s ^ (s >>> 15), 1 | s); t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t; return ((t ^ (t >>> 14)) >>> 0) / 4294967296; };
}

/** Rows and columns for about `count` pieces of a square: as square as they come. */
export function grid(count) {
  let best = null;
  for (let r = 2; r <= 16; r++) for (let c = r; c <= Math.min(16, Math.ceil(r * 1.5)); c++) {
    const off = Math.abs(r * c - count) + (c - r) * .4;
    if (!best || off < best.off) best = { rows: r, cols: c, off };
  }
  return best;
}

const TAB = [[.36, .02], [.415, .06], [.375, .13], [.36, .2], [.41, .265], [.5, .29], [.59, .265], [.64, .2], [.625, .13], [.585, .06], [.64, .02]];
/** One edge from a to b with its tab, without b itself. Both neighbors use the same one. */
function edge(a, b, roll) {
  const dx = b[0] - a[0], dy = b[1] - a[1], way = roll() < .5 ? -1 : 1, slide = (roll() - .5) * .14, fat = .92 + roll() * .16, lean = (roll() - .5) * .06;
  const p = TAB.map(([x, y]) => [.5 + (x - .5) * fat + slide + lean * y / .29, y * fat]), out = [a], at = (x, y) => out.push([a[0] + dx * x - dy * y * way, a[1] + dy * x + dx * y * way]);
  for (let i = 0; i < p.length - 1; i++) {                 // a smooth line through the points
    const q = p[Math.max(0, i - 1)], r = p[i], s = p[i + 1], t = p[Math.min(p.length - 1, i + 2)];
    for (let k = 0; k < 5; k++) { const u = k / 5, f = (n) => .5 * (2 * r[n] + (s[n] - q[n]) * u + (2 * q[n] - 5 * r[n] + 4 * s[n] - t[n]) * u * u + (3 * r[n] - q[n] - 3 * s[n] + t[n]) * u ** 3); at(f(0), f(1)); }
  }
  at(...p[p.length - 1]);
  return out;
}

/** The outlines of a jigsaw's pieces, from the north-west, row by row: {row, col, ring}. */
export function jigsaw(size, rows, cols, seed) {
  const w = size / cols, h = size / rows, P = (r, c) => [c * w, size - r * h], back = (l, end) => [end, ...l.slice(1).reverse()];
  const across = (r, c) => (r === 0 || r === rows ? [P(r, c)] : edge(P(r, c), P(r, c + 1), dice(seed, 1, r, c)));      // west to east
  const down = (r, c) => (c === 0 || c === cols ? [P(r, c)] : edge(P(r, c), P(r + 1, c), dice(seed, 2, r, c)));        // north to south
  const out = [];
  for (let r = 0; r < rows; r++) for (let c = 0; c < cols; c++) {                                                      // counterclockwise: west side, south, east, north
    out.push({ row: r, col: c, ring: [...down(r, c), ...across(r + 1, c), ...back(down(r, c + 1), P(r + 1, c + 1)), ...back(across(r, c), P(r, c + 1))] });
  }
  return out;
}

/** A closed block of the land under the cells i0..i1, j0..j1 (j from the north). land: {n: cells a side, size, z: (n + 1)^2 heights in mm}. */
function block(M, land, i0, i1, j0, j1) {
  const { n, size, z } = land, w = i1 - i0 + 1, h = j1 - j0 + 1, v = new Float32Array(w * h * 6), f = new Uint32Array(((w - 1) * (h - 1) * 4 + (w + h - 2) * 4) * 3);
  let k = 0;
  for (let j = 0; j < h; j++) for (let i = 0; i < w; i++, k += 3) {
    const x = (i + i0) / n * size, y = (1 - (j + j0) / n) * size;
    v.set([x, y, z[(j + j0) * (n + 1) + i + i0]], k); v.set([x, y, 0], k + w * h * 3);
  }
  k = 0;
  const low = w * h, tri = (a, b, c) => { f[k++] = a; f[k++] = b; f[k++] = c; }, wall = (p, q) => { tri(q, p, p + low); tri(q, p + low, q + low); };
  for (let j = 0; j < h - 1; j++) for (let i = 0; i < w - 1; i++) { const a = j * w + i, c = a + w; tri(a, c, c + 1); tri(a, c + 1, a + 1); tri(a + low, c + 1 + low, c + low); tri(a + low, a + 1 + low, c + 1 + low); }
  for (let j = 0; j < h - 1; j++) { wall(j * w, (j + 1) * w); wall((j + 2) * w - 1, (j + 1) * w - 1); }
  for (let i = 0; i < w - 1; i++) { wall((h - 1) * w + i, (h - 1) * w + i + 1); wall(i + 1, i); }
  return new M.Manifold(new M.Mesh({ numProp: 3, vertProperties: v, triVerts: f }));
}

const SEVEN = ["abcdef", "bc", "abged", "abgcd", "fgbc", "afgcd", "afgedc", "abc", "abcdefg", "abcdfg"];
/** A number to press into the underside, as seen from below, `high` mm tall around (x, y) with the line under it. Its top points north, and the line tells a 6 from a 9. */
function digits(M, text, x, y, tall) {
  const high = tall * .76, w = high * .5, t = high * .16, gap = w + t * 1.6, all = [], put = (cx, cy, a, b) => all.push(M.CrossSection.square([a, b], true).translate([cx, cy]));
  y += tall * .12; put(x, y - high / 2 - t * 1.5, w + (String(text).length - 1) * gap, t);
  [...String(text)].forEach((d, i, list) => {
    const mid = x - (i - (list.length - 1) / 2) * gap, r = w / 2 - t / 2, u = high / 2 - t / 2;                          // mirrored: the first digit lies to the east
    for (const s of SEVEN[d]) {
      if (s === "a") put(mid, y + u, w, t); if (s === "g") put(mid, y, w, t); if (s === "d") put(mid, y - u, w, t);
      if (s === "b") put(mid - r, y + u / 2, t, high / 2); if (s === "c") put(mid - r, y - u / 2, t, high / 2);
      if (s === "f") put(mid + r, y + u / 2, t, high / 2); if (s === "e") put(mid + r, y - u / 2, t, high / 2);
    }
  });
  return M.CrossSection.union(all);
}

const area = (r) => r.reduce((s, p, i) => { const q = r[(i + 1) % r.length]; return s + p[0] * q[1] - q[0] * p[1]; }, 0) / 2;
/** A place well inside a shape for its number: the middle of its widest stretch along a few lines across it. */
function roomy(shape, high) {
  const b = shape.bounds(); let best = [(b.min[0] + b.max[0]) / 2, (b.min[1] + b.max[1]) / 2, 0]; const rings = shape.toPolygons();
  for (let k = 1; k < 12; k++) {
    const y = b.min[1] + (b.max[1] - b.min[1]) * k / 12, cuts = (yy) => { const x = []; for (const r of rings) r.forEach((p, i) => { const q = r[(i + 1) % r.length]; if ((p[1] > yy) !== (q[1] > yy)) x.push(p[0] + (yy - p[1]) / (q[1] - p[1]) * (q[0] - p[0])); }); x.sort((c, d) => c - d); return x; };
    const up = cuts(y + high / 2), dn = cuts(y - high / 2), at = cuts(y);
    for (let i = 0; i + 1 < at.length; i += 2) for (let u = 0; u + 1 < up.length; u += 2) for (let d = 0; d + 1 < dn.length; d += 2) {
      const lo = Math.max(at[i], up[u], dn[d]), hi = Math.min(at[i + 1], up[u + 1], dn[d + 1]);
      if (hi - lo > best[2]) best = [(lo + hi) / 2, y, hi - lo];
    }
  }
  return best;
}
/** Presses `text` into the underside at height z, if it fits. */
function stamp(M, solid, shape, text, z = 0) {
  for (const high of [11, 9, 7, 5]) {
    const [x, y, wide] = roomy(shape, high);
    if (wide < high * .76 * (.5 + .756 * (String(text).length - 1)) + 2) continue;
    return solid.subtract(digits(M, text, x, y, high).extrude(INK + 1).translate([0, 0, z - 1]));
  }
  return solid;
}

/** What the page and the files need of a solid: its corners and triangles, and what it weighs. */
function plain(solid) {
  const m = solid.getMesh(), P = m.numProp, V = m.vertProperties, v = P === 3 ? V.slice() : new Float32Array(V.length / P * 3);
  if (P !== 3) for (let i = 0, k = 0; i < V.length; i += P) { v[k++] = V[i]; v[k++] = V[i + 1]; v[k++] = V[i + 2]; }
  return { v, f: m.triVerts.slice() };
}
/** About how much plastic it takes, in cubic mm: two walls, skins above and below, and 15% inside. */
const plastic = (solid) => { const v = solid.volume(), skin = Math.min(v, solid.surfaceArea() * .8); return skin + (v - skin) * .15; };

/** Heights where the color changes, on the printer's layers: `colors` equal shares of the hills. */
export function bands(top, colors) {
  return Array.from({ length: colors - 1 }, (_, i) => Math.round((FLOOR + (top - FLOOR) * (i + 1) / colors) / STEP) * STEP);
}

/** A block with a shaped top: a building's roof, standing at `low`. */
function lump(M, { nx, ny, x0, y0, x1, y1, z }, low) {
  const n = nx * ny, v = new Float32Array(n * 6), f = []; let k = 0;
  for (let j = 0; j < ny; j++) for (let i = 0; i < nx; i++, k += 3) { const x = x0 + (x1 - x0) * i / (nx - 1), y = y1 - (y1 - y0) * j / (ny - 1); v.set([x, y, z[j * nx + i]], k); v.set([x, y, low], k + n * 3); }
  const wall = (p, q) => f.push(q, p, p + n, q, p + n, q + n);
  for (let j = 0; j < ny - 1; j++) for (let i = 0; i < nx - 1; i++) { const a = j * nx + i, c = a + nx; f.push(a, c, c + 1, a, c + 1, a + 1, a + n, c + 1 + n, c + n, a + n, a + 1 + n, c + 1 + n); }
  for (let j = 0; j < ny - 1; j++) { wall(j * nx, (j + 1) * nx); wall((j + 2) * nx - 1, (j + 1) * nx - 1); }
  for (let i = 0; i < nx - 1; i++) { wall((ny - 1) * nx + i, (ny - 1) * nx + i + 1); wall(i + 1, i); }
  return new M.Manifold(new M.Mesh({ numProp: 3, vertProperties: v, triVerts: new Uint32Array(f) }));
}

/** Buildings over a piece's ground as one solid. list: land.houses, [{rings, box: [x0, y0, x1, y1], low, top, roof: {nx, ny, x0, y0, x1, y1, z} with heights from the north-west, if it isn't flat}], sunk a little into the land. Outlines go counterclockwise and holes clockwise. */
function town(M, list, { min, max }) {
  const post = (q, more = 0) => new M.CrossSection(q.rings.map((r, i) => ((area(r) > 0) === !i ? r : [...r].reverse()))).extrude(q.top - q.low + more).translate([0, 0, q.low]);
  const mine = list.filter((q) => q.box[0] < max[0] && q.box[2] > min[0] && q.box[1] < max[1] && q.box[3] > min[1]);
  return mine.length ? M.Manifold.union(mine.map((q) => (q.roof ? post(q, 1).intersect(lump(M, q.roof, q.low)) : post(q)))) : null;
}

/** Jigsaw pieces of the land, or all of it as one with 1 row and column. Buildings, if land has any, get the last color. o: {rows, cols, seed, gap, numbers, colors, share: [i, of] to cut only every so many}. Calls got(piece) for each: {name, row, col, x, y: its middle, box, parts: [{v, f, color}], use: mm3 of plastic}. */
export function cutJigsaw(M, land, o, got) {
  const all = jigsaw(land.size, o.rows, o.cols, o.seed), houses = land.houses || [], cut = bands(land.top, houses.length ? Math.max(1, o.colors - 1) : o.colors), roof = houses.reduce((s, q) => Math.max(s, q.top), land.top) + 5;
  all.forEach((p, no) => {
    if (o.share && no % o.share[1] !== o.share[0]) return;
    const shape = new M.CrossSection([p.ring]).offset(-o.gap / 2, "Round"), b = shape.bounds(), n = land.n, c = n / land.size, fit = (x) => Math.max(0, Math.min(n, x));
    const mine = block(M, land, fit(Math.floor(b.min[0] * c) - 1), fit(Math.ceil(b.max[0] * c) + 1), fit(Math.floor((land.size - b.max[1]) * c) - 1), fit(Math.ceil((land.size - b.min[1]) * c) + 1));
    const post = shape.extrude(roof), city = town(M, houses, b)?.intersect(post), single = all.length === 1; let solid = mine.intersect(post);
    const over = city && o.colors > 1 ? city.subtract(solid) : null; if (city && !over) solid = solid.add(city);
    if (o.numbers) solid = stamp(M, solid, shape, no + 1);
    const use = plastic(over ? solid.add(over) : solid), bounds = solid.boundingBox(), parts = []; let left = solid;
    for (let i = 0; i < cut.length; i++) { const [up, dn] = left.splitByPlane([0, 0, 1], cut[i]); if (dn.numTri()) parts.push({ ...plain(dn), color: i }); left = up; }
    if (left.numTri()) parts.push({ ...plain(left), color: cut.length });
    if (over?.numTri()) { parts.push({ ...plain(over), color: o.colors - 1 }); bounds.max = bounds.max.map((x, i) => Math.max(x, over.boundingBox().max[i])); }
    got({ name: single ? "Land" : `Piece ${no + 1}`, no: no + 1, row: p.row, col: p.col, x: (p.col + .5) * land.size / o.cols, y: land.size - (p.row + .5) * land.size / o.rows, z: 0, box: [bounds.min, bounds.max], parts, use }, no + 1, all.length);
  });
}

/** Flat layers with edges that follow the land. o: {layers, thick, numbers, colors}. Same pieces as above, with `layer`, z: where it lies in the stack. */
export function cutLayers(M, land, o, got) {
  const { size, n } = land, low = land.low, high = land.top, square = M.CrossSection.square([size, size]), whole = block(M, land, 0, n, 0, n), sheets = [[square]];
  for (let i = 1; i < o.layers; i++) {
    let s = whole.slice(low + (high - low) * i / o.layers).offset(-THIN, "Round").offset(THIN, "Round").simplify(.03);
    s = s.intersect(M.CrossSection.union(sheets[i - 1]));  // never past the one below
    sheets.push(s.decompose().filter((p) => p.area() > SMALL));
  }
  while (sheets.length > 1 && !sheets[sheets.length - 1].length) sheets.pop();
  const total = sheets.reduce((s, l) => s + l.length, 0); let no = 0;
  sheets.forEach((sheet, i) => {
    const above = sheets[i + 1]?.length ? M.CrossSection.union(sheets[i + 1]).offset(SEAT_GAP, "Round") : null, z = i * o.thick, foot = i ? SEAT : 0;
    for (const shape of sheet) {
      let solid = shape.extrude(o.thick + foot);           // lies with its underside at 0, as it's printed
      if (above) solid = solid.subtract(above.extrude(9).translate([0, 0, o.thick + foot - SEAT]));
      if (o.numbers) solid = stamp(M, solid, shape, i + 1);
      solid = M.Manifold.union(solid.decompose().filter((s) => s.volume() > 5));
      const b = solid.boundingBox();
      no++;
      got({ name: `Layer ${i + 1}${sheet.length > 1 ? `, part ${sheet.indexOf(shape) + 1}` : ""}`, no, layer: i, x: (b.min[0] + b.max[0]) / 2, y: (b.min[1] + b.max[1]) / 2, z: z - foot, box: [b.min, b.max], parts: [{ ...plain(solid), color: Math.min(o.colors - 1, Math.floor(i * o.colors / sheets.length)) }], use: plastic(solid) }, no, total);
    }
  });
}

/** A tray for the jigsaw, with the pieces' outlines on its floor if `lines`. */
export function tray(M, size, o, lines) {
  const rim = 4, play = .5, floor = 2, high = 5, side = size + 2 * (rim + play), box = (a, h) => M.Manifold.cube([a, a, h]).translate([(size - a) / 2, (size - a) / 2, 0]);
  let t = box(side, high).subtract(box(size + 2 * play, high).translate([0, 0, floor]));
  if (lines) {
    const inner = M.CrossSection.union(jigsaw(size, o.rows, o.cols, o.seed).map((p) => new M.CrossSection([p.ring]).offset(-.35, "Round")));
    t = t.subtract(M.CrossSection.square([size, size]).subtract(inner).extrude(1).translate([0, 0, floor - .4]));
  }
  return { name: "Tray", tray: true, no: 0, x: size / 2, y: size / 2, z: -floor, box: [t.boundingBox().min, t.boundingBox().max], parts: [{ ...plain(t), color: 0 }], use: plastic(t) };
}

/** Lays pieces out on plates of a printer with a bed this wide: a list of plates, each [{piece, dx, dy}]. Pieces of different colors go on different plates if `apart`. */
export function plates(pieces, bed, apart) {
  const room = bed - 16, space = 4, out = [], key = (p) => (apart ? p.parts[0].color : 0);
  const list = pieces.map((p) => ({ p, w: p.box[1][0] - p.box[0][0], h: p.box[1][1] - p.box[0][1] })).sort((a, b) => key(a.p) - key(b.p) || b.h - a.h || b.w - a.w);
  for (const q of list) {
    let spot = null;
    for (const plate of out) {
      if (plate.key !== key(q.p)) continue;
      for (const s of plate.shelves) if (s.x + q.w <= room && q.h <= s.h) { spot = [plate, s]; break; }
      if (!spot && plate.y + q.h <= room && q.w <= room) { const s = { x: 0, y: plate.y, h: q.h }; plate.shelves.push(s); plate.y += q.h + space; spot = [plate, s]; }
      if (spot) break;
    }
    if (!spot) { const s = { x: 0, y: 0, h: q.h }, plate = { key: key(q.p), shelves: [s], y: q.h + space, list: [] }; out.push(plate); spot = [plate, s]; }
    const [plate, s] = spot;
    plate.list.push({ piece: q.p, dx: s.x - q.p.box[0][0], dy: s.y - q.p.box[0][1] }); s.x += q.w + space; plate.wide = Math.max(plate.wide || 0, s.x - space);
  }
  return out.map((plate) => { const x = (bed - plate.wide) / 2, y = (bed - (plate.y - space)) / 2; return plate.list.map((q) => ({ ...q, dx: q.dx + x, dy: q.dy + y })); });
}

/** One plate as the bytes of an STL file: a single color. */
export function stl(plate, title) {
  const count = plate.reduce((s, q) => s + q.piece.parts.reduce((t, p) => t + p.f.length / 3, 0), 0), bytes = new ArrayBuffer(84 + 50 * count), d = new DataView(bytes);
  new Uint8Array(bytes).set(new TextEncoder().encode(title.replace(/[^ -~]/g, "")).subarray(0, 80)); d.setUint32(80, count, true);
  let at = 84;
  for (const q of plate) for (const { v, f } of q.piece.parts) for (let i = 0; i < f.length; i += 3) {
    const [a, b, c] = [f[i] * 3, f[i + 1] * 3, f[i + 2] * 3], ux = v[b] - v[a], uy = v[b + 1] - v[a + 1], uz = v[b + 2] - v[a + 2], wx = v[c] - v[a], wy = v[c + 1] - v[a + 1], wz = v[c + 2] - v[a + 2];
    const x = uy * wz - uz * wy, y = uz * wx - ux * wz, z = ux * wy - uy * wx, l = Math.hypot(x, y, z) || 1;
    for (const k of [x / l, y / l, z / l]) { d.setFloat32(at, k, true); at += 4; }
    for (const p of [a, b, c]) { d.setFloat32(at, v[p] + q.dx, true); d.setFloat32(at + 4, v[p + 1] + q.dy, true); d.setFloat32(at + 8, v[p + 2], true); at += 12; }
    at += 2;
  }
  return bytes;
}

const CRC = (() => { const t = new Uint32Array(256); for (let i = 0; i < 256; i++) { let c = i; for (let k = 0; k < 8; k++) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1; t[i] = c >>> 0; } return t; })();
async function zip(files) {
  const out = [], list = []; let at = 0;
  for (const [name, text] of files) {
    const raw = new TextEncoder().encode(text), nm = new TextEncoder().encode(name); let crc = ~0; for (const b of raw) crc = CRC[(crc ^ b) & 255] ^ (crc >>> 8); crc = ~crc >>> 0;
    const data = new Uint8Array(await new Response(new Blob([raw]).stream().pipeThrough(new CompressionStream("deflate-raw"))).arrayBuffer());
    const head = (sig, end) => { const h = new DataView(new ArrayBuffer(end)), o = end === 46 ? 2 : 0; h.setUint32(0, sig, true); if (o) h.setUint16(4, 20, true); h.setUint16(4 + o, 20, true); h.setUint16(8 + o, 8, true); h.setUint16(12 + o, 0x21, true); h.setUint32(14 + o, crc, true); h.setUint32(18 + o, data.length, true); h.setUint32(22 + o, raw.length, true); h.setUint16(26 + o, nm.length, true); return h; };
    const c = head(0x02014b50, 46); c.setUint32(42, at, true); list.push(c, nm);
    out.push(head(0x04034b50, 30), nm, data); at += 30 + nm.length + data.length;
  }
  const size = list.reduce((s, x) => s + x.byteLength, 0), e = new DataView(new ArrayBuffer(22));
  e.setUint32(0, 0x06054b50, true); e.setUint16(8, files.length, true); e.setUint16(10, files.length, true); e.setUint32(12, size, true); e.setUint32(16, at, true);
  return new Uint8Array(await new Blob([...out, ...list, e]).arrayBuffer());
}

/** One plate as a 3MF for Bambu Studio and OrcaSlicer: every piece an object of its own, its parts set to the filaments 1 to 4 and named after them.
 *  It must not say it's from Bambu Studio or carry project_settings.config: they then open it as a whole project, and every setting that isn't in it, such as the printer, nozzle and layer height, is reset to a default instead of left as it was. */
export async function threemf(plate, title, colors) {
  const esc = (s) => s.replace(/[<>&"]/g, (c) => `&#${c.charCodeAt(0)};`), objects = [], items = [], set = []; let id = 0;
  for (const { piece, dx, dy } of plate) {
    const mine = piece.parts.map((p) => {
      const v = [], f = []; id++;
      for (let i = 0; i < p.v.length; i += 3) v.push(`<vertex x="${+p.v[i].toFixed(4)}" y="${+p.v[i + 1].toFixed(4)}" z="${+p.v[i + 2].toFixed(4)}"/>`);
      for (let i = 0; i < p.f.length; i += 3) f.push(`<triangle v1="${p.f[i]}" v2="${p.f[i + 1]}" v3="${p.f[i + 2]}"/>`);
      objects.push(`<object id="${id}" type="model"><mesh><vertices>${v.join("")}</vertices><triangles>${f.join("")}</triangles></mesh></object>`);
      return [id, p.color + 1];
    });
    const no = ++id, name = `<metadata key="name" value="${esc(piece.name)}"/>`;
    objects.push(`<object id="${no}" type="model" name="${esc(piece.name)}"><components>${mine.map(([k]) => `<component objectid="${k}"/>`).join("")}</components></object>`);
    items.push(`<item objectid="${no}" transform="1 0 0 0 1 0 0 0 1 ${dx.toFixed(3)} ${dy.toFixed(3)} 0" printable="1"/>`);
    set.push(`<object id="${no}">${name}<metadata key="extruder" value="${mine[0][1]}"/>${mine.map(([k, c]) => `<part id="${k}" subtype="normal_part"><metadata key="name" value="${esc(`${piece.name}, color ${c} ${colors[c - 1] || ""}`.trim())}"/><metadata key="extruder" value="${c}"/></part>`).join("")}</object>`);
  }
  const xml = '<?xml version="1.0" encoding="UTF-8"?>\n';
  return zip([
    ["[Content_Types].xml", xml + '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/><Default Extension="config" ContentType="text/xml"/></Types>'],
    ["_rels/.rels", xml + '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Target="/3D/3dmodel.model" Id="rel-1" Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/></Relationships>'],
    ["3D/3dmodel.model", `${xml}<model unit="millimeter" xml:lang="en-US" xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02"><metadata name="Application">K5OHY HF Terrain Lab</metadata><metadata name="Title">${esc(title)}</metadata><metadata name="Designer">K5OHY HF Terrain Lab</metadata><resources>${objects.join("\n")}</resources><build>${items.join("")}</build></model>`],
    ["Metadata/model_settings.config", `${xml}<config>${set.join("\n")}</config>`],
  ]);
}
