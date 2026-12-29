// Finer scores for the part of a finished area that the map or the 3D view is zoomed in on. The app works them out on this
// computer (terrain_lab/sharpen.py) and keeps them with the area. Every square of the area's own grid is cut into 2 to 32 a side.
const SIDE = 8, LEVELS = [32, 16, 8, 4, 2], FINEST = 20, NONE = -128;       // small squares a side in a tile; meters between the closest ones
const RUN = .003, SOON = 30, WAIT = 60, KEEP = 16000;              // seconds for one direction from one spot with every core busy, how long a view should take, the longest it may, tiles in memory

/** Whether there is anything to sharpen on this area: its own spots may be as close together as is useful. */
export const possible = (d) => d.mode === "full" && !!d.cells && !!d.targets.length && d.spacing_m / 2 >= FINEST;

/** Between the four nearest of a grid's squares: at column x and row y, whole numbers in the middle of a square. get(x, y) -> number, null for no score. */
function between(get, x, y, nx, ny) {
  const a = Math.floor(x), b = Math.floor(y), u = x - a, t = y - b, cut = (v, n) => Math.min(n - 1, Math.max(0, v));
  let s = 0, k = 0;
  for (const [i, j, w] of [[a, b, (1 - u) * (1 - t)], [a + 1, b, u * (1 - t)], [a, b + 1, (1 - u) * t], [a + 1, b + 1, u * t]]) {
    if (!w) continue;
    const v = get(cut(i, nx), cut(j, ny));
    if (v === undefined) return undefined;
    if (v !== null) { s += w * v; k += w; }
  }
  return k >= .5 ? s / k : null;
}

/** Whether a place is inside the outline of what is in view: corners in order around it. */
const inside = (P, x, y) => { let on = false; for (let i = 0, j = P.length - 1; i < P.length; j = i++) if (P[i][1] > y !== P[j][1] > y && x < (P[j][0] - P[i][0]) * (y - P[i][1]) / (P[j][1] - P[i][1]) + P[i][0]) on = !on; return on; };
/** The smallest outline without dents around some places. */
function around(P) {
  const Q = [...P].sort((a, b) => a[0] - b[0] || a[1] - b[1]), turn = (o, a, b) => (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0]);
  const half = (L) => { const h = []; for (const p of L) { while (h.length > 1 && turn(h[h.length - 2], h[h.length - 1], p) <= 0) h.pop(); h.push(p); } h.pop(); return h; };
  return [...half(Q), ...half(Q.reverse())];
}

/**
 * o: {ask(level, tiles, soon) -> {left, tiles: [[i, j, base64]]}, target() -> the number of the target shown, or -1 for the average, cells() -> the area's
 *  own scores toward it, show(patch), say({step: meters, share: 0 to 1}, or null when too much is in view)}.
 * patch: {bounds: [west, south, east, north], nx, ny, cells: tenths of a dB, null for no score; where the finer ones aren't known yet they are what
 *  the area's own scores blend to, covers(x, y): whether it lies over the area's own square, at(lat, lon)}.
 */
