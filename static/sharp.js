// Finer scores for the part of a finished area that the map or the 3D view is zoomed in on. The app works them out on this
// computer (terrain_lab/sharpen.py) and keeps them with the area. Every square of the area's own grid is cut into 2, 4 or 8 a side.
const SIDE = 16, LEVELS = [8, 4, 2], FINEST = 20, NONE = -128;      // small squares a side in a tile; meters between the closest ones
const RUN = .004, WAIT = 120, KEEP = 4000;                          // seconds for one direction from one spot, the longest a view may take, tiles in memory

/** Whether there is anything to sharpen on this area: its own spots may be as close together as is useful. */
export const possible = (d) => d.mode === "full" && !!d.cells && !!d.targets.length && d.spacing_m / 2 >= FINEST;

/**
 * o: {ask(level, tiles) -> {left, tiles: [[i, j, base64]]}, target() -> the number of the target shown, or -1 for the average,
 *  show(patch), say({step: meters, share: 0 to 1}, or null when too much is in view)}.
 * patch: {bounds: [west, south, east, north], nx, ny, cells: tenths of a dB, null for no score, undefined where it isn't known yet,
 *  covers(x, y): whether the area's own square is replaced, at(lat, lon)}.
 */
export function sharpen(d, o) {
  const [W, S, E, N] = d.bounds, known = new Map(), T = d.targets.length;
  const most = Math.min(60000, Math.max(1500, WAIT * d.cores / (d.work.paths / d.points) / RUN));
  let view = null, turn = 0, last = "";
  const tile = (level, i, j) => known.get(`${level},${i},${j}`);
  const score = (t, q) => {
    const k = o.target(), n = SIDE * SIDE;
    if (t[q] === NONE) return null;
    if (k >= 0) return t[k * n + q];
    let s = 0; for (let i = 0; i < T; i++) s += t[i * n + q];
    return s / T;
  };
  /** A small square's score: its own, else that of the wider one around it. */
  const value = (level, x, y) => {
    for (let g = level; g >= 2; g /= 2) {
      const a = Math.floor(x * g / level), b = Math.floor(y * g / level), t = tile(g, Math.floor(a / SIDE), Math.floor(b / SIDE));
      if (t) return score(t, b % SIDE * SIDE + a % SIDE);
    }
    return undefined;
  };
  const draw = () => {
    if (!view) return;
    const { level: L, i0, j0, i1, j1 } = view, x0 = i0 * SIDE, y0 = j0 * SIDE, nx = Math.min(d.nx * L, (i1 + 1) * SIDE) - x0, ny = Math.min(d.ny * L, (j1 + 1) * SIDE) - y0;
    const cells = Array.from({ length: nx * ny }, (_, q) => value(L, x0 + q % nx, y0 + Math.floor(q / nx)));
    const lon = (x) => W + x / (d.nx * L) * (E - W), lat = (y) => N - y / (d.ny * L) * (N - S);
    const get = (x, y) => (x >= 0 && y >= 0 && x < nx && y < ny ? cells[y * nx + x] : undefined);
    o.show({ bounds: [lon(x0), lat(y0 + ny), lon(x0 + nx), lat(y0)], nx, ny, cells, covers: (x, y) => get(x * L - x0, y * L - y0) !== undefined,
      at: (la, lo) => get(Math.floor((lo - W) / (E - W) * d.nx * L) - x0, Math.floor((N - la) / (N - S) * d.ny * L) - y0) });
  };
  const work = async (mine, level, tiles) => {
    let todo = tiles.filter(([i, j]) => !tile(level, i, j));
    const tell = () => o.say({ step: d.spacing_m / level, share: 1 - todo.length / tiles.length });
    tell(); draw();
    while (todo.length) {
      const r = await o.ask(level, todo);
      if (mine !== turn) return;
      for (const [i, j, b] of r.tiles) known.set(`${level},${i},${j}`, Int8Array.from(atob(b), (c) => c.charCodeAt(0)));
      todo = todo.filter(([i, j]) => !tile(level, i, j));
      tell(); if (r.tiles.length) draw();
      if (todo.length) await new Promise((f) => setTimeout(f, 900));
      if (mine !== turn) return;
    }
  };
  const rest = () => { turn++; last = ""; };
  return {
    draw, rest,
    /** What is in view now: [west, south, east, north], and the place in the middle, [longitude, latitude]. */
    look(box, mid) {
      const cut = (v) => Math.min(1, Math.max(0, v)), x0 = cut((box[0] - W) / (E - W)), x1 = cut((box[2] - W) / (E - W)), y0 = cut((N - box[3]) / (N - S)), y1 = cut((N - box[1]) / (N - S));
      const spots = (x1 - x0) * d.nx * (y1 - y0) * d.ny, L = spots > 0 && LEVELS.find((l) => d.spacing_m / l >= FINEST && spots * l * l <= most * (l > 2 ? .4 : 1));
      const now = [L, ...[x0, y0, x1, y1].map((v) => v.toFixed(4))].join();
      if (now === last) return;
      const working = turn; rest(); last = now;
      if (!L) { o.say(null); if (working) o.ask(2, []).catch(() => {}); return; }
      const side = (v, n) => Math.min(Math.ceil(n * L / SIDE) - 1, Math.floor(v * n * L / SIDE)), i0 = side(x0, d.nx), i1 = side(x1, d.nx), j0 = side(y0, d.ny), j1 = side(y1, d.ny);
      const X = (mid[0] - W) / (E - W) * d.nx * L / SIDE - .5, Y = (N - mid[1]) / (N - S) * d.ny * L / SIDE - .5, tiles = [];
      for (let j = j0; j <= j1; j++) for (let i = i0; i <= i1; i++) tiles.push([i, j]);
      tiles.sort((a, b) => Math.hypot(a[0] - X, a[1] - Y) - Math.hypot(b[0] - X, b[1] - Y));
      if (known.size > KEEP) known.clear();
      view = { level: L, i0, j0, i1, j1 };
      work(turn, L, tiles).catch((e) => { if (last === now) o.say({ error: e.message }); });
    },
  };
}
