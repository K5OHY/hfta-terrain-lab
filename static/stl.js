// Turns a piece of land into a solid block for a 3D printer (STL, in millimeters), and the little panel that asks how.
// The same file is used by POTA Terrain (stl.js) and HF Terrain Lab (static/stl.js).

// Every file is a square block, so they line up on a shelf. A cut-out park stands on a square plate.

const CELL = .35, MOST = 600;                    // step between height points in mm, and the most of them along a side
const BASE = 3, STEP = 2, LINE = .8, EDGE = .06; // floor under the lowest point, a cut-out's rise above its plate, height and width of the outline's ridge (mm); ground around the park, as a share of its size

/** How much of each cell of an nx x ny picture lies inside the outline, 0 to 1, or under its line. [x0, y0, x1, y1]: the part of the view to draw, as fractions. */
function draw(land, nx, ny, [x0, y0, x1, y1], line) {
  const c = document.createElement('canvas'); c.width = nx; c.height = ny;
  const g = c.getContext('2d', {willReadFrequently: true}), w = nx / (x1 - x0), h = ny / (y1 - y0);
  g.translate(-x0 * w, -y0 * h);
  if (line) { g.lineWidth = line; g.lineJoin = 'round'; g.stroke(land.outline(w, h)); } else g.fill(land.outline(w, h), 'evenodd');
  const d = g.getImageData(0, 0, nx, ny).data, out = new Float32Array(nx * ny);
  for (let i = 0; i < out.length; i++) out[i] = d[4 * i + 3] / 255;
  return out;
}

/** Make a cut-out printable: no cells that touch only at a corner, no specks, no pinholes. Changes `on`. */
export function clean(on, nx, ny, speck) {
  for (let again = true; again;) {
    again = false;
    for (let j = 0; j < ny - 1; j++) for (let i = 0; i < nx - 1; i++) {
      const a = j * nx + i, b = a + 1, c = a + nx, d = c + 1;
      if (on[a] && on[d] && !on[b] && !on[c]) { on[b] = 1; again = true; } else if (on[b] && on[c] && !on[a] && !on[d]) { on[a] = 1; again = true; }
    }
  }
  const seen = new Uint8Array(nx * ny);
  for (let s = 0; s < on.length; s++) {
    if (seen[s]) continue;
    const v = on[s], all = [s]; let rim = false; seen[s] = 1;
    for (let k = 0; k < all.length; k++) {
      const q = all[k], i = q % nx, j = (q - i) / nx; if (!i || !j || i === nx - 1 || j === ny - 1) rim = true;
      for (const t of [i ? q - 1 : q, i < nx - 1 ? q + 1 : q, j ? q - nx : q, j < ny - 1 ? q + nx : q]) if (!seen[t] && on[t] === v) { seen[t] = 1; all.push(t); }
    }
    if (all.length < speck && (v || !rim)) for (const q of all) on[q] = 1 - v;
  }
}

/**
 * The closed surface of a square block, `size` mm a side, of n x n cells. on: the cells with land; the rest are a flat plate `plate` mm high.
 * The cells along the sides have to be all land or all plate. top(x, y, corner): height of the land in mm at a fraction of the block,
 * from the north-west. Returns the bytes of an STL file.
 */
