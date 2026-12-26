// Turns a piece of land into a solid block for a 3D printer (STL, in millimeters), and the little panel that asks how.
// The same file is used by POTA Terrain (stl.js) and HF Terrain Lab (static/stl.js).

const CELL = .35, BASE = 3, LINE = .8;           // step between height points, floor under the lowest point, height and width of the outline's ridge, all in mm

/** Which cells of an nx x ny picture lie inside the outline, 1 or 0. [x0, y0, x1, y1]: the part of the land it covers, as fractions. */
function draw(land, nx, ny, [x0, y0, x1, y1], line) {
  const c = document.createElement('canvas'); c.width = nx; c.height = ny;
  const g = c.getContext('2d', {willReadFrequently: true}), w = nx / (x1 - x0), h = ny / (y1 - y0);
  g.translate(-x0 * w, -y0 * h);
  if (line) { g.lineWidth = line; g.lineJoin = 'round'; g.stroke(land.outline(w, h)); } else g.fill(land.outline(w, h), 'evenodd');
  const d = g.getImageData(0, 0, nx, ny).data, out = new Float32Array(nx * ny);
  for (let i = 0; i < out.length; i++) out[i] = d[4 * i + 3] / 255;
  return out;
}

/** Make a cut-out printable: no cells that touch only at a corner, no specks, no pinholes. Changes `on`; returns the number of separate pieces. */
export function clean(on, nx, ny, speck) {
  for (let again = true; again;) {
    again = false;
    for (let j = 0; j < ny - 1; j++) for (let i = 0; i < nx - 1; i++) {
      const a = j * nx + i, b = a + 1, c = a + nx, d = c + 1;
      if (on[a] && on[d] && !on[b] && !on[c]) { on[b] = 1; again = true; } else if (on[b] && on[c] && !on[a] && !on[d]) { on[a] = 1; again = true; }
    }
  }
  const seen = new Uint8Array(nx * ny), parts = [];
  for (let s = 0; s < on.length; s++) {
    if (seen[s]) continue;
    const v = on[s], all = [s]; let rim = false; seen[s] = 1;
    for (let k = 0; k < all.length; k++) {
      const q = all[k], i = q % nx, j = (q - i) / nx; if (!i || !j || i === nx - 1 || j === ny - 1) rim = true;
      for (const t of [i ? q - 1 : q, i < nx - 1 ? q + 1 : q, j ? q - nx : q, j < ny - 1 ? q + nx : q]) if (!seen[t] && on[t] === v) { seen[t] = 1; all.push(t); }
    }
    if (v) parts.push(all); else if (!rim && all.length < speck) for (const q of all) on[q] = 1;
  }
  const most = Math.max(0, ...parts.map(p => p.length)), kept = parts.filter(p => p.length >= Math.min(most, Math.max(speck, most / 200)));
  for (const p of parts) if (!kept.includes(p)) for (const q of p) on[q] = 0;
  return kept.length;
}

/**
 * The closed surface of a block of land. on: which of the nx x ny cells to keep. wide, deep: its size in mm.
 * top(x, y, corner): height in mm at a fraction of the block, from the north-west. Returns the bytes of an STL file.
 */
