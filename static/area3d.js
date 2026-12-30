// 3D view of a finished area: its elevation with the scores laid over it, and the best and worst spots.
import * as T from "./vendor/three/three.module.min.js";
import { OrbitControls } from "./vendor/three/OrbitControls.js";
import { LineSegments2 } from "./vendor/three/LineSegments2.js";
import { LineSegmentsGeometry } from "./vendor/three/LineSegmentsGeometry.js";
import { LineMaterial } from "./vendor/three/LineMaterial.js";
import { quickly, spread, trace, zone } from "./soft.js?v=1";

const PIC = 2048;                                          // width of the picture on the ground, in pixels
const PLAIN = [[0, 34, 58, 62], [.35, 62, 80, 68], [.7, 112, 104, 78], [1, 178, 158, 124]];      // drawn land, low to high, as on POTA Terrain
const SKY = "#0e151c";

const rings = (d) => (typeof d.ring[0][0] === "number" ? [d.ring] : d.ring);      // a park can have several outlines, with holes and islands

/** Elevation of the area and a margin around it, or of the box [west, south, east, north], from the app: {bounds, nx, ny, h}. */
async function heights(id, box) {
  const r = await fetch(`/api/area/${id}/heights` + (box ? `?box=${box}` : ""));
  if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || "The elevation couldn't be read.");
  return { bounds: r.headers.get("X-Bounds").split(",").map(Number), nx: Number(r.headers.get("X-Columns")), ny: Number(r.headers.get("X-Rows")), h: new Float32Array(await r.arrayBuffer()) };
}

const IMAGERY = "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile", tiles = new Map();
/** One tile of the photo: {image, x, y, size: its part of that image}. Where there is no photo that close, it is a part of a wider tile. */
async function tile(z, x, y, up = 0) {
  const k = 2 ** up, name = `${z - up}/${Math.floor(y / k)}/${Math.floor(x / k)}`;
  let got = tiles.get(name);
  if (got) tiles.delete(name);
  else got = fetch(`${IMAGERY}/${name}?blankTile=false`, { signal: AbortSignal.timeout(20000) }).then(async (r) => (r.ok ? createImageBitmap(await r.blob()) : r.status === 404 ? null : Promise.reject(new Error("no photo"))));
  tiles.set(name, got); got.catch(() => tiles.delete(name));
  if (tiles.size > 500) tiles.delete(tiles.keys().next().value);
  const image = await got;
  if (image) return { image, size: 256 / k, x: (x / k - Math.floor(x / k)) * 256, y: (y / k - Math.floor(y / k)) * 256 };
  if (up > 5 || up >= z) throw new Error("no photo");
  return tile(z, x, y, up + 1);
}

/** Satellite photo of these bounds, put together from map tiles. */
async function photo([W, S, E, N], width, height) {
  const z = Math.max(1, Math.min(19, Math.round(Math.log2(360 / (E - W) * width / 256)))), n = 2 ** z * 256;
  const px = (lo) => (lo + 180) / 360 * n, py = (la) => (1 - Math.asinh(Math.tan(la * Math.PI / 180)) / Math.PI) / 2 * n;
  const x0 = Math.floor(px(W) / 256), x1 = Math.floor(px(E) / 256), y0 = Math.floor(py(N) / 256), y1 = Math.floor(py(S) / 256);
  const all = document.createElement("canvas"), g = all.getContext("2d"), jobs = [];
  all.width = (x1 - x0 + 1) * 256; all.height = (y1 - y0 + 1) * 256;
  for (let x = x0; x <= x1; x++) for (let y = y0; y <= y1; y++) jobs.push(tile(z, x, y).then((t) => g.drawImage(t.image, t.x, t.y, t.size, t.size, (x - x0) * 256, (y - y0) * 256, 256, 256)));
  await Promise.all(jobs);
  const out = document.createElement("canvas"), q = out.getContext("2d");
  out.width = width; out.height = height; q.imageSmoothingQuality = "high";
  for (let j = 0; j < height; j += 8) {                     // map tiles stretch toward the poles; strips this thin are straight enough
    const k = Math.min(8, height - j), a = py(N - (N - S) * j / height) - y0 * 256, b = py(N - (N - S) * (j + k) / height) - y0 * 256;
    q.drawImage(all, px(W) - x0 * 256, a, px(E) - px(W), b - a, 0, j, width, k);
  }
  return out;
}

/**
 * Draw area `d` into `box`. o: {color(dB) -> [r, g, b], pins: [{lat, lon, text, kind: "bad", "road", "trail", "sota" or none, spot, shy: true to hide its label where it's in the way}],
 * pick(place): called with a pin, or with {lat, lon, m: elevation in meters, db: score or null} for a click on the ground}.
 * o.patches: [{bounds: [west, south, east, north], nx, ny, cells, rings}], small grids of scores on the land, for the activation zones in SOTA mode.
 * o.aims: [{deg, text, line}], headings to point out: line for one long arrow from the best spot, else a short one at the edge.
 * o.keep: an element their labels stay off. o.turn(deg): called with the way the view faces.
 * Returns {face(deg): turn that way, target({cells, patches, pins, aims}): the same view scored toward somewhere else, land(): the land itself, for stl.js, auto, height(k), scores(on), satellite(on), trails(module, data, {bands: roads and trails by score, or thin: plain ones}) with either left out, zones(list of rings): outlines on the land, buildings(list), say(text), unmark(), north(), look(lat, lon, meters across to fit), free()}.
 */
