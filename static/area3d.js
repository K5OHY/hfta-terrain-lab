// 3D view of a finished area: its elevation with the scores laid over it, and the best and worst spots.
import * as T from "./vendor/three/three.module.min.js";
import { OrbitControls } from "./vendor/three/OrbitControls.js";
import { LineSegments2 } from "./vendor/three/LineSegments2.js";
import { LineSegmentsGeometry } from "./vendor/three/LineSegmentsGeometry.js";
import { LineMaterial } from "./vendor/three/LineMaterial.js";

const PIC = 2048;                                          // width of the picture on the ground, in pixels
const PLAIN = [[0, 74, 92, 84], [.35, 108, 116, 92], [.7, 142, 130, 108], [1, 186, 180, 168]];      // drawn land, low to high
const SKY = "#0e151c";

const rings = (d) => (typeof d.ring[0][0] === "number" ? [d.ring] : d.ring);      // a park can have several outlines, with holes and islands

/** Elevation of the area and a margin around it, or of the box [west, south, east, north], from the app: {bounds, nx, ny, h}. */
async function heights(id, box) {
  const r = await fetch(`/api/area/${id}/heights` + (box ? `?box=${box}` : ""));
  if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || "The elevation couldn't be read.");
  return { bounds: r.headers.get("X-Bounds").split(",").map(Number), nx: Number(r.headers.get("X-Columns")), ny: Number(r.headers.get("X-Rows")), h: new Float32Array(await r.arrayBuffer()) };
}

/** Satellite photo of these bounds, put together from map tiles. */
async function photo([W, S, E, N], width, height) {
  const z = Math.max(1, Math.min(18, Math.round(Math.log2(360 / (E - W) * width / 256)))), n = 2 ** z * 256;
  const px = (lo) => (lo + 180) / 360 * n, py = (la) => (1 - Math.asinh(Math.tan(la * Math.PI / 180)) / Math.PI) / 2 * n;
  const x0 = Math.floor(px(W) / 256), x1 = Math.floor(px(E) / 256), y0 = Math.floor(py(N) / 256), y1 = Math.floor(py(S) / 256);
  const all = document.createElement("canvas"), g = all.getContext("2d"), jobs = [];
  all.width = (x1 - x0 + 1) * 256; all.height = (y1 - y0 + 1) * 256;
  for (let x = x0; x <= x1; x++) for (let y = y0; y <= y1; y++) jobs.push((async () => {
    const r = await fetch(`https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/${z}/${y}/${x}`);
    if (!r.ok) throw new Error("no photo");
    g.drawImage(await createImageBitmap(await r.blob()), (x - x0) * 256, (y - y0) * 256);
  })());
  await Promise.all(jobs);
  const out = document.createElement("canvas"), q = out.getContext("2d");
  out.width = width; out.height = height;
  for (let j = 0; j < height; j += 8) {                     // map tiles stretch toward the poles; strips this thin are straight enough
    const k = Math.min(8, height - j), a = py(N - (N - S) * j / height) - y0 * 256, b = py(N - (N - S) * (j + k) / height) - y0 * 256;
    q.drawImage(all, px(W) - x0 * 256, a, px(E) - px(W), b - a, 0, j, width, k);
  }
  return out;
}

/**
 * Draw area `d` into `box`. o: {color(dB) -> [r, g, b], pins: [{lat, lon, text, kind: "bad", "road", "trail", "sota" or none, spot, shy: true to hide its label where it's in the way}],
 * pick(place): called with a pin, or with {lat, lon, m: elevation in meters, db: score or null} for a click on the ground}.
 * o.patches: [{bounds: [west, south, east, north], nx, ny, cells}], small grids of scores on the land, for the activation zones in SOTA mode.
 * o.aims: [{deg, text, line}], headings to point out: line for one long arrow from the best spot, else a short one at the edge.
 * o.keep: an element their labels stay off. o.turn(deg): called with the way the view faces.
 * Returns {face(deg): turn that way, target({cells, patches, pins, aims}): the same view scored toward somewhere else, land(): the land itself, for stl.js, auto, height(k), scores(on), satellite(on), trails(module, data, bands) with either left out, bands: roads and trails by score, zones(list of rings): outlines on the land, say(text), north(), look(lat, lon, meters across to fit), free()}.
 */