export function solid(on, nx, ny, wide, deep, top, title) {
  const row = nx + 1, X = new Float32Array(row * (ny + 1)), Y = new Float32Array(X.length), Z = new Float32Array(X.length), edges = [];
  for (let q = 0; q < X.length; q++) { X[q] = q % row; Y[q] = Math.floor(q / row); }
  const has = (i, j) => i >= 0 && j >= 0 && i < nx && j < ny && on[j * nx + i];
  let cells = 0;
  for (let j = 0; j < ny; j++) for (let i = 0; i < nx; i++) {
    if (!has(i, j)) continue;
    const a = j * row + i, b = a + 1, c = a + row, d = c + 1; cells++;
    if (!has(i - 1, j)) edges.push([a, c]); if (!has(i, j + 1)) edges.push([c, d]); if (!has(i + 1, j)) edges.push([d, b]); if (!has(i, j - 1)) edges.push([b, a]);
  }
  const full = cells === nx * ny;
  if (!full) {                                   // take the stair steps off the cut edge, except along the sides of the block
    const sx = new Float32Array(X.length), sy = new Float32Array(X.length);
    for (const [p, q] of edges) { sx[p] += X[q]; sy[p] += Y[q]; sx[q] += X[p]; sy[q] += Y[p]; }
    for (const [p] of edges) {
      const i = p % row, j = (p - i) / row;
      if (i && i < nx) X[p] = .7 * X[p] + .15 * sx[p]; if (j && j < ny) Y[p] = .7 * Y[p] + .15 * sy[p];
    }
  }
  for (let q = 0; q < X.length; q++) { const x = X[q] / nx, y = Y[q] / ny; Z[q] = top(x, y, q); X[q] = x * wide; Y[q] = (1 - y) * deep; }

  const count = cells * (full ? 2 : 4) + edges.length * (full ? 3 : 2), bytes = new ArrayBuffer(84 + 50 * count), v = new DataView(bytes);
  new Uint8Array(bytes).set(new TextEncoder().encode(title).subarray(0, 80)); v.setUint32(80, count, true);
  let at = 84;
  const tri = (ax, ay, az, bx, by, bz, cx, cy, cz) => {
    let x = (by - ay) * (cz - az) - (bz - az) * (cy - ay), y = (bz - az) * (cx - ax) - (bx - ax) * (cz - az), z = (bx - ax) * (cy - ay) - (by - ay) * (cx - ax); const l = Math.hypot(x, y, z) || 1;
    for (const n of [x / l, y / l, z / l, ax, ay, az, bx, by, bz, cx, cy, cz]) { v.setFloat32(at, n, true); at += 4; }
    at += 2;
  };
  const T = (a, b, c) => tri(X[a], Y[a], Z[a], X[b], Y[b], Z[b], X[c], Y[c], Z[c]), F = (a, b, c) => tri(X[a], Y[a], 0, X[b], Y[b], 0, X[c], Y[c], 0);
  for (let j = 0; j < ny; j++) for (let i = 0; i < nx; i++) {
    if (!has(i, j)) continue;
    const a = j * row + i, b = a + 1, c = a + row, d = c + 1;
    T(a, c, d); T(a, d, b); if (!full) { F(a, d, c); F(a, b, d); }
  }
  for (const [p, q] of edges) {
    tri(X[q], Y[q], Z[q], X[p], Y[p], Z[p], X[p], Y[p], 0); tri(X[q], Y[q], Z[q], X[p], Y[p], 0, X[q], Y[q], 0);
    if (full) tri(X[q], Y[q], 0, X[p], Y[p], 0, wide / 2, deep / 2, 0);
  }
  return bytes;
}

/** The part of a picture that is on, as fractions of it, or null. */
function extent(on, nx, ny) {
  let a = nx, b = ny, c = -1, d = -1;
  for (let q = 0; q < on.length; q++) if (on[q] >= .5) { const i = q % nx, j = (q - i) / nx; a = Math.min(a, i); b = Math.min(b, j); c = Math.max(c, i); d = Math.max(d, j); }
  return c < 0 ? null : [a / nx, b / ny, (c + 1) / nx, (d + 1) / ny];
}

/** Get the land ready at a size (the longest side, in mm): its cells, its sides and how far its heights go. */
function plan(land, shape, size) {
  let part = [0, 0, 1, 1], pieces = 1, wide, deep, k, nx, ny, on;
  const cut = shape === 'cut'; if (cut && !(part = extent(draw(land, 800, 800, part), 800, 800))) return null;
  for (let n = 0; n < 4; n++) {                  // a cut-out can lose a strip too thin to print, and then the rest is made larger to fill the size
    const w = land.wide * (part[2] - part[0]), h = land.deep * (part[3] - part[1]); k = size / Math.max(w, h); wide = w * k; deep = h * k;
    nx = Math.max(8, Math.round(wide / CELL)); ny = Math.max(8, Math.round(deep / CELL)); on = new Uint8Array(nx * ny).fill(1); if (!cut) break;
    draw(land, nx, ny, part).forEach((v, i) => { on[i] = v >= .5 ? 1 : 0; }); pieces = clean(on, nx, ny, Math.round(4 / CELL / CELL));
    const e = extent(on, nx, ny); if (!e) return null;
    if (e[2] - e[0] > .98 && e[3] - e[1] > .98) break;
    const [x, y, X, Y] = part; part = [x + e[0] * (X - x), y + e[1] * (Y - y), x + e[2] * (X - x), y + e[3] * (Y - y)];
  }
  const m = (x, y) => land.at(part[0] + x * (part[2] - part[0]), part[1] + y * (part[3] - part[1])); let lo = Infinity, hi = -Infinity;
  for (let j = 0; j <= ny; j++) for (let i = 0; i <= nx; i++) {
    if (!(on[Math.min(j, ny - 1) * nx + Math.min(i, nx - 1)] || i && on[Math.min(j, ny - 1) * nx + i - 1] || j && on[(j - 1) * nx + Math.min(i, nx - 1)] || i && j && on[(j - 1) * nx + i - 1])) continue;
    const v = m(i / nx, j / ny); lo = Math.min(lo, v); hi = Math.max(hi, v);
  }
  let area = 0, rim = 0;
  if (cut) for (let q = 0; q < on.length; q++) if (on[q]) { const i = q % nx; area++; rim += !(i && on[q - 1]) + !(i < nx - 1 && on[q + 1]) + !on[q - nx] + !on[q + nx]; }
  return {shape, part, wide, deep, nx, ny, on, pieces, thin: rim > 0 && 2 * area / rim * CELL < 5, m, lo, hi, k};      // thin: under about 5 mm across, on average
}