export async function open(box, d, o) {
  const { bounds: B, nx: NX, ny: NY, h: H } = await heights(d.id);
  const k = Math.cos((B[1] + B[3]) / 2 * Math.PI / 180), w = 100, dep = w * (B[3] - B[1]) / ((B[2] - B[0]) * k), unit = w / ((B[2] - B[0]) * 111320 * k);
  let lo = Infinity, hi = -Infinity;
  for (const v of H) { lo = Math.min(lo, v); hi = Math.max(hi, v); }
  const span = Math.max(1, hi - lo), big = Math.max(w, dep), auto = Math.min(4, Math.max(1, .1 * big / (span * unit)));
  const close = Math.min(1, 900 * unit);                    // under 1 in a very wide area: how much closer the camera may come
  const at = (x, y) => {                                    // height in scene units at a fraction of the block, before stretching
    const u = Math.min(1, Math.max(0, x)) * (NX - 1), v = Math.min(1, Math.max(0, y)) * (NY - 1), i = Math.min(NX - 2, Math.floor(u)), j = Math.min(NY - 2, Math.floor(v)), a = u - i, b = v - j, q = j * NX + i;
    return ((H[q] * (1 - a) + H[q + 1] * a) * (1 - b) + (H[q + NX] * (1 - a) + H[q + NX + 1] * a) * b - lo) * unit;
  };
  const frac = (lat, lon) => [(lon - B[0]) / (B[2] - B[0]), (B[3] - lat) / (B[3] - B[1])];

  // ---------------------------------------------------------------- the picture on the ground
  const pic = document.createElement("canvas"), g = pic.getContext("2d");
  let patch = null;                                         // the finer scores to lay over it (sharp.js)
  pic.width = dep > w ? Math.round(PIC * w / dep) : PIC;
  pic.height = dep > w ? PIC : Math.round(PIC * dep / w);
  const land = document.createElement("canvas"); land.width = NX; land.height = NY;
  {
    const q = land.getContext("2d"), im = q.createImageData(NX, NY), s = H.filter((_, i) => i % 7 === 0).sort(), low = s[Math.floor(.02 * s.length)], rise = Math.max(12, s[Math.floor(.98 * (s.length - 1))] - low);
    const tall = (B[3] - B[1]) * 111320, steep = Math.min(6, Math.max(1.2, .16 * tall / 2 / rise / 1.6)) / (tall / (NY - 1));      // flat country gets stronger shading
    for (let y = 0; y < NY; y++) for (let x = 0; x < NX; x++) {
      const i = y * NX + x, l = x ? i - 1 : i, r = x < NX - 1 ? i + 1 : i, u = y ? i - NX : i, v = y < NY - 1 ? i + NX : i, e = (H[r] - H[l]) / (r - l) * steep, n = (H[v] - H[u]) / ((v - u) / NX) * steep;
      const sun = .4 + .9 * Math.max(0, Math.min(1, (e * .5 + n * .5 + .707) / Math.sqrt(e * e + n * n + 1))), t = Math.max(0, Math.min(1, (H[i] - low) / rise)), k = Math.max(1, PLAIN.findIndex((p) => p[0] >= t)), a = PLAIN[k - 1], b = PLAIN[k], f = (t - a[0]) / (b[0] - a[0]);
      for (let c = 0; c < 3; c++) im.data[4 * i + c] = (a[c + 1] + (b[c + 1] - a[c + 1]) * f) * sun;
      im.data[4 * i + 3] = 255;
    }
    q.putImageData(im, 0, 0);
  }
  let cells = o.cells;                                     // none on a map without scores
  let sky = null, scored = true, sheets = [];                // sky: the photo; sheets: the scores of each activation zone, laid on the land
  let ways = [], rims = [], border = [], board = null;                 // trails, zones, the area's own outline, and the signs of camps and peaks (trails.js), while they are shown
  const paint = () => { g.imageSmoothingEnabled = true; g.imageSmoothingQuality = "high"; g.drawImage(sky || land, 0, 0, pic.width, pic.height); };
  // The layers over that picture are put together on the graphics chip: a sharper photo of the land in view, then the scores, then finer scores, cut off at the outline.
  const clear = new T.DataTexture(new Uint8Array(4), 1, 1); clear.needsUpdate = true;
  const box4 = () => ({ value: new T.Vector4(0, 0, 1, 1) });
  const layers = { nearMap: { value: clear }, nearAt: box4(), nearOn: { value: 0 }, tintMap: { value: clear }, tintAt: box4(), fineMap: { value: clear }, fineAt: box4(), fineOn: { value: 0 }, dimOn: { value: 0 }, maskMap: { value: clear }, tintOn: { value: 0 } };
  const swap = (name, t) => { const old = layers[name].value; layers[name].value = t || clear; if (old !== clear) old.dispose(); };
  const of = quickly(o.color);
  const grid = (nx, ny, cells) => {                         // no score: clear and black, as the blending wants it
    const data = new Uint8Array(4 * nx * ny);
    for (let i = 0; i < nx * ny; i++) { const v = cells[i]; if (v !== null && v !== undefined) { const p = of(Math.round(v)); data[4 * i] = p[0]; data[4 * i + 1] = p[1]; data[4 * i + 2] = p[2]; data[4 * i + 3] = 255; } }
    const t = new T.DataTexture(data, nx, ny); t.minFilter = t.magFilter = T.LinearFilter; t.needsUpdate = true; return t;
  };
  const frame4 = ([W, S, E, N]) => [...frac(N, W), ...frac(S, E)];
  const lit = () => { const a = sky ? .55 : .75; layers.tintOn.value = scored && (cells || patch) ? a : 0; layers.fineOn.value = patch ? 1 : 0; layers.dimOn.value = sky || !(o.cells || o.patches) ? 0 : .5; };
  let past = null;                                          // which squares of the area's grid lie outside its outline
  const shade = () => {
    if (cells) {
      if (!past) {
        const p = trace(rings(d), (la, lo) => [(lo - d.bounds[0]) / (d.bounds[2] - d.bounds[0]) * d.nx, (d.bounds[3] - la) / (d.bounds[3] - d.bounds[1]) * d.ny]);
        const c = document.createElement("canvas"), q = c.getContext("2d", { willReadFrequently: true }); c.width = d.nx; c.height = d.ny; q.fill(p, "evenodd");
        const a = q.getImageData(0, 0, d.nx, d.ny).data; past = (i) => a[4 * i + 3] < 250;
      }
      swap("tintMap", grid(d.nx, d.ny, spread(cells, d.nx, d.ny, 2, (i) => !past(i)))); layers.tintAt.value.set(...frame4(d.bounds));
    } else swap("tintMap");
    lit();
  };
  paint();

  // ---------------------------------------------------------------- the scene
  const R = new T.WebGLRenderer({ antialias: true, powerPreference: "high-performance" }), scene = new T.Scene(), cam = new T.PerspectiveCamera(42, 1, .3 * close, 2000);
  box.append(R.domElement);
  const ctl = new OrbitControls(cam, R.domElement);
  ctl.maxPolarAngle = 1.5; ctl.minDistance = 4 * close; ctl.enableDamping = true;
  // As on POTA Terrain: holding the wheel down slides the view, like the right button. Arrow keys slide it once the map was clicked, with Shift they turn it, + and - zoom.
  ctl.mouseButtons.MIDDLE = T.MOUSE.PAN; R.domElement.addEventListener("mousedown", (e) => { if (e.button === 1) e.preventDefault(); });
  R.domElement.tabIndex = 0; R.domElement.style.outline = "none"; R.domElement.setAttribute("aria-label", "The land in 3D. Arrow keys slide it, Shift with arrow keys turns it, plus and minus zoom.");
  ctl.keyPanSpeed = ctl.keyRotateSpeed = 25; ctl.listenToKeyEvents(R.domElement);
  const night = new T.Color(SKY); let day = night, haze = [0, 0];
  scene.background = night;
  const dome = new T.HemisphereLight("#dfeaf2", "#39424a", 2.1); scene.add(dome);
  const sun = new T.DirectionalLight("#fff1d8", 2.2); sun.position.set(-60, 70, -50); scene.add(sun);
  const tex = new T.CanvasTexture(pic); tex.colorSpace = T.SRGBColorSpace; tex.anisotropy = Math.min(8, R.capabilities.getMaxAnisotropy());
  const block = new T.Group(); scene.add(block);            // stretched in y by the height slider
  const geo = new T.PlaneGeometry(w, dep, NX - 1, NY - 1); geo.rotateX(-Math.PI / 2);
  const P = geo.attributes.position;
  for (let i = 0; i < P.count; i++) P.setY(i, (H[i] - lo) * unit);
  geo.computeVertexNormals();
  const skin = new T.MeshLambertMaterial({ map: tex, polygonOffset: true, polygonOffsetFactor: 2, polygonOffsetUnits: 2 });
  skin.onBeforeCompile = (s) => {
    Object.assign(s.uniforms, layers);
    s.fragmentShader = `uniform sampler2D nearMap, tintMap, fineMap, maskMap; uniform vec4 nearAt, tintAt, fineAt; uniform float nearOn, tintOn, fineOn, dimOn;
      vec3 seen(vec3 c) { return mix(c * 12.92, 1.055 * pow(c, vec3(1. / 2.4)) - .055, step(.0031308, c)); }
      vec3 light(vec3 c) { return mix(c / 12.92, pow((c + .055) / 1.055, vec3(2.4)), step(.04045, c)); }
      float within(vec2 p) { return step(0., p.x) * step(0., p.y) * step(p.x, 1.) * step(p.y, 1.); }
` + s.fragmentShader.replace("#include <map_fragment>", `#include <map_fragment>
      vec2 spot = vec2(vMapUv.x, 1. - vMapUv.y), p1 = (spot - nearAt.xy) / (nearAt.zw - nearAt.xy), p2 = (spot - tintAt.xy) / (tintAt.zw - tintAt.xy), p3 = (spot - fineAt.xy) / (fineAt.zw - fineAt.xy);
      vec3 c = seen(diffuseColor.rgb), closer = seen(texture2D(nearMap, p1).rgb);
      vec2 rim = min(p1, 1. - p1);
      c = mix(c, closer, nearOn * within(p1) * smoothstep(0., .06, min(rim.x, rim.y)));
      float inner = texture2D(maskMap, spot).r;
      c = mix(c, vec3(.055, .082, .11), dimOn * (1. - inner));      // the drawn land around the area is dimmer
      vec4 rough = texture2D(tintMap, p2) * within(p2), fine = texture2D(fineMap, p3) * within(p3) * fineOn, on = fine + rough * (1. - fine.a);
      float a = tintOn * inner;
      diffuseColor.rgb = light(c * (1. - on.a * a) + on.rgb * a);`);
  };
  {
    const c = document.createElement("canvas"), q = c.getContext("2d"); c.width = pic.width; c.height = pic.height; q.fillStyle = "#fff";
    q.fill(trace(rings(d), (la, lo) => { const [x, y] = frac(la, lo); return [x * c.width, y * c.height]; }), "evenodd");
    const t = new T.CanvasTexture(c); t.flipY = false; t.anisotropy = tex.anisotropy; swap("maskMap", t);
  }
  shade();
  const ground = new T.Mesh(geo, skin); block.add(ground);
  let town = null;
  /** A building with a scanned roof: the roof's grid cut along its walls, and the walls up to it. */
  const shaped = (q, rings, y0, mid, v) => {
    const { nx, ny, h } = q.roof, [a, b] = frac(q.roof.north, q.roof.west), [c, d] = frac(q.roof.south, q.roof.east), kx = (nx - 1) / (c - a), ky = (ny - 1) / (d - b);
    const lines = rings.map((l) => l.map(([x, y]) => [(x - a) * kx, (y - b) * ky])), high = (x, y) => { const i = Math.max(0, Math.min(nx - 2, Math.floor(x))), j = Math.max(0, Math.min(ny - 2, Math.floor(y))), s = x - i, t = y - j, p = j * nx + i; return mid + ((h[p] * (1 - s) + h[p + 1] * s) * (1 - t) + (h[p + nx] * (1 - s) + h[p + nx + 1] * s) * t) * unit; };
    const X = (x) => (a + x / kx - .5) * w, Z = (y) => (b + y / ky - .5) * dep, put = (x, y, top = high(x, y)) => v.push(X(x), top, Z(y)), edge = new Uint8Array(nx * ny);
    lines.forEach((l, no) => l.forEach((p, i) => {
      const o = l[(i + 1) % l.length], n = Math.max(1, Math.ceil(Math.hypot(o[0] - p[0], o[1] - p[1])));
      for (let m = 0; m < n; m++) {
        const e = [p[0] + (o[0] - p[0]) * m / n, p[1] + (o[1] - p[1]) * m / n], g = [p[0] + (o[0] - p[0]) * (m + 1) / n, p[1] + (o[1] - p[1]) * (m + 1) / n];
        put(...e, y0); put(...g); put(...g, y0); put(...e, y0); put(...e); put(...g);
        for (let u = 0; u <= 1; u += .05) { const q = Math.floor(e[1] + (g[1] - e[1]) * u) * nx + Math.floor(e[0] + (g[0] - e[0]) * u); if (q >= 0) edge[q] = Math.max(edge[q], no ? 1 : 2); }
      }
    }));
    const cut = (l, n, s, k) => { const out = []; l.forEach((p, i) => { const o = l[(i + 1) % l.length], u = (p[n] - k) * s, t = (o[n] - k) * s; if (u >= 0) out.push(p); if (u * t < 0) { const f = u / (u - t); out.push([p[0] + (o[0] - p[0]) * f, p[1] + (o[1] - p[1]) * f]); } }); return out; };
    for (let j = 0; j < ny - 1; j++) {
      const on = []; for (const l of lines) l.forEach((p, i) => { const o = l[(i + 1) % l.length], y = j + .5; if ((p[1] > y) !== (o[1] > y)) on.push(p[0] + (y - p[1]) / (o[1] - p[1]) * (o[0] - p[0])); }); on.sort((s, t) => s - t);
      let row = null;
      for (let i = 0; i < nx - 1; i++) {
        if (edge[j * nx + i] === 2) {
          row ||= cut(cut(lines[0], 1, 1, j), 1, -1, j + 1); const l = cut(cut(row, 0, 1, i), 0, -1, i + 1); if (l.length < 3) continue;
          for (const t of T.ShapeUtils.triangulateShape(l.map((p) => new T.Vector2(...p)), [])) for (const n of [t[0], t[2], t[1]]) put(...l[n]);
        } else { let in1 = false; for (const x of on) if (x < i + .5) in1 = !in1; if (in1) { put(i, j); put(i, j + 1); put(i + 1, j + 1); put(i, j); put(i + 1, j + 1); put(i + 1, j); } }
      }
    }
  };
  const city = (list) => {
    const v = [];
    for (const q of list) {
      const rings = q.rings.map((l) => l.map(([la, lo]) => frac(la, lo)));
      if (rings[0].some(([x, y]) => x < 0 || y < 0 || x > 1 || y > 1)) continue;
      const feet = rings[0].map(([x, y]) => at(x, y)), low = Math.min(...feet), mid = feet.reduce((a, b) => a + b, 0) / feet.length, y0 = q.low ? mid + q.low * unit : low, y1 = mid + q.h * unit;
      if (q.roof) { shaped(q, rings, low, mid, v); continue; }
      const flat = rings.map((l) => l.map(([x, y]) => new T.Vector2((x - .5) * w, (y - .5) * dep))), all = flat.flat();
      for (const t of T.ShapeUtils.triangulateShape(flat[0], flat.slice(1))) for (const i of [t[0], t[2], t[1]]) v.push(all[i].x, y1, all[i].y);
      for (const l of flat) l.forEach((a, i) => { const b = l[(i + 1) % l.length]; v.push(a.x, y0, a.y, b.x, y1, b.y, b.x, y0, b.y, a.x, y0, a.y, a.x, y1, a.y, b.x, y1, b.y); });
    }
    const m = new T.BufferGeometry(); m.setAttribute("position", new T.Float32BufferAttribute(v, 3)); m.computeVertexNormals();
    return m;
  };
  const rim = [], side = [], ix = [], edge = (i, j) => { const q = j * NX + i; rim.push([P.getX(q), P.getY(q), P.getZ(q)]); };      // the cut edge of the block
  for (let i = 0; i < NX; i++) edge(i, NY - 1);
  for (let j = NY - 1; j >= 0; j--) edge(NX - 1, j);
  for (let i = NX - 1; i >= 0; i--) edge(i, 0);
  for (let j = 0; j < NY; j++) edge(0, j);
  rim.forEach(([x, y, z], i) => { side.push(x, y, z, x, -1.5 / auto, z); if (i) ix.push(2 * i - 2, 2 * i - 1, 2 * i, 2 * i, 2 * i - 1, 2 * i + 1); });
  const wall = new T.BufferGeometry(); wall.setAttribute("position", new T.Float32BufferAttribute(side, 3)); wall.setIndex(ix);
  block.add(new T.Mesh(wall, new T.MeshBasicMaterial({ color: "#1d2a35", side: T.DoubleSide })));

  const face1 = (x, y) => {                                 // height of the drawn land itself: its triangles, which cut across the rounder at()
    const u = Math.min(1, Math.max(0, x)) * (NX - 1), v = Math.min(1, Math.max(0, y)) * (NY - 1), i = Math.min(NX - 2, Math.floor(u)), j = Math.min(NY - 2, Math.floor(v)), a = u - i, b = v - j, q = j * NX + i;
    const h = a + b <= 1 ? H[q] + a * (H[q + 1] - H[q]) + b * (H[q + NX] - H[q]) : H[q + NX + 1] + (1 - a) * (H[q + NX] - H[q + NX + 1]) + (1 - b) * (H[q + 1] - H[q + NX + 1]);
    return (h - lo) * unit;
  };
  // How high the camera has to stay: a smooth sheet over the hills, sloping off outside the block, so that it never goes through the ground.
  const FX = 64, FY = Math.max(8, Math.min(256, Math.round(FX * dep / w))), top = new Float32Array(FX * FY), roof = new Float32Array(FX * FY);
  const about = (src, q, n, f) => { const i = q % FX, j = (q - i) / FX; for (let b = Math.max(0, j - n); b <= Math.min(FY - 1, j + n); b++) for (let a = Math.max(0, i - n); a <= Math.min(FX - 1, i + n); a++) f(src[b * FX + a]); };
  for (let j = 0; j < NY; j++) for (let i = 0; i < NX; i++) { const q = Math.round(j / (NY - 1) * (FY - 1)) * FX + Math.round(i / (NX - 1) * (FX - 1)); top[q] = Math.max(top[q], (H[j * NX + i] - lo) * unit); }
  const most = top.map((_, q) => { let m = 0; about(top, q, 1, (h) => { m = Math.max(m, h); }); return m; });
  for (let q = 0; q < roof.length; q++) { let sum = 0, n = 0; about(most, q, 1, (h) => { sum += h; n++; }); roof[q] = sum / n; }
  const floor = (X, Z) => {
    const u = Math.min(1, Math.max(0, X / w + .5)) * (FX - 1), v = Math.min(1, Math.max(0, Z / dep + .5)) * (FY - 1), i = Math.min(FX - 2, Math.floor(u)), j = Math.min(FY - 2, Math.floor(v)), a = u - i, b = v - j, q = j * FX + i;
    const out = Math.hypot(Math.max(0, Math.abs(X) - w / 2), Math.max(0, Math.abs(Z) - dep / 2));
    return ((roof[q] * (1 - a) + roof[q + 1] * a) * (1 - b) + (roof[q + FX] * (1 - a) + roof[q + FX + 1] * a) * b) * ex + 1.2 * close - 1.5 * out;
  };

  const lay1 = (list) => {                                  // each on the land's own triangles, so that it lies on them exactly, with a picture of its own that stays sharp close up
    for (const m of sheets.splice(0)) { block.remove(m); m.geometry.dispose(); m.material.map.dispose(); m.material.dispose(); }
    for (const q of list || []) {
      const { canvas, bounds } = zone(q, o.color), [x0, y0, x1, y1] = frame4(bounds), low = (v, n) => Math.max(0, Math.min(n - 2, Math.floor(v * (n - 1)))), up = (v, n) => Math.max(1, Math.min(n - 1, Math.ceil(v * (n - 1))));
      const i0 = low(x0, NX), i1 = up(x1, NX), j0 = low(y0, NY), j1 = up(y1, NY), nx = i1 - i0 + 1, at3 = [], up3 = [], uv = [], ix = [], M = geo.attributes.normal;
      for (let j = j0; j <= j1; j++) for (let i = i0; i <= i1; i++) {
        const k = j * NX + i, a = (j - j0) * nx + i - i0;
        at3.push(P.getX(k), P.getY(k), P.getZ(k)); up3.push(M.getX(k), M.getY(k), M.getZ(k)); uv.push((i / (NX - 1) - x0) / (x1 - x0), 1 - (j / (NY - 1) - y0) / (y1 - y0));
        if (i < i1 && j < j1) ix.push(a, a + nx, a + 1, a + nx, a + nx + 1, a + 1);
      }
      const a = new T.BufferGeometry(); a.setIndex(ix);
      a.setAttribute("position", new T.Float32BufferAttribute(at3, 3)); a.setAttribute("normal", new T.Float32BufferAttribute(up3, 3)); a.setAttribute("uv", new T.Float32BufferAttribute(uv, 2));
      const t = new T.CanvasTexture(canvas); t.colorSpace = T.SRGBColorSpace; t.anisotropy = tex.anisotropy;
      const m = new T.Mesh(a, new T.MeshLambertMaterial({ map: t, transparent: true, opacity: .8, depthWrite: false }));
      m.visible = scored; m.renderOrder = .5; block.add(m); sheets.push(m);
    }
  };
  lay1(o.patches);

  const over = .06 * Math.max(.35, close);                  // lines lie this far over the land
  let ex = auto, due = 3, live = true, here = null;
  const redraw = () => { due = 3; };
  const mark = (p, cls, color) => {
    const [x, y] = frac(p.lat, p.lon), m = new T.Group(), y0 = at(x, y), live = p.spot || p.summit || p.sea;
    const ring = new T.Mesh(new T.RingGeometry(.9, 1.4, 36), new T.MeshBasicMaterial({ color, side: T.DoubleSide, transparent: true, opacity: .9, depthTest: false })); ring.rotation.x = -Math.PI / 2;
    const pole = new T.Mesh(new T.CylinderGeometry(.11, .11, 7, 8), new T.MeshBasicMaterial({ color })); pole.position.y = 3.5;
    if (!p.mini) m.add(ring, pole); m.position.set((x - .5) * w, y0 * ex + .15, (y - .5) * dep); scene.add(m);
    const e = document.createElement(live ? "button" : "b"); e.className = `tag3d ${cls}${p.mini ? " tri" : ""}`; e.textContent = p.text; if (p.tip) { e.title = p.tip; e.setAttribute("aria-label", p.tip); } box.append(e);
    if (live) e.onclick = () => { drop(null); o.pick(p); };
    return { p, m, e, y0 };
  };
  const erase = (q) => { scene.remove(q.m); q.m.traverse((c) => { c.geometry?.dispose(); c.material?.dispose(); }); q.e.remove(); };
  const pin = (p) => mark(p, p.kind || "", { bad: "#e0385c", road: "#f0a63a", trail: "#5ec8d8", low: "#e8edf1", sea: "#4f9fee", "ab ab-a": "#d38cff", "ab ab-b": "#5ec8d8" }[p.kind] || "#ffffff"), marks = o.pins.map(pin);
  let two = [];                                            // the two spots being compared
  const drop = (p) => { if (here) { erase(here); marks.splice(marks.indexOf(here), 1); here = null; } if (p) marks.push(here = mark(p, "here", "#7dff9b")); redraw(); };
  // Which way the targets lie. One target gets a long level arrow on the best spot's pole, clear of the land under it; several get a short one each at the edge.
  const arrows = (pins, aims) => aims.map(({ deg, text, line }) => {
    const s = Math.sin(deg * Math.PI / 180), c = -Math.cos(deg * Math.PI / 180), one = line && pins[0], from = one ? frac(one.lat, one.lon) : [.5, .5], long = one ? 24 : 8, g = new T.Group();
    let x0 = (from[0] - .5) * w, z0 = (from[1] - .5) * dep;
    if (!one) { const t = 1.5 + Math.min(w / 2 / Math.abs(s || 1e-9), dep / 2 / Math.abs(c || 1e-9)); x0 = s * t; z0 = c * t; }
    const part = (geo, y) => {
      for (const more of [0, .16]) {                        // a dark copy, a little larger and inside out, makes the outline
        const m = new T.Mesh(geo(more), more ? new T.MeshBasicMaterial({ color: "#0b1219", side: T.BackSide }) : new T.MeshLambertMaterial({ color: "#f0a63a", emissive: "#7a4a08" }));
        m.position.y = y; g.add(m);
      }
    };
    part((e) => new T.CylinderGeometry(.4 + e, .4 + e, long - 4 + 2 * e, 20), (long - 4) / 2); part((e) => new T.ConeGeometry(1.4 + 2 * e, 4 + 3 * e, 28), long - 2);
    g.quaternion.setFromUnitVectors(new T.Vector3(0, 1, 0), new T.Vector3(s, 0, c)); scene.add(g);
    const stem = new T.Mesh(new T.CylinderGeometry(.13, .13, 1, 8), new T.MeshBasicMaterial({ color: "#f0a63a" })); stem.visible = !!one; scene.add(stem);
    const e = document.createElement("b"); e.className = "tag3d aim"; e.textContent = text; box.append(e);
    return { g, stem, e, tail: new T.Vector3(), tip: new T.Vector3(), rise(v) {
      let y = 1.2;
      if (one) {
        const base = at(...from) * v; y = base + 5;
        for (let k = 0; k <= long + 2; k++) { const X = (x0 + s * k) / w + .5, Z = (z0 + c * k) / dep + .5; if (X >= 0 && X <= 1 && Z >= 0 && Z <= 1) y = Math.max(y, at(X, Z) * v + 2); }
        stem.scale.y = y - base; stem.position.set(x0, (y + base) / 2, z0);
      }
      g.position.set(x0, y, z0); this.tail.set(x0, y, z0); this.tip.set(x0 + s * (long + .8), y, z0 + c * (long + .8));
    } };
  });
  const unaim = (a) => { for (const q of [a.g, a.stem]) { scene.remove(q); q.traverse((c) => { c.geometry?.dispose(); c.material?.dispose(); }); } a.e.remove(); };
  let aims = arrows(o.pins, o.aims);
  const height = (v) => { ex = v; block.scale.y = v; for (const q of marks) q.m.position.y = q.y0 * v + .15; for (const a of aims) a.rise(v); for (const l of [...ways, ...rims, ...border]) l.position.y = over / v; redraw(); };
  height(auto);
  const sides = [["N", 0, -1], ["E", 1, 0], ["S", 0, 1], ["W", -1, 0]].map(([t, x, z]) => {
    const e = document.createElement("b"); e.className = "side3d" + (t === "N" ? " n" : ""); e.textContent = t; box.append(e);
    return { e, at: new T.Vector3(x * (w / 2 + 4), 0, z * (dep / 2 + 4)) };
  });

  const start = (glide) => {                                // the whole block in view, from the south
    const tall = span * unit * auto, a = Math.max(.4, box.clientWidth / Math.max(1, box.clientHeight)), far = Math.max(w / 2 / a, dep * .42) / Math.tan(21 * Math.PI / 180) * 1.05 + dep * .2 + tall * .5;
    const to = new T.Vector3(0, tall * .4, 0), from = new T.Vector3(0, tall * .4 + far * .57, far * .82); ctl.maxDistance = far * 2.2;
    if (glide) { fly(to, from); return; }
    ctl.target.copy(to); cam.position.copy(from);
    haze = [far * 1.7, far * 4]; scene.fog ??= new T.Fog(SKY, ...haze); ctl.update(); redraw();
  };
  let BW = 1, BH = 1, less = 1;                              // less: the share of the pixels to draw, each way
  const size = () => {
    BW = Math.max(1, box.clientWidth); BH = Math.max(1, box.clientHeight);
    R.setPixelRatio(Math.min(2, devicePixelRatio, Math.sqrt(4e6 / (BW * BH))) * less); R.setSize(BW, BH); cam.aspect = BW / BH; cam.updateProjectionMatrix();
    R.render(scene, cam); redraw();                         // at once, because a new size empties the canvas
  };
  const watch = new ResizeObserver(size); watch.observe(box); size(); start();

  // The mouse wheel moves in notches, so the view glides to where they add up to. Pinching and the rest are left to the controls.
  let zoom = 0, held = 0, flight = null;
  const arm = new T.Vector3();
  box.addEventListener("wheel", wheel, { passive: false, capture: true });      // on the whole view, so that a label under the pointer is not in the way
  function wheel(e) {
    if (e.target !== R.domElement && !e.target.closest(".tag3d, .side3d, .sign")) return;
    e.preventDefault(); e.stopImmediatePropagation(); flight = null;
    if (held) return;
    const by = e.deltaY * (e.deltaMode === 1 ? 33 : e.deltaMode === 2 ? 500 : 1);
    zoom = Math.max(-1.5, Math.min(1.5, zoom + Math.max(-240, Math.min(240, by)) * (e.ctrlKey ? .01 : .0007)));
  }
  R.domElement.addEventListener("keydown", (e) => {
    if (e.key.startsWith("Arrow")) { flight = null; redraw(); }
    const by = { "+": -1, "=": -1, "-": 1, _: 1 }[e.key];
    if (by && !e.ctrlKey && !e.metaKey) { e.preventDefault(); flight = null; zoom = Math.max(-1.5, Math.min(1.5, zoom + by * .17)); redraw(); }
  });
  const press = () => { held++; flight = null; }, lift = () => { held = Math.max(0, held - 1); };
  R.domElement.addEventListener("pointerdown", press);
  for (const t of ["pointerup", "pointercancel"]) addEventListener(t, lift);
  /** Glide there instead of jumping: where to look, and from where. */
  const fly = (to, from) => { zoom = 0; flight = { t: 0, a: ctl.target.clone(), b: to.clone(), c: cam.position.clone().sub(ctl.target), d: from.clone().sub(to) }; redraw(); };
  const soar = (gap) => {
    const f = flight, t = f.t = Math.min(1, f.t + Math.min(50, gap) / 800), s = t * t * (3 - 2 * t), A = new T.Spherical().setFromVector3(f.c), Z = new T.Spherical().setFromVector3(f.d);
    let turn = Z.theta - A.theta; turn -= 2 * Math.PI * Math.round(turn / 2 / Math.PI);      // the short way around
    ctl.target.lerpVectors(f.a, f.b, s);
    arm.setFromSphericalCoords(Math.exp(Math.log(A.radius) * (1 - s) + Math.log(Z.radius) * s), A.phi + (Z.phi - A.phi) * s, A.theta + turn * s);
    cam.position.copy(ctl.target).add(arm);
    if (t === 1) flight = null;
  };

  // Full detail when the view stands still; on a graphics chip that can't keep up, fewer triangles and pixels while it moves.
  const cols = [], rows = [], few = [], STEP = Math.max(NX, NY) > 500 ? 3 : 0;
  let light = false, fewer = geo.index;
  if (STEP) {
    for (let i = 0; i < NX - 1; i += STEP) cols.push(i);
    for (let j = 0; j < NY - 1; j += STEP) rows.push(j);
    cols.push(NX - 1); rows.push(NY - 1);
    for (let j = 1; j < rows.length; j++) for (let i = 1; i < cols.length; i++) { const a = rows[j - 1] * NX + cols[i - 1], b = rows[j] * NX + cols[i - 1], c = rows[j] * NX + cols[i], e = rows[j - 1] * NX + cols[i]; few.push(a, b, e, b, c, e); }
    fewer = new T.BufferAttribute(new Uint32Array(few), 1);
  }
  const full = geo.index, thin = () => { if (light && !sheets.length) geo.setIndex(fewer); };      // the zones' colors lie on the full triangles
  const lighten = () => { if (!light && STEP && !sheets.length) { light = true; thin(); } else if (less > .6) { less *= .75; size(); } };

  const v = new T.Vector3(), seen = new T.Matrix4();
  const place = (e, x, y, shift) => { e.style.transform = `translate(-50%,${shift}) translate(${x}px,${y}px)`; };
  const differs = (most) => cam.matrixWorld.elements.some((e, i) => Math.abs(e - seen.elements[i]) > (i > 11 ? 60 * close : 1) * most);
  let last = 0, moved = 0, moving = false, drawn = 0, late = 0;
  const frame = (now) => {
    if (!live) return;
    requestAnimationFrame(frame);
    const gap = Math.max(1, now - last), part = (r) => 1 - r ** Math.min(12, gap / 16.7); last = now; ctl.dampingFactor = part(.88);      // glide for the same time at any speed
    if (flight) soar(gap);
    else if (zoom) {
      const z = Math.abs(zoom) < .0005 ? zoom : zoom * part(.82); zoom -= z;
      arm.copy(cam.position).sub(ctl.target); arm.setLength(Math.min(ctl.maxDistance, Math.max(ctl.minDistance, arm.length() * Math.exp(z)))).add(ctl.target);
      if (z < 0 && arm.y < floor(arm.x, arm.z)) zoom = 0; else cam.position.copy(arm);      // close enough: the ground is in the way
    }
    ctl.update();
    const X = cam.position.x, Z = cam.position.z, least = floor(X, Z);
    if (cam.position.y < least) { cam.position.y = least; cam.lookAt(ctl.target); }      // never go through the ground
    cam.updateMatrixWorld();
    const still = !differs(1e-7), going = differs(3e-6 * Math.min(100, gap)); seen.copy(cam.matrixWorld);
    if (going) {
      moved = now;
      if (!moving) { moving = true; drawn = late = 0; thin(); }
      else if (gap < 500 && document.hasFocus()) {          // under about 40 pictures a second, most of the time: draw less from here on
        drawn++; if (gap > 25) late++;
        if (drawn >= 30) { if (late > 15) lighten(); drawn = late = 0; }
      }
    } else if (moving && !held && now - moved > 300) { moving = false; if (geo.index !== full) geo.setIndex(full); redraw(); looked(); }
    if (still && --due < 0) return;
    for (const { m, p } of marks) { const t = Math.min(1, cam.position.distanceTo(m.position) / 60); m.scale.setScalar(p.shy ? .6 * t : t); }
    for (const { g, stem } of aims) { const t = Math.min(1, cam.position.distanceTo(g.position) / 45); g.scale.set(t, 1, t); stem.scale.x = stem.scale.z = Math.min(t, cam.position.distanceTo(stem.position) / 45); }
    R.render(scene, cam);
    o.turn((Math.atan2(ctl.target.x - X, Z - ctl.target.z) * 180 / Math.PI + 360) % 360);
    for (const s of sides) { v.copy(s.at).project(cam); s.e.hidden = v.z > 1; place(s.e, (v.x + 1) / 2 * BW, (1 - v.y) / 2 * BH, "-50%"); }
    const off = o.keep.getBoundingClientRect(), home = box.getBoundingClientRect(), left = off.width ? off.left - home.left : BW, low = off.bottom - home.top, high = off.top - home.top;
    const put = [];
    for (const q of marks) {
      v.copy(q.m.position); if (!q.p.mini) v.y += 7 * q.m.scale.y; v.project(cam);
      q.e.hidden = v.z > 1 || Math.abs(v.x) > 1.05 || Math.abs(v.y) > 1.1;
      if (q.e.hidden) continue;
      const Y = (1 - v.y) / 2 * BH;
      let x = (v.x + 1) / 2 * BW, y = (1 - v.y) / 2 * BH; q.wide ||= q.e.offsetWidth;
      if (!q.p.shy && !q.p.mini && x < BW && y > high && y - 20 < low) x = Math.min(x, left - q.wide / 2 - 4);      // beside the world map, not under it
      const over = (p) => Math.abs(p.x - x) < (p.wide + q.wide) / 2 + 2 && Math.abs(p.y - y) < 25;
      if (q.p.mini) { if (put.some((p) => Math.abs(p.x - x) < p.wide / 2 + 6 && y > p.y - 24 && y < p.y + 12) || x + 10 > left && y > high && y - 20 < low) q.e.hidden = true; else place(q.e, x, y, "-60%"); continue; }      // a small triangle on its top, that never pushes a label away
      if (q.p.shy && put.some(over)) { q.e.hidden = true; continue; }      // keeps only its pole, so that dozens of labels don't pile up
      for (const p of put) if (Math.abs(p.x - x) < (p.wide + q.wide) / 2 + 2 && Math.abs(p.y - y) < 25) y = p.y - 25;      // keep labels off each other
      if (q !== here && (Y - y > 110 || (x + q.wide / 2 > left && y > high && y - 20 < low))) { q.e.hidden = true; continue; }      // too far from its pole, or under the world map
      put.push({ x, y, wide: q.wide }); place(q.e, x, y, "-100%");
    }
    for (const a of aims) {                                 // just past the point of the arrow, on the screen, and off the world map and the other labels
      v.copy(a.tail).project(cam); const tx = (v.x + 1) / 2 * BW, ty = (1 - v.y) / 2 * BH, behind = v.z > 1;
      v.copy(a.tip).project(cam); a.e.hidden = v.z > 1 || Math.abs(v.x) > 1.3 || Math.abs(v.y) > 1.15;
      if (a.e.hidden) continue;
      const half = (a.wide ||= a.e.offsetWidth) / 2 + 6; let x = (v.x + 1) / 2 * BW, y = (1 - v.y) / 2 * BH, p = x - tx, q = y - ty; const l = Math.hypot(p, q);
      if (behind || l < 8) { p = 0; q = 1; } else { p /= l; q /= l; }
      const past = Math.min(half / Math.max(Math.abs(p), .01), 18 / Math.max(Math.abs(q), .01));
      y = Math.max(72, Math.min(BH - 48, y + q * past)); x = Math.max(half, Math.min((y < low + 20 ? left : BW) - half, x + p * past));
      for (const u of [...put].sort((c, d) => c.y - d.y)) if (Math.abs(u.x - x) < half + u.wide / 2 && Math.abs(u.y - 12 - y) < 25) y = u.y + 14;
      put.push({ x, y: y + 12, wide: a.wide }); place(a.e, x, y, "-50%");
    }
    board?.place(({ p }) => {                               // signs of trails and camps give way to the scores' labels
      const [x, y] = frac(p.lat, p.lon); if (x < 0 || x > 1 || y < 0 || y > 1) return null;
      v.set((x - .5) * w, at(x, y) * ex, (y - .5) * dep).project(cam);
      return v.z > 1 || Math.abs(v.x) > 1 || Math.abs(v.y) > 1 ? null : { x: (v.x + 1) / 2 * BW, y: (1 - v.y) / 2 * BH - 3 };
    }, put.map((q) => [q.x, q.y, q.wide / 2, 25]));
  };
  requestAnimationFrame(frame);

  // ---------------------------------------------------------------- a click, not a drag, on the ground
  let down = null;
  const ray = new T.Raycaster();
  R.domElement.addEventListener("pointerdown", (e) => { down = e.isPrimary && !e.button ? [e.clientX, e.clientY] : null; });
  R.domElement.addEventListener("pointerup", (e) => {
    if (!down || Math.hypot(e.clientX - down[0], e.clientY - down[1]) > 6) return;
    const c = R.domElement.getBoundingClientRect();
    ray.setFromCamera(new T.Vector2((e.clientX - c.left) / c.width * 2 - 1, 1 - (e.clientY - c.top) / c.height * 2), cam);
    const hit = ray.intersectObject(ground)[0];
    if (!hit) return;
    const near = marks.find((q) => q !== here && !two.includes(q) && Math.hypot(q.m.position.x - hit.point.x, q.m.position.z - hit.point.z) < 1.4 * q.m.scale.x);
    if (near) { drop(null); o.pick(near.p); return; }
    const x = hit.point.x / w + .5, y = hit.point.z / dep + .5, lat = B[3] - y * (B[3] - B[1]), lon = B[0] + x * (B[2] - B[0]);
    const [bw, bs, be, bn] = d.bounds, i = Math.floor((lon - bw) / (be - bw) * d.nx), j = Math.floor((bn - lat) / (bn - bs) * d.ny);
    const c10 = patch?.at(lat, lon) ?? (cells && i >= 0 && j >= 0 && i < d.nx && j < d.ny ? cells[j * d.nx + i] : null), q = { lat, lon, m: at(x, y) / unit + lo, db: c10 === null ? null : c10 / 10 };
    drop({ ...q, text: o.label(q) }); o.pick(q);
  });

  const DRAWN = [[true, 2.4, "#0a1218"], [false, 3.2, "#0a1218"], [true, 1.1, "#e3c08f"], [false, 1.6, "#ffe45c"]];      // dirt tracks or not, width on the screen, color
  const cell = Math.max(w / (NX - 1), dep / (NY - 1)), in1 = (q) => q >= 0 && q <= 1;
  const laid = (to, line) => {                              // a line laid on the land, added to `to` as pairs of points
    let last = null;
    const step = (x, y) => { const p = in1(x) && in1(y) ? [(x - .5) * w, face1(x, y), (y - .5) * dep] : null; if (p && last) to.push(...last, ...p); last = p; };
    line.forEach(([la, lo], i) => {
      const [x, y] = frac(la, lo);
      if (!i) { step(x, y); return; }
      const [x0, y0] = frac(...line[i - 1]), n = Math.min(400, Math.max(1, Math.ceil(Math.hypot((x - x0) * w, (y - y0) * dep) / cell)));
      for (let k = 1; k <= n; k++) step(x0 + (x - x0) * k / n, y0 + (y - y0) * k / n);
    });
    return to;
  };
  let order = 0;
  const lay = (pts, width, color, into = ways, on = ++order) => {                      // as thin close up as far away
    if (!pts.length) return;
    const l = new LineSegments2(new LineSegmentsGeometry().setPositions(pts), new LineMaterial({ color, linewidth: width, transparent: true, depthWrite: false, fog: true }));
    l.renderOrder = on; l.frustumCulled = false; l.position.y = over / ex; block.add(l); into.push(l);
  };
  const lines = (trails, { bands, thin } = {}) => {         // trails in their own colors over thin roads, or roads and trails by score: [color, lines] each
    for (const l of ways) { block.remove(l); l.geometry.dispose(); l.material.dispose(); }
    ways = []; order = 0;
    if (bands) {
      const all = bands.map(([color, list]) => [color, list.reduce(laid, [])]);
      for (const [, pts] of all) lay(pts, 3.6, "#0a1218");
      for (const [color, pts] of all) lay(pts, 2.2, color);
      return;
    }
    for (const [color, list] of thin || []) lay(list.reduce(laid, []), 1.2, color);
    if (trails) {
      const pts = { true: [], false: [] };
      for (const t of trails) laid(pts[t.track], t.line);
      for (const [track, width, color] of DRAWN) lay(pts[track], width, color);
    }
  };

  {
    const pts = rings(d).reduce((to, q) => laid(to, [...q, q[0]]), []);
    lay(pts, 4.5, "#0a1218", border, .6); lay(pts, 2.5, "#f0a63a", border, .7);      // the outline of the area
  }

  const zones = (list) => {
    for (const l of rims.splice(0)) { block.remove(l); l.geometry.dispose(); l.material.dispose(); }
    const pts = list.flat().reduce((to, q) => laid(to, [...q, q[0]]), []);
    lay(pts, 4.5, "#0a1218", rims, 900); lay(pts, 2.5, o.sota, rims, 901); redraw();
  };

  // A sharper photo of the land in view, over the one of the whole block.
  let near = null, nearNo = 0;
  const nearer = (canvas, box) => {
    near = canvas && box; nearNo++;
    let t = null;
    if (canvas) { t = new T.CanvasTexture(canvas); t.flipY = false; t.colorSpace = T.SRGBColorSpace; t.anisotropy = tex.anisotropy; layers.nearAt.value.set(...frame4(box)); }
    swap("nearMap", t); layers.nearOn.value = canvas ? 1 : 0; redraw();
  };
  const closer = async ([W, S, E, N]) => {
    if (!sky) return;
    const m = .12, x = (E - W) * m, y = (N - S) * m, cut = (v, a, b) => Math.min(b, Math.max(a, v)), a = [cut(W - x, B[0], B[2]), cut(S - y, B[1], B[3]), cut(E + x, B[0], B[2]), cut(N + y, B[1], B[3])];
    const wide = (a[2] - a[0]) * k, high = a[3] - a[1], most = Math.max(wide, high), whole = Math.max((B[2] - B[0]) * k, B[3] - B[1]);
    if (!(wide > 0 && high > 0) || most > .6 * whole) { nearNo++; return; }
    if (near && near[0] <= W && near[1] <= S && near[2] >= E && near[3] >= N && Math.max((near[2] - near[0]) * k, near[3] - near[1]) < 1.8 * most) { nearNo++; return; }      // sharp enough already
    const no = ++nearNo; await new Promise((f) => setTimeout(f, 250));
    if (!live || no !== nearNo) return;
    try { const got = await photo(a, Math.max(64, Math.round(PIC * wide / most)), Math.max(64, Math.round(PIC * high / most))); if (live && no === nearNo && sky) nearer(got, a); } catch { /* the wider photo stays */ }
  };

  /** Tells which land is in view, once the view stands still. */
  const looked = () => {
    const eye = cam.position, dir = new T.Vector3(), tops = [];
    const hit = (x, y) => {                                 // where a line of sight meets the land: fractions of the block, and how far away
      dir.set(x, y, .5).unproject(cam).sub(eye).normalize();
      let t = 0, was = 0;
      for (let i = 0; i < 400 && t < ctl.maxDistance * 3; i++) {
        const X = eye.x + dir.x * t, Z = eye.z + dir.z * t, a = X / w + .5, b = Z / dep + .5, up = eye.y + dir.y * t - (in1(a) && in1(b) ? at(a, b) * ex : -1.5);
        if (up <= 0) { const m = (t + was) / 2; return [(eye.x + dir.x * m) / w + .5, (eye.z + dir.z * m) / dep + .5, m]; }
        was = t; t += Math.max(.05, t * .004, up * .4);
      }
      return null;
    };
    const mid = hit(0, -.1) || hit(0, -.5);
    if (!mid) return;
    for (let i = -1; i <= 1; i += .25) for (let j = -1; j <= 1; j += .25) { const p = hit(i, j); if (p && p[2] < 2 * mid[2]) tops.push(p); }
    if (!tops.length) return;
    const lon = (x) => B[0] + x * (B[2] - B[0]), lat = (y) => B[3] - y * (B[3] - B[1]), xs = tops.map((p) => p[0]), ys = tops.map((p) => p[1]);
    const seen = [lon(Math.min(...xs)), lat(Math.max(...ys)), lon(Math.max(...xs)), lat(Math.min(...ys))];
    o.looked?.(seen, [lon(mid[0]), lat(mid[1])], tops.map((p) => [lon(p[0]), lat(p[1])]));
    closer(seen);
  };

  let asked = 0;
  return {
    /** Lay finer scores over a part of the land; null takes them off again. */
    finer(p) {
      patch = p; swap("fineMap", p && grid(p.nx, p.ny, p.cells));
      if (p) layers.fineAt.value.set(...frame4(p.bounds));
      lit(); redraw();
    },
    looked,
    zones,
    face(deg = 0) {                                         // look that way from the same distance and tilt
      const a = cam.position.clone().sub(ctl.target), r = Math.hypot(a.x, a.z), k = deg * Math.PI / 180;
      fly(ctl.target, new T.Vector3(ctl.target.x - r * Math.sin(k), cam.position.y, ctl.target.z + r * Math.cos(k)));
    },
    target(to) {
      cells = to.cells; shade(); lay1(to.patches);
      for (const q of marks.splice(0)) if (q !== here && !two.includes(q)) erase(q);
      marks.push(...to.pins.map(pin)); marks.push(...two); if (here) marks.push(here);
      for (const a of aims) unaim(a);
      aims = arrows(to.pins, to.aims); height(ex);
    },
    land: () => ({
      wide: w / unit, deep: dep / unit, stretch: () => ex,
      async heights([x0, y0, x1, y1], n) {
        const lon = (x) => B[0] + x * (B[2] - B[0]), lat = (y) => B[3] - y * (B[3] - B[1]);
        const q = await heights(d.id, [lon(x0), lat(y1), lon(x1), lat(y0)]).catch((e) => { throw Object.assign(e, { say: e.message }); });
        const out = new Float32Array(n * n);                // the app picks its own number of points
        for (let j = 0; j < n; j++) for (let i = 0; i < n; i++) {
          const u = i / (n - 1) * (q.nx - 1), v = j / (n - 1) * (q.ny - 1), a = Math.min(q.nx - 2, Math.floor(u)), b = Math.min(q.ny - 2, Math.floor(v)), s = u - a, t = v - b, k = b * q.nx + a;
          out[j * n + i] = (q.h[k] * (1 - s) + q.h[k + 1] * s) * (1 - t) + (q.h[k + q.nx] * (1 - s) + q.h[k + q.nx + 1] * s) * t;
        }
        return out;
      },
      frac, ground: (lat, lon) => { const [x, y] = frac(lat, lon); return at(Math.max(0, Math.min(1, x)), Math.max(0, Math.min(1, y))) / unit + lo; },
      outline(width, high) {
        const p = new Path2D();
        for (const q of rings(d)) { q.forEach(([la, lon], i) => { const [x, y] = frac(la, lon); p[i ? "lineTo" : "moveTo"](x * width, y * high); }); p.closePath(); }
        return p;
      },
    }),
    auto, height,
    trails(m, data, bands) { board?.free(); board = null; lines(data?.trails, bands || {}); if (data) board = m.board(box, m.signs(data)); redraw(); },
    scores(on) { scored = on; for (const m of sheets) m.visible = on; lit(); redraw(); },
    async satellite(on) {
      const n = ++asked, got = on ? await photo(B, pic.width, pic.height) : null;
      if (!live || n !== asked) return;
      sky = got; paint(); tex.needsUpdate = true; lit(); nearer(null);
      if (day !== night) day.dispose();
      day = night; scene.fog.color.set(SKY); [scene.fog.near, scene.fog.far] = haze;
      if (on) {                                             // a daylight sky with it
        const c = document.createElement("canvas"), q = c.getContext("2d"), f = q.createLinearGradient(0, 0, 0, 256); c.width = 2; c.height = 256;
        for (const [at, color] of [[0, "#2f6db3"], [.55, "#a9c9e4"], [1, "#c9dbe8"]]) f.addColorStop(at, color);
        q.fillStyle = f; q.fillRect(0, 0, 2, 256);
        day = new T.CanvasTexture(c); day.colorSpace = T.SRGBColorSpace; scene.fog.color.set("#a9c9e4"); scene.fog.near = haze[0] * 1.3; scene.fog.far = haze[1] * 1.5;
      }
      scene.background = day; dome.intensity = on ? 2.5 : 2.1; redraw(); if (on) looked();
    },
    /** Buildings standing on the land, from buildings.js; null takes them away. They stretch with it. */
    buildings(list) {
      if (town) { block.remove(town); town.geometry.dispose(); town.material.dispose(); town = null; }
      if (list?.length) { town = new T.Mesh(city(list), new T.MeshLambertMaterial({ color: "#d5d9dc", side: T.DoubleSide })); block.add(town); }
      redraw();
    },
    pair(to) { for (const q of two) { erase(q); marks.splice(marks.indexOf(q), 1); } two = to.map(pin); marks.push(...two); redraw(); },      // A and B, the spots being compared
    unmark() { drop(); },                                   // takes the mark on the clicked place away
    say(text) { if (here) { here.e.textContent = text; here.wide = 0; redraw(); } },      // the label of the place last clicked
    /** Where the view is from, or put it back there. */
    eye(e) { if (!e) return { to: ctl.target.toArray(), from: cam.position.toArray(), tall: ex }; flight = null; zoom = 0; ctl.target.fromArray(e.to); cam.position.fromArray(e.from); ctl.update(); redraw(); },
    north: () => start(true),
    look(lat, lon, wide = 0) {                                        // go close to a spot, keeping the direction of view
      const [x, y] = frac(lat, lon), to = v.set((x - .5) * w, at(x, y) * ex, (y - .5) * dep).clone(), a = cam.position.clone().sub(ctl.target);
      if (wide) { const flat = Math.hypot(a.x, a.z) || 1; a.y = Math.max(a.y, .7 * flat); }      // down onto a place this many meters across, so that it fills a good part of the view
      a.setLength(Math.min(a.length(), wide ? Math.max(6 * close, 2.6 * wide * unit) : Math.min(38, Math.max(8 * close, 5000 * unit)))); drop(null); fly(to, a.add(to));
    },
    free() {
      live = false; board?.free(); for (const t of ["pointerup", "pointercancel"]) removeEventListener(t, lift); lines(null); zones([]); lay1([]); for (const l of border) { l.geometry.dispose(); l.material.dispose(); } if (day !== night) day.dispose(); for (const a of aims) unaim(a); watch.disconnect(); ctl.dispose(); box.removeEventListener("wheel", wheel, { capture: true });
      town?.geometry.dispose(); town?.material.dispose();
      for (const q of marks) erase(q);
      for (const s of sides) s.e.remove();
      geo.dispose(); wall.dispose(); tex.dispose(); for (const n of ["nearMap", "tintMap", "fineMap", "maskMap"]) swap(n); clear.dispose(); ground.material.dispose(); R.dispose(); R.forceContextLoss(); R.domElement.remove();
    },
  };
}