export function solid(on, n, size, top, plate, title) {
  const row = n + 1, X = new Float32Array(row * row), Y = new Float32Array(X.length), Z = new Float32Array(X.length), P = new Float32Array(X.length).fill(plate), O = new Float32Array(X.length), cliff = [], side = [];
  for (let q = 0; q < X.length; q++) { X[q] = q % row; Y[q] = Math.floor(q / row); }
  for (let j = 0; j < n; j++) for (let i = 0; i < n; i++) {
    const a = j * row + i, b = a + 1, c = a + row, d = c + 1, k = j * n + i;
    if (!i) side.push([a, c]); if (j === n - 1) side.push([c, d]); if (i === n - 1) side.push([d, b]); if (!j) side.push([b, a]);
    if (!on[k]) continue;
    if (i && !on[k - 1]) cliff.push([a, c]); if (j < n - 1 && !on[k + n]) cliff.push([c, d]); if (i < n - 1 && !on[k + 1]) cliff.push([d, b]); if (j && !on[k - n]) cliff.push([b, a]);
  }
  const sx = new Float32Array(X.length), sy = new Float32Array(X.length);      // take the stair steps off the cut edge
  for (const [p, q] of cliff) { sx[p] += X[q]; sy[p] += Y[q]; sx[q] += X[p]; sy[q] += Y[p]; }
  for (const [p] of cliff) { X[p] = .7 * X[p] + .15 * sx[p]; Y[p] = .7 * Y[p] + .15 * sy[p]; }
  for (let q = 0; q < X.length; q++) { const x = X[q] / n, y = Y[q] / n; Z[q] = top(x, y, q); X[q] = x * size; Y[q] = (1 - y) * size; }

  const count = 2 * n * n + 2 * cliff.length + 3 * side.length, bytes = new ArrayBuffer(84 + 50 * count), v = new DataView(bytes);
  new Uint8Array(bytes).set(new TextEncoder().encode(title).subarray(0, 80)); v.setUint32(80, count, true);
  let at = 84;
  const tri = (ax, ay, az, bx, by, bz, cx, cy, cz) => {
    const x = (by - ay) * (cz - az) - (bz - az) * (cy - ay), y = (bz - az) * (cx - ax) - (bx - ax) * (cz - az), z = (bx - ax) * (cy - ay) - (by - ay) * (cx - ax), l = Math.hypot(x, y, z) || 1;
    for (const w of [x / l, y / l, z / l, ax, ay, az, bx, by, bz, cx, cy, cz]) { v.setFloat32(at, w, true); at += 4; }
    at += 2;
  };
  const face = (a, b, c, H) => tri(X[a], Y[a], H[a], X[b], Y[b], H[b], X[c], Y[c], H[c]);
  const wall = (p, q, H, L) => { tri(X[q], Y[q], H[q], X[p], Y[p], H[p], X[p], Y[p], L[p]); tri(X[q], Y[q], H[q], X[p], Y[p], L[p], X[q], Y[q], L[q]); };
  for (let j = 0; j < n; j++) for (let i = 0; i < n; i++) { const a = j * row + i, c = a + row, H = on[j * n + i] ? Z : P; face(a, c, c + 1, H); face(a, c + 1, a + 1, H); }
  for (const [p, q] of cliff) wall(p, q, Z, P);
  for (const [p, q] of side) { wall(p, q, on[0] ? Z : P, O); tri(X[q], Y[q], 0, X[p], Y[p], 0, size / 2, size / 2, 0); }
  return bytes;
}

/** The square of land to print, as fractions of the view, which it can reach beyond: the park with some ground around it, or the middle of the view. */
function frame(land) {
  let x0 = .5, x1 = .5, y0 = .5, y1 = .5, side = Math.min(land.wide, land.deep);
  if (land.outline) {
    const n = 400, m = draw(land, n, n, [0, 0, 1, 1]).map(v => (v >= .5 ? 1 : 0)); clean(m, n, n, 4); let a = n, b = n, c = -1, d = -1;
    for (let q = 0; q < m.length; q++) if (m[q]) { const i = q % n, j = (q - i) / n; a = Math.min(a, i); b = Math.min(b, j); c = Math.max(c, i); d = Math.max(d, j); }
    if (c < 0) return null;
    x0 = a / n; x1 = (c + 1) / n; y0 = b / n; y1 = (d + 1) / n; side = Math.max((x1 - x0) * land.wide, (y1 - y0) * land.deep) * (1 + 2 * EDGE);
  }
  const x = (x0 + x1) / 2, y = (y0 + y1) / 2, w = side / land.wide / 2, h = side / land.deep / 2;
  return {part: [x - w, y - h, x + w, y + h], side};
}

/** Get the block ready at a size (mm): its cells and how far its heights go. */
function plan(land, f, shape, size) {
  const n = Math.min(MOST, Math.round(size / CELL)), on = new Uint8Array(n * n).fill(1), cut = shape === 'cut', N = f.n;
  if (cut) { draw(land, n, n, f.part).forEach((v, i) => { on[i] = v >= .5 ? 1 : 0; }); clean(on, n, n, Math.ceil(4 * (n / size) ** 2)); }
  const m = (x, y) => {                          // meters at a fraction of the square
    const u = x * (N - 1), v = y * (N - 1), i = Math.min(N - 2, Math.floor(u)), j = Math.min(N - 2, Math.floor(v)), a = u - i, b = v - j, q = j * N + i;
    return (f.h[q] * (1 - a) + f.h[q + 1] * a) * (1 - b) + (f.h[q + N] * (1 - a) + f.h[q + N + 1] * a) * b;
  };
  let lo = Infinity, hi = -Infinity;
  for (let q = 0; q < on.length; q++) if (on[q]) { const i = q % n, j = (q - i) / n; for (const [a, b] of [[i, j], [i + 1, j], [i, j + 1], [i + 1, j + 1]]) { const v = m(a / n, b / n); lo = Math.min(lo, v); hi = Math.max(hi, v); } }
  return hi < lo ? null : {shape, size, n, on, m, lo, hi, k: size / f.side, floor: BASE + (cut ? STEP : 0)};
}