/** The file for a plan, with the hills stretched `stretch` times. */
function build(land, p, stretch) {
  const line = p.shape === 'line' && draw(land, p.nx + 1, p.ny + 1, p.part, LINE / CELL);
  return solid(p.on, p.nx, p.ny, p.wide, p.deep, (x, y, q) => BASE + Math.max(0, p.m(x, y) - p.lo) * p.k * stretch + (line ? line[q] * LINE : 0), `${land.name}, ${land.credit}`.replace(/[^ -~]/g, '') || 'terrain');
}

/**
 * Fill `box` with the choices and the download button.
 * land: {at(x, y): meters at a fraction of the block from the north-west, wide, deep: its sides in meters, outline(w, h): a Path2D of the edge drawn w x h, or null,
 * stretch: how much the view stretches the hills, name, credit, file: start of the file's name, what: 'park' or 'area', cut: true to start with the cut-out}
 */
export function panel(box, land) {
  const el = (tag, set, ...kids) => { const e = Object.assign(document.createElement(tag), set); e.append(...kids); return e; };
  const shape = el('select', {}, ...(land.outline ? [new Option(`Block with the ${land.what} outlined`, 'line'), new Option(`Just the ${land.what}, cut out`, 'cut', land.cut, land.cut)] : []), new Option('Plain block', 'block'));
  const size = el('select', {}, ...[100, 150, 200, 250].map(n => new Option(`${n} mm (${Math.round(n / 25.4)} in)`, n, n === 150, n === 150)));
  const hills = el('input', {type: 'range', min: 1, max: 6, step: .1}), much = el('span'), note = el('p', {}), get = el('button', {type: 'button', className: 'get', textContent: 'Download STL'});
  let p = null, mine = false;
  const tell = () => {
    much.textContent = (+hills.value).toFixed(1) + '×'; get.disabled = !p;
    note.textContent = p ? `${Math.round(p.wide)} × ${Math.round(p.deep)} mm, ${Math.round(BASE + (p.hi - p.lo) * p.k * hills.value)} mm at the highest point. `
      + (p.pieces > 1 ? `The ${land.what} is in ${p.pieces} separate parts, so it prints as ${p.pieces} loose pieces. ` : '') + (p.thin ? 'It is very narrow, so it may break. The outlined block is sturdier. ' : '') + 'Prints flat side down, no supports needed.' : `The ${land.what}'s outline couldn't be cut out. Pick a block instead.`;
  };
  const again = () => {
    p = plan(land, shape.value, +size.value);
    if (p && !mine) {                            // as in the view, but about 5 mm of hills if it can be had, or flat country would print as a tile
      const v = Math.max(land.stretch, Math.min(15, 5 / Math.max(.01, (p.hi - p.lo) * p.k))); hills.max = Math.max(6, Math.ceil(v * 2)); hills.value = v;
    }
    tell();
  };
  shape.onchange = size.onchange = again; hills.oninput = () => { mine = true; tell(); };
  get.onclick = () => {
    get.disabled = true; get.textContent = 'Making the file…';
    setTimeout(() => {                           // let the button's new words show first
      try {
        const a = el('a', {href: URL.createObjectURL(new Blob([build(land, p, +hills.value)], {type: 'model/stl'})), download: `${land.file}-${size.value}mm.stl`});
        document.body.append(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(a.href), 60000);
      } catch (e) { console.error(e); note.textContent = 'The file couldn\'t be made. Try a smaller size.'; }
      get.disabled = false; get.textContent = 'Download STL';
    }, 30);
  };
  box.replaceChildren(el('label', {}, 'Shape', shape), el('label', {}, 'Long side', size), el('label', {}, 'Stretch hills', hills, much), note, get);
  again();
}