export async function open(box, d, o) {
  const { bounds: B, nx: NX, ny: NY, h: H } = await heights(d.id);
  const k = Math.cos((B[1] + B[3]) / 2 * Math.PI / 180), w = 100, dep = w * (B[3] - B[1]) / ((B[2] - B[0]) * k), unit = w / ((B[2] - B[0]) * 111320 * k);
  let lo = Infinity, hi = -Infinity;
  for (const v of H) { lo = Math.min(lo, v); hi = Math.max(hi, v); }
  const span = Math.max(1, hi - lo), big = Math.max(w, dep), auto = Math.min(4, Math.max(1, .1 * big / (span * unit)));
  const at = (x, y) => {                                    // height in scene units at a fraction of the block, before stretching
    const u = Math.min(1, Math.max(0, x)) * (NX - 1), v = Math.min(1, Math.max(0, y)) * (NY - 1), i = Math.min(NX - 2, Math.floor(u)), j = Math.min(NY - 2, Math.floor(v)), a = u - i, b = v - j, q = j * NX + i;
    return ((H[q] * (1 - a) + H[q + 1] * a) * (1 - b) + (H[q + NX] * (1 - a) + H[q + NX + 1] * a) * b - lo) * unit;
  };
  const frac = (lat, lon) => [(lon - B[0]) / (B[2] - B[0]), (B[3] - lat) / (B[3] - B[1])];

  // ---------------------------------------------------------------- the picture on the ground
  const pic = document.createElement("canvas"), g = pic.getContext("2d");
  let bare = null, patch = null;                            // the same picture without scores, and the finer ones to lay over it (sharp.js)
  pic.width = dep > w ? Math.round(PIC * w / dep) : PIC;
  pic.height = dep > w ? PIC : Math.round(PIC * dep / w);
  const small = (nx, ny, rgba) => {
    const c = document.createElement("canvas"); c.width = nx; c.height = ny;
    const q = c.getContext("2d"), im = q.createImageData(nx, ny);
    for (let i = 0; i < nx * ny; i++) { const v = rgba(i); if (v) im.data.set(v, 4 * i); }
    q.putImageData(im, 0, 0); return c;
  };
  const land = small(NX, NY, (i) => {
    const t = (H[i] - lo) / span, n = Math.max(1, PLAIN.findIndex((p) => p[0] >= t)), a = PLAIN[n - 1], b = PLAIN[n], f = (t - a[0]) / (b[0] - a[0]);
    return [1, 2, 3].map((c) => a[c] + (b[c] - a[c]) * f).concat(255);
  });
  let cells = o.cells;                                     // none on a map without scores
  const shade = () => cells && small(d.nx, d.ny, (i) => (cells[i] === null ? null : [...o.color(cells[i] / 10), 255]));
  let tint = shade();
  let sky = null, scored = true, sheets = [];                // sheets: the scores of each activation zone, laid on the land
  let ways = [], rims = [], board = null;                              // trails, and the signs of camps and peaks (trails.js), while they are shown
  const paint = () => {
    g.globalAlpha = 1; g.imageSmoothingEnabled = true; g.imageSmoothingQuality = "high";
    g.drawImage(sky || land, 0, 0, pic.width, pic.height);
    const [x0, y0] = frac(d.bounds[3], d.bounds[0]), [x1, y1] = frac(d.bounds[1], d.bounds[2]);
    if (bare) { bare.getContext("2d").drawImage(pic, 0, 0); edge1(bare.getContext("2d")); fine.bareMap.value.needsUpdate = true; }
    if (scored && tint) { g.globalAlpha = sky ? .5 : .75; g.drawImage(tint, x0 * pic.width, y0 * pic.height, (x1 - x0) * pic.width, (y1 - y0) * pic.height); g.globalAlpha = 1; }
    edge1(g);
    lit();
  };
  const lit = () => { fine.fineAlpha.value = scored && patch ? (sky ? .5 : .75) : 0; };
  const edge1 = (g) => {                                    // the outline of the area
    g.beginPath(); for (const q of rings(d)) { q.forEach(([la, lon], i) => { const [x, y] = frac(la, lon); g[i ? "lineTo" : "moveTo"](x * pic.width, y * pic.height); }); g.closePath(); }
    g.lineWidth = 5; g.strokeStyle = "#f0a63a"; g.stroke();
  };
  const fine = { fineMap: { value: null }, bareMap: { value: null }, fineAt: { value: new T.Vector4(0, 0, 1, 1) }, fineAlpha: { value: 0 } };
  paint();

  // ---------------------------------------------------------------- the scene
  const R = new T.WebGLRenderer({ antialias: true, powerPreference: "high-performance" }), scene = new T.Scene(), cam = new T.PerspectiveCamera(42, 1, .3, 2000);
  box.append(R.domElement);
  const ctl = new OrbitControls(cam, R.domElement);
  ctl.maxPolarAngle = 1.5; ctl.minDistance = 4; ctl.enableDamping = true;
  scene.background = new T.Color(SKY);
  scene.add(new T.HemisphereLight("#dfeaf2", "#39424a", 2.1));
  const sun = new T.DirectionalLight("#fff1d8", 2.2); sun.position.set(-60, 70, -50); scene.add(sun);
  const tex = new T.CanvasTexture(pic); tex.colorSpace = T.SRGBColorSpace; tex.anisotropy = Math.min(8, R.capabilities.getMaxAnisotropy());
  const block = new T.Group(); scene.add(block);            // stretched in y by the height slider
  const geo = new T.PlaneGeometry(w, dep, NX - 1, NY - 1); geo.rotateX(-Math.PI / 2);
  const P = geo.attributes.position;
  for (let i = 0; i < P.count; i++) P.setY(i, (H[i] - lo) * unit);
  geo.computeVertexNormals();
  const skin = new T.MeshLambertMaterial({ map: tex, polygonOffset: true, polygonOffsetFactor: 2, polygonOffsetUnits: 2 });
  skin.onBeforeCompile = (s) => {                           // where finer scores are known they take the place of the ones in the picture, which leaves the outline alone
    Object.assign(s.uniforms, fine);
    s.fragmentShader = "uniform sampler2D fineMap, bareMap; uniform vec4 fineAt; uniform float fineAlpha;\nvec3 seen(vec3 c) { return mix(c * 12.92, 1.055 * pow(c, vec3(1. / 2.4)) - .055, step(.0031308, c)); }\nvec3 light(vec3 c) { return mix(c / 12.92, pow((c + .055) / 1.055, vec3(2.4)), step(.04045, c)); }\n" + s.fragmentShader.replace("#include <map_fragment>", `#include <map_fragment>
      vec2 part = (vec2(vMapUv.x, 1. - vMapUv.y) - fineAt.xy) / (fineAt.zw - fineAt.xy);
      if (fineAlpha > 0. && part.x >= 0. && part.y >= 0. && part.x < 1. && part.y < 1.) {
        vec4 f = texture2D(fineMap, part); vec3 under = texture2D(bareMap, vMapUv).rgb;
        if (distance(under, diffuseColor.rgb) > .002) diffuseColor.rgb = light(seen(under) * (1. - f.a * fineAlpha) + f.rgb * fineAlpha);      // equal: the outline
      }`);
  };
  const ground = new T.Mesh(geo, skin); block.add(ground);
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
  const lay1 = (list) => {                                  // each on a small mesh of its own, so that it stays sharp close up
    for (const m of sheets.splice(0)) { block.remove(m); m.geometry.dispose(); m.material.map.dispose(); m.material.dispose(); }
    for (const q of list || []) {
      const [x0, y0] = frac(q.bounds[3], q.bounds[0]), [x1, y1] = frac(q.bounds[1], q.bounds[2]), n = (a) => Math.max(4, Math.min(120, Math.ceil(a))), up = .06 * w / (NX - 1);
      const a = new T.PlaneGeometry((x1 - x0) * w, (y1 - y0) * dep, n(6 * (x1 - x0) * NX), n(6 * (y1 - y0) * NY)); a.rotateX(-Math.PI / 2);
      const V = a.attributes.position, X = ((x0 + x1) / 2 - .5) * w, Z = ((y0 + y1) / 2 - .5) * dep;
      for (let i = 0; i < V.count; i++) V.setXYZ(i, V.getX(i) + X, face1((V.getX(i) + X) / w + .5, (V.getZ(i) + Z) / dep + .5) + up, V.getZ(i) + Z);
      a.computeVertexNormals();
      const t = new T.CanvasTexture(small(q.nx, q.ny, (i) => (q.cells[i] === null ? null : [...o.color(q.cells[i] / 10), 255])));
      t.colorSpace = T.SRGBColorSpace; t.magFilter = T.NearestFilter; t.generateMipmaps = false; t.minFilter = T.LinearFilter;
      const m = new T.Mesh(a, new T.MeshLambertMaterial({ map: t, transparent: true, opacity: .85, depthWrite: false, polygonOffset: true, polygonOffsetFactor: -4, polygonOffsetUnits: -16 }));
      m.visible = scored; m.renderOrder = .5; block.add(m); sheets.push(m);
    }
  };
  lay1(o.patches);

  let ex = auto, due = 3, live = true, here = null;
  const redraw = () => { due = 3; };
  const mark = (p, cls, color) => {
    const [x, y] = frac(p.lat, p.lon), m = new T.Group(), y0 = at(x, y);
    const ring = new T.Mesh(new T.RingGeometry(.9, 1.4, 36), new T.MeshBasicMaterial({ color, side: T.DoubleSide, transparent: true, opacity: .9, depthTest: false })); ring.rotation.x = -Math.PI / 2;
    const pole = new T.Mesh(new T.CylinderGeometry(.11, .11, 7, 8), new T.MeshBasicMaterial({ color })); pole.position.y = 3.5;
    m.add(ring, pole); m.position.set((x - .5) * w, y0 * ex + .15, (y - .5) * dep); scene.add(m);
    const e = document.createElement(p.spot || p.summit ? "button" : "b"); e.className = "tag3d " + cls; e.textContent = p.text; box.append(e);
    if (p.spot || p.summit) e.onclick = () => { drop(null); o.pick(p); };
    return { p, m, e, y0 };
  };
  const erase = (q) => { scene.remove(q.m); q.m.traverse((c) => { c.geometry?.dispose(); c.material?.dispose(); }); q.e.remove(); };
  const pin = (p) => mark(p, p.kind || "", { bad: "#e0385c", road: "#f0a63a", trail: "#5ec8d8", sota: o.sota }[p.kind] || "#ffffff"), marks = o.pins.map(pin);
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
  const height = (v) => { ex = v; block.scale.y = v; for (const q of marks) q.m.position.y = q.y0 * v + .15; for (const a of aims) a.rise(v); for (const l of [...ways, ...rims]) l.position.y = .06 / v; redraw(); };
  height(auto);
  const sides = [["N", 0, -1], ["E", 1, 0], ["S", 0, 1], ["W", -1, 0]].map(([t, x, z]) => {
    const e = document.createElement("b"); e.className = "side3d" + (t === "N" ? " n" : ""); e.textContent = t; box.append(e);
    return { e, at: new T.Vector3(x * (w / 2 + 4), 0, z * (dep / 2 + 4)) };
  });

  const start = () => {                                     // the whole block in view, from the south
    const tall = span * unit * auto, a = Math.max(.4, box.clientWidth / Math.max(1, box.clientHeight)), far = Math.max(w / 2 / a, dep * .42) / Math.tan(21 * Math.PI / 180) * 1.05 + dep * .2 + tall * .5;
    ctl.target.set(0, tall * .4, 0); cam.position.set(0, tall * .4 + far * .57, far * .82); ctl.maxDistance = far * 2.2;
    scene.fog = new T.Fog(SKY, far * 1.7, far * 4); ctl.update(); redraw();
  };
  let BW = 1, BH = 1;
  const size = () => {
    BW = Math.max(1, box.clientWidth); BH = Math.max(1, box.clientHeight);
    R.setPixelRatio(Math.min(2, devicePixelRatio, Math.sqrt(4e6 / (BW * BH)))); R.setSize(BW, BH); cam.aspect = BW / BH; cam.updateProjectionMatrix();
    R.render(scene, cam); redraw();                         // at once, because a new size empties the canvas
  };
  const watch = new ResizeObserver(size); watch.observe(box); size(); start();

  const v = new T.Vector3(), seen = new T.Matrix4();
  const place = (e, x, y, shift) => { e.style.transform = `translate(-50%,${shift}) translate(${x}px,${y}px)`; };
  const frame = () => {
    if (!live) return;
    requestAnimationFrame(frame);
    ctl.update();
    const X = cam.position.x, Z = cam.position.z, out = Math.hypot(Math.max(0, Math.abs(X) - w / 2), Math.max(0, Math.abs(Z) - dep / 2));
    const least = Math.max(...[-1, 0, 1].flatMap((a) => [-1, 0, 1].map((b) => at((X + a) / w + .5, (Z + b) / dep + .5)))) * ex + 1.2 - 1.5 * out;
    if (cam.position.y < least) { cam.position.y = least; cam.lookAt(ctl.target); }      // never go through the ground
    cam.updateMatrixWorld();
    if (!cam.matrixWorld.equals(seen)) { seen.copy(cam.matrixWorld); redraw(); }
    if (--due < 0) return;
    if (!due) looked();
    for (const { m } of marks) { const t = Math.min(1, cam.position.distanceTo(m.position) / 45); m.scale.setScalar(t); }
    for (const { g } of aims) { const t = Math.min(1, cam.position.distanceTo(g.position) / 45); g.scale.set(t, 1, t); }
    R.render(scene, cam);
    o.turn((Math.atan2(ctl.target.x - X, Z - ctl.target.z) * 180 / Math.PI + 360) % 360);
    for (const s of sides) { v.copy(s.at).project(cam); s.e.hidden = v.z > 1; place(s.e, (v.x + 1) / 2 * BW, (1 - v.y) / 2 * BH, "-50%"); }
    const put = [];
    for (const q of marks) {
      v.copy(q.m.position); v.y += 7 * q.m.scale.y; v.project(cam);
      q.e.hidden = v.z > 1 || Math.abs(v.x) > 1.05 || Math.abs(v.y) > 1.1;
      if (q.e.hidden) continue;
      const x = (v.x + 1) / 2 * BW; let y = (1 - v.y) / 2 * BH; q.wide ||= q.e.offsetWidth;
      const over = (p) => Math.abs(p.x - x) < (p.wide + q.wide) / 2 + 2 && Math.abs(p.y - y) < 25;
      if (q.p.shy && put.some(over)) { q.e.hidden = true; continue; }      // keeps only its pole, so that dozens of labels don't pile up
      for (const p of put) if (Math.abs(p.x - x) < (p.wide + q.wide) / 2 + 2 && Math.abs(p.y - y) < 25) y = p.y - 25;      // keep labels off each other
      put.push({ x, y, wide: q.wide }); place(q.e, x, y, "-100%");
    }
    const off = o.keep.getBoundingClientRect(), home = box.getBoundingClientRect(), left = off.width ? off.left - home.left : BW, low = off.bottom - home.top;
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
    const near = marks.find((q) => q !== here && Math.hypot(q.m.position.x - hit.point.x, q.m.position.z - hit.point.z) < 1.4 * q.m.scale.x);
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
    const step = (x, y) => { const p = in1(x) && in1(y) ? [(x - .5) * w, at(x, y), (y - .5) * dep] : null; if (p && last) to.push(...last, ...p); last = p; };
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
    l.renderOrder = on; l.frustumCulled = false; l.position.y = .06 / ex; block.add(l); into.push(l);
  };
  const lines = (trails, bands) => {                        // trails in their own colors, or roads and trails by score: [color, lines] each
    for (const l of ways) { block.remove(l); l.geometry.dispose(); l.material.dispose(); }
    ways = []; order = 0;
    if (bands) {
      const all = bands.map(([color, list]) => [color, list.reduce(laid, [])]);
      for (const [, pts] of all) lay(pts, 5, "#0a1218");
      for (const [color, pts] of all) lay(pts, 3, color);
    } else if (trails) {
      const pts = { true: [], false: [] };
      for (const t of trails) laid(pts[t.track], t.line);
      for (const [track, width, color] of DRAWN) lay(pts[track], width, color);
    }
  };

  const zones = (list) => {
    for (const l of rims.splice(0)) { block.remove(l); l.geometry.dispose(); l.material.dispose(); }
    const pts = list.flat().reduce((to, q) => laid(to, [...q, q[0]]), []);
    lay(pts, 4.5, "#0a1218", rims, 900); lay(pts, 2.5, o.sota, rims, 901); redraw();
  };

  /** Tells which land is in view, once the view stands still. */
  const looked = () => {
    if (!o.looked) return;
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
    o.looked([lon(Math.min(...xs)), lat(Math.max(...ys)), lon(Math.max(...xs)), lat(Math.min(...ys))], [lon(mid[0]), lat(mid[1])], tops.map((p) => [lon(p[0]), lat(p[1])]));
  };

  let asked = 0;
  return {
    /** Lay finer scores over a part of the land; null takes them off again. */
    finer(p) {
      patch = p; fine.fineMap.value?.dispose(); fine.fineMap.value = null;
      if (p) {
        const first = !bare;
        if (first) { bare = document.createElement("canvas"); bare.width = pic.width; bare.height = pic.height; const t = fine.bareMap.value = new T.CanvasTexture(bare); t.colorSpace = T.SRGBColorSpace; t.anisotropy = tex.anisotropy; }
        const data = new Uint8Array(4 * p.nx * p.ny);
        p.cells.forEach((v, i) => { if (v !== null) data.set([...o.color(v / 10), 255], 4 * i); });      // no score: clear and black, as the blending wants it
        const t = fine.fineMap.value = new T.DataTexture(data, p.nx, p.ny); t.minFilter = t.magFilter = T.LinearFilter; t.needsUpdate = true;
        fine.fineAt.value.set(...frac(p.bounds[3], p.bounds[0]), ...frac(p.bounds[1], p.bounds[2]));
        if (first) paint();                                 // fills in the picture without scores
      }
      lit(); redraw();
    },
    looked,
    zones,
    face(deg = 0) {                                         // look that way from the same distance and tilt
      const a = cam.position.clone().sub(ctl.target), r = Math.hypot(a.x, a.z), k = deg * Math.PI / 180;
      cam.position.set(ctl.target.x - r * Math.sin(k), cam.position.y, ctl.target.z + r * Math.cos(k)); ctl.update();
    },
    target(to) {
      cells = to.cells; tint = shade(); paint(); tex.needsUpdate = true; lay1(to.patches);
      for (const q of marks.splice(0)) if (q !== here) erase(q);
      marks.push(...to.pins.map(pin)); if (here) marks.push(here);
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
      outline(width, high) {
        const p = new Path2D();
        for (const q of rings(d)) { q.forEach(([la, lon], i) => { const [x, y] = frac(la, lon); p[i ? "lineTo" : "moveTo"](x * width, y * high); }); p.closePath(); }
        return p;
      },
    }),
    auto, height,
    trails(m, data, bands) { board?.free(); board = null; lines(data?.trails, bands); if (data) board = m.board(box, m.signs(data)); redraw(); },
    scores(on) { scored = on; for (const m of sheets) m.visible = on; paint(); tex.needsUpdate = true; redraw(); },
    async satellite(on) {
      const n = ++asked, got = on ? await photo(B, pic.width, pic.height) : null;
      if (!live || n !== asked) return;
      sky = got; paint(); tex.needsUpdate = true; redraw();
    },
    say(text) { if (here) { here.e.textContent = text; here.wide = 0; redraw(); } },      // the label of the place last clicked
    north: start,
    look(lat, lon, wide = 0) {                                        // go close to a spot, keeping the direction of view
      const [x, y] = frac(lat, lon), to = v.set((x - .5) * w, at(x, y) * ex, (y - .5) * dep).clone(), a = cam.position.clone().sub(ctl.target);
      if (wide) { const flat = Math.hypot(a.x, a.z) || 1; a.y = Math.max(a.y, .7 * flat); }      // down onto a place this many meters across, so that it fills a good part of the view
      a.setLength(Math.min(a.length(), wide ? Math.max(6, 2.6 * wide * unit) : 38)); ctl.target.copy(to); cam.position.copy(to).add(a); drop(null);
    },
    free() {
      live = false; board?.free(); lines(null); zones([]); lay1([]); for (const a of aims) unaim(a); watch.disconnect(); ctl.dispose();
      for (const q of marks) erase(q);
      for (const s of sides) s.e.remove();
      geo.dispose(); wall.dispose(); tex.dispose(); fine.fineMap.value?.dispose(); fine.bareMap.value?.dispose(); ground.material.dispose(); R.dispose(); R.forceContextLoss(); R.domElement.remove();
    },
  };
}