/** The file for a plan, with the hills stretched `stretch` times. */
function build(land, f, p, stretch) {
  const line = p.shape === 'line' && draw(land, p.n + 1, p.n + 1, f.part, LINE * p.n / p.size);
  return solid(p.on, p.n, p.size, (x, y, q) => p.floor + Math.max(0, p.m(x, y) - p.lo) * p.k * stretch + (line ? line[q] * LINE : 0), BASE, `${land.name}, ${land.credit}`.replace(/[^ -~]/g, ''));
}

/**
 * Fill `box` with the choices and the download button.
 * land: {wide, deep: the sides of the view in meters, outline(w, h): a Path2D of the edge with the view drawn w x h, or null,
 * heights([x0, y0, x1, y1], n): a promise of n x n heights in meters over a part of the view or beyond it, from the north-west,
 * stretch(): how much the view stretches the hills now, most: the end of its slider, stretched(k): called when it is changed here, name, credit, file: start of the file's name, what: 'park' or 'area', cut: true to start with the cut-out}
 * Returns a function to call when the view's own slider moves, so that the two always agree and the print looks like the screen.
 */
export async function panel(box, land) {
  const el = (tag, set, ...kids) => { const e = Object.assign(document.createElement(tag), set); e.append(...kids); return e; };
  const shape = el('select', {}, ...(land.outline ? [new Option(`Block, ${land.what} outlined`, 'line'), new Option(`${land.what[0].toUpperCase() + land.what.slice(1)} shape on a plate`, 'cut', land.cut, land.cut)] : []), new Option('Plain block', 'block'));
  const size = el('select', {}, ...[100, 150, 200, 250].map(n => new Option(`${n} mm (${Math.round(n / 25.4)} in) square`, n, n === 150, n === 150)));
  const hills = el('input', {type: 'range', min: 1, max: land.most, step: .1, value: land.stretch()}), much = el('span', {textContent: land.stretch().toFixed(1) + '×'}), note = el('p', {textContent: 'Getting the land…'}), get = el('button', {type: 'button', className: 'get', textContent: 'Download STL', disabled: true});
  const all = [shape, size, hills]; for (const e of all) e.disabled = true;
  box.replaceChildren(el('label', {}, 'Shape', shape), el('label', {}, 'Size', size), el('label', {}, 'Stretch hills', hills, much), note, get);
  const f = frame(land); let p = null;
  try { if (!f) throw new Error('no outline'); f.n = MOST + 1; f.h = await land.heights(f.part, f.n); }
  catch (e) { console.error(e); note.textContent = e.say || 'The land didn\'t load. Close this and try again.'; return () => {}; }
  for (const e of all) e.disabled = false;
  const tell = () => {
    much.textContent = (+hills.value).toFixed(1) + '×'; get.disabled = !p;
    note.textContent = p ? `${p.size} × ${p.size} mm, ${Math.round(p.floor + (p.hi - p.lo) * p.k * hills.value)} mm at the highest point. Prints flat side down, no supports needed.${(p.hi - p.lo) * p.k * hills.value < 3 ? ' This land is very flat, so stretch the hills more to see them.' : ''}` : `The ${land.what} is too thin to stand on its own at this size. Pick a block instead.`;
  };
  const again = () => {
    p = plan(land, f, shape.value, +size.value);
    if (p) hills.max = Math.max(land.most, Math.min(20, Math.ceil(10 / Math.max(.01, (p.hi - p.lo) * p.k))));      // flat country may be stretched further, up to 10 mm of hills
    hills.value = land.stretch();
    tell();
  };
  shape.onchange = size.onchange = again; hills.oninput = () => { land.stretched(+hills.value); tell(); };
  get.onclick = () => {
    get.disabled = true; get.textContent = 'Making the file…';
    setTimeout(() => {                           // let the button's new words show first
      try {
        const a = el('a', {href: URL.createObjectURL(new Blob([build(land, f, p, +hills.value)], {type: 'model/stl'})), download: `${land.file}-${size.value}mm.stl`});
        document.body.append(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(a.href), 60000);
      } catch (e) { console.error(e); note.textContent = 'The file couldn\'t be made. Try a smaller size.'; }
      get.disabled = false; get.textContent = 'Download STL';
    }, 30);
  };
  again();
  return () => { hills.value = land.stretch(); tell(); };
}