export function sharpen(d, o) {
  const [W, S, E, N] = d.bounds, known = new Map(), T = d.targets.length;
  const spots = (seconds) => Math.min(60000, Math.max(1500, seconds * d.cores / (d.work.paths / d.points) / RUN));
  let view = null, turn = 0, last = "", due = 0;
  const name = (level, i, j) => (j * 1e6 + i) * 100 + level, tile = (level, i, j) => known.get(name(level, i, j));
  const score = (t, q) => {
    const k = o.target(), n = SIDE * SIDE;
    if (t[q] === NONE) return null;
    if (k >= 0) return t[k * n + q];
    let s = 0; for (let i = 0; i < T; i++) s += t[i * n + q];
    return s / T;
  };
  const own = (level) => (x, y) => { const t = tile(level, Math.floor(x / SIDE), Math.floor(y / SIDE)); return t && score(t, y % SIDE * SIDE + x % SIDE); };
  /** A small square's score: its own, else between the wider ones around it. */
  const value = (level, x, y, cells) => {
    const v = own(level)(x, y);
    if (v !== undefined) return v;
    for (let g = level / 2; g >= 2; g /= 2) {
      const k = g / level, w = between(own(g), (x + .5) * k - .5, (y + .5) * k - .5, d.nx * g, d.ny * g);
      if (w !== undefined) return w;
    }
    return between((i, j) => cells[j * d.nx + i], (x + .5) / level - .5, (y + .5) / level - .5, d.nx, d.ny);
  };
  const paint = () => {
    clearTimeout(due); due = 0;
    if (!view) return;
    const { level: L, x0, y0, x1, y1 } = view, nx = x1 - x0, ny = y1 - y0, own = o.cells(), cells = new Array(nx * ny);
    for (let q = 0; q < nx * ny; q++) cells[q] = value(L, x0 + q % nx, y0 + Math.floor(q / nx), own);
    const lon = (x) => W + x / (d.nx * L) * (E - W), lat = (y) => N - y / (d.ny * L) * (N - S);
    const get = (x, y) => (x >= 0 && y >= 0 && x < nx && y < ny ? cells[y * nx + x] : undefined);
    o.show({ bounds: [lon(x0), lat(y1), lon(x1), lat(y0)], nx, ny, cells, covers: (x, y) => x * L >= x0 && y * L >= y0 && x * L < x1 && y * L < y1,
      at: (la, lo) => get(Math.floor((lo - W) / (E - W) * d.nx * L) - x0, Math.floor((N - la) / (N - S) * d.ny * L) - y0) });
  };
  const work = async (mine, level, tiles, first = false) => {
    let todo = tiles.filter(([i, j]) => !tile(level, i, j)), pause = 250;
    const tell = () => o.say({ step: d.spacing_m / level, share: Math.min(first ? .99 : 1, 1 - todo.length / tiles.length), first });
    tell(); paint();
    while (todo.length) {
      const r = await o.ask(level, todo);
      if (mine !== turn) return;
      for (const [i, j, b] of r.tiles) known.set(name(level, i, j), Int8Array.from(atob(b), (c) => c.charCodeAt(0)));
      if (r.tiles.length) todo = todo.filter(([i, j]) => !tile(level, i, j));
      tell(); if (r.tiles.length) { if (todo.length) due ||= setTimeout(paint, 400); else paint(); }
      if (todo.length) await new Promise((f) => setTimeout(f, pause = Math.min(900, pause * 1.2)));
      if (mine !== turn) return;
    }
  };
  const rest = () => { turn++; last = ""; };
  return {
    draw: paint, rest,
    /** The view may be zoomed in soon. */
    soon() { o.ask(2, [], true).catch(() => {}); },
    /** What is in view now: [west, south, east, north], the place in the middle, [longitude, latitude], and in 3D the places seen: the view isn't square to the map there. */
    look(box, mid, seen) {
      const cut = (v) => Math.min(1, Math.max(0, v)), fx = (lo) => (lo - W) / (E - W), fy = (la) => (N - la) / (N - S), [x0, x1, y0, y1] = [fx(box[0]), fx(box[2]), fy(box[3]), fy(box[1])].map(cut);
      const now = [x0, y0, x1, y1, fx(mid[0]), fy(mid[1])].map((v) => v.toFixed(4)).join();
      if (now === last) return;
      const working = turn; rest(); last = now;
      const P = seen && around(seen.map(([lo, la]) => [fx(lo), fy(la)]));
      /** The tiles in view at a level, the nearest to the middle first. */
      const within = (L) => {
        const w = SIDE / (d.nx * L), h = SIDE / (d.ny * L), i0 = Math.floor(x0 / w), j0 = Math.floor(y0 / h), i1 = Math.ceil(x1 / w), j1 = Math.ceil(y1 / h), out = [];
        if ((i1 - i0) * (j1 - j0) > 40000) return null;
        for (let j = j0; j < Math.min(j1, Math.ceil(1 / h)); j++) for (let i = i0; i < Math.min(i1, Math.ceil(1 / w)); i++) {
          if (d.parts && !d.parts.some(([a, b, c, e]) => fx(a) < (i + 1) * w && fx(c) > i * w && fy(e) < (j + 1) * h && fy(b) > j * h)) continue;
          if (P && ![[.5, .5], [0, 0], [1, 0], [0, 1], [1, 1]].some(([a, b]) => inside(P, (i + a) * w, (j + b) * h)) && !P.some(([x, y]) => Math.floor(x / w) === i && Math.floor(y / h) === j)) continue;
          out.push([i, j, Math.hypot(((i + .5) * w - fx(mid[0])) * d.nx, ((j + .5) * h - fy(mid[1])) * d.ny)]);
        }
        return out.sort((a, b) => a[2] - b[2]).map(([i, j]) => [i, j]);
      };
      const most = (s) => Math.floor(spots(s) / SIDE / SIDE), fine = LEVELS.filter((l) => d.spacing_m / l >= FINEST);
      let L, tiles = null;
      for (L of fine) { tiles = within(L); if (tiles && tiles.length <= most(SOON)) break; }
      if (!tiles?.length || tiles.length > 4 * most(WAIT)) { o.say(null); if (working) o.ask(2, []).catch(() => {}); return; }
      tiles = tiles.slice(0, most(WAIT));                    // the land far off in a wide view stays as it is
      if (known.size > KEEP) known.clear();
      const cover = (L, tiles) => {
        const I = tiles.map((t) => t[0]), J = tiles.map((t) => t[1]), ends = (v, n) => [Math.max(0, Math.floor(Math.min(...v) * SIDE / L) - 1) * L, Math.min(n, Math.ceil((Math.max(...v) + 1) * SIDE / L) + 1) * L];
        const [a0, a1] = ends(I, d.nx), [b0, b1] = ends(J, d.ny);
        view = { level: L, x0: a0, y0: b0, x1: a1, y1: b1 };   // with one of the area's own squares around it, so that no edge shows
      };
      /** All of the view on wider squares first, which takes a sixteenth of the time, then the finest. */
      const both = async (mine) => {
        const wide = L >= 8 ? L / 4 : L / 2, q = wide >= 2 && tiles.some(([i, j]) => !tile(L, i, j)) ? within(wide)?.slice(0, tiles.length) : null;
        if (q?.length) { cover(wide, q); await work(mine, wide, q, true); if (mine !== turn) return; }
        cover(L, tiles); await work(mine, L, tiles);
      };
      both(turn).catch((e) => { if (last === now) o.say({ error: e.message }); });
    },
  };
}
