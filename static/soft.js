// Scores as smooth colors: blended from spot to spot and cut off cleanly at an outline. For the 3D view and the flat map.

/** o.color with an answer kept for every tenth of a dB. */
export const quickly = (color) => { const kept = new Map(); return (t) => kept.get(t) ?? kept.set(t, color(t / 10)).get(t); };

/** Scores carried on past the outline, `times` squares wide, so that colors reach it everywhere. stop(i): squares to leave empty. */
export function spread(cells, nx, ny, times, stop = () => false) {
  let now = cells;
  for (let k = 0; k < times; k++) {
    const next = [...now]; let more = false;
    for (let i = 0; i < nx * ny; i++) {
      if (now[i] !== null || stop(i)) continue;
      const x = i % nx, y = (i - x) / nx; let s = 0, n = 0;
      for (let b = Math.max(0, y - 1); b <= Math.min(ny - 1, y + 1); b++) for (let a = Math.max(0, x - 1); a <= Math.min(nx - 1, x + 1); a++) { const v = now[b * nx + a]; if (v !== null) { s += v; n++; } }
      if (n) { next[i] = s / n; more = true; }
    }
    now = next;
    if (!more) break;
  }
  return now;
}

/** The outlines as a path: place(latitude, longitude) -> [x, y]. */
export function trace(rings, place) {
  const p = new Path2D();
  for (const q of rings) { q.forEach(([la, lo], i) => p[i ? "lineTo" : "moveTo"](...place(la, lo))); p.closePath(); }
  return p;
}

/**
 * A picture of one activation zone: {canvas, bounds: [west, south, east, north]}, a little wider than the zone, clear outside its outline.
 * q: {bounds, nx, ny, cells: tenths of a dB or null, rings}.
 */
export function zone(q, color, alpha = 255) {
  const [w, s, e, n] = q.bounds, { nx, ny } = q, k = Math.cos((s + n) / 2 * Math.PI / 180), wide = (e - w) * k, high = n - s;
  const size = Math.min(900, Math.max(200, 24 * Math.max(nx, ny))) / Math.max(wide, high), W = Math.max(8, Math.round(wide * size)), H = Math.max(8, Math.round(high * size)), M = 4;      // M: a clear margin
  const c = document.createElement("canvas"), g = c.getContext("2d"), all = spread(q.cells, nx, ny, nx + ny), of = quickly(color);
  c.width = W + 2 * M; c.height = H + 2 * M;
  const im = g.createImageData(c.width, c.height), cut = (v, m) => Math.min(m, Math.max(0, v));
  for (let y = 0, i = 0; y < c.height; y++) {
    const v = cut((y - M + .5) / H * ny - .5, ny - 1), b = Math.min(ny - 1, Math.floor(v)), b1 = Math.min(ny - 1, b + 1), t = v - b;
    for (let x = 0; x < c.width; x++, i += 4) {
      const u = cut((x - M + .5) / W * nx - .5, nx - 1), a = Math.min(nx - 1, Math.floor(u)), a1 = Math.min(nx - 1, a + 1), f = u - a;
      const z = (all[b * nx + a] * (1 - f) + all[b * nx + a1] * f) * (1 - t) + (all[b1 * nx + a] * (1 - f) + all[b1 * nx + a1] * f) * t, p = of(Math.round(z));
      im.data[i] = p[0]; im.data[i + 1] = p[1]; im.data[i + 2] = p[2]; im.data[i + 3] = alpha;
    }
  }
  g.putImageData(im, 0, 0);
  g.globalCompositeOperation = "destination-in";
  g.fill(trace(q.rings, (la, lo) => [M + (lo - w) / (e - w) * W, M + (n - la) / (n - s) * H]), "evenodd");
  const x = M / W * (e - w), y = M / H * (n - s);
  return { canvas: c, bounds: [w - x, s - y, e + x, n + y] };
}
