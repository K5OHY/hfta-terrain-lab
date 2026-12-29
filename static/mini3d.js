// The small turning 3D map in the popup of a park with a ready-made map. A copy of the idea in POTA Terrain's mini3d.js, on this app's own land colors.
import * as T from "./vendor/three/three.module.min.js";

const NX = 220, NY = 140, W = 100, TURN = 32;              // height points, the land's width in the scene, seconds for one turn
const LAND = [[0, 34, 58, 62], [.35, 62, 80, 68], [.7, 112, 104, 78], [1, 178, 158, 124]];      // low to high, as in area3d.js
const TILES = "https://s3.amazonaws.com/elevation-tiles-prod/terrarium";

const picture = (src) => new Promise((ok, no) => { const i = new Image(); i.crossOrigin = "anonymous"; i.onload = () => ok(i); i.onerror = () => no(new Error("no land")); i.src = src; });

/** Heights in meters over [west, south, east, north], from the north-west. Rough, but only to look at: the full view has its own. */
async function heights([w, s, e, n]) {
  const span = (z) => { const k = 2 ** z, x = (lo) => (lo + 180) / 360 * k, y = (la) => (1 - Math.asinh(Math.tan(la * Math.PI / 180)) / Math.PI) / 2 * k; return { x, y, x0: Math.floor(x(w)), x1: Math.floor(x(e)), y0: Math.floor(y(n)), y1: Math.floor(y(s)) }; };
  let z = Math.max(6, Math.min(14, Math.ceil(Math.log2(360 / (e - w) * NX / 256))));
  if (z < 11) z = 11;                                      // farther out those tiles have spikes on lakes
  while ((span(z).x1 - span(z).x0 + 1) * (span(z).y1 - span(z).y0 + 1) > 48) z--;
  const q = span(z), c = document.createElement("canvas"), g = c.getContext("2d", { willReadFrequently: true }), jobs = [];
  c.width = (q.x1 - q.x0 + 1) * 256; c.height = (q.y1 - q.y0 + 1) * 256;
  for (let x = q.x0; x <= q.x1; x++) for (let y = q.y0; y <= q.y1; y++) jobs.push(picture(`${TILES}/${z}/${x}/${y}.png`).then((i) => g.drawImage(i, (x - q.x0) * 256, (y - q.y0) * 256)));
  await Promise.all(jobs);
  const d = g.getImageData(0, 0, c.width, c.height).data, H = new Float32Array(NX * NY);
  const at = (x, y) => { const i = 4 * (Math.min(c.height - 1, Math.max(0, y)) * c.width + Math.min(c.width - 1, Math.max(0, x))); return d[i] * 256 + d[i + 1] + d[i + 2] / 256 - 32768; };
  for (let j = 0; j < NY; j++) for (let i = 0; i < NX; i++) {
    const x = Math.round((q.x(w + (e - w) * i / (NX - 1)) - q.x0) * 256), y = Math.round((q.y(n - (n - s) * j / (NY - 1)) - q.y0) * 256);
    H[j * NX + i] = [at(x, y), at(x - 1, y), at(x + 1, y), at(x, y - 1), at(x, y + 1)].sort((a, b) => a - b)[2];      // the middle one: a lone spike never is
  }
  return H;
}

/** Puts the map into `box`, an element with a size. still: it doesn't turn by itself. Returns {show({bounds, nx, ny, cells}, color), dragged(): whether the last press turned it, free()}. */
export function mini(box, still) {
  const R = new T.WebGLRenderer({ antialias: true, alpha: true }), scene = new T.Scene(), cam = new T.PerspectiveCamera(30, 1, 1, 1000), sun = new T.DirectionalLight("#fff1d8", 2.6);
  R.setPixelRatio(Math.min(2, devicePixelRatio)); box.prepend(R.domElement);
  scene.add(new T.HemisphereLight("#dfeaf2", "#39424a", 2.4), sun); sun.position.set(-60, 70, 50);
  let land = null, live = true, last = 0, grab = null, moved = false;
  const size = () => { const a = box.clientWidth, b = box.clientHeight; if (!a || !b) return; R.setSize(a, b); cam.aspect = a / b; cam.position.set(0, 66, 122).multiplyScalar(Math.max(1, 1.55 / cam.aspect)); cam.lookAt(0, 3, 0); cam.updateProjectionMatrix(); };
  const frame = (now) => {
    if (!live) return;
    requestAnimationFrame(frame);
    const gap = now - last;
    if (gap < 30 || !land || document.hidden) return;      // about 30 pictures a second is plenty here
    last = now;
    if (!still && !grab) land.rotation.y += Math.min(100, gap) / 1000 * 2 * Math.PI / TURN;
    R.render(scene, cam);
  };
  box.addEventListener("pointerdown", (e) => { moved = false; if (e.button === 0) grab = { x: e.clientX, from: e.clientX }; });
  const move = (e) => { if (!grab || !land) return; if (Math.abs(e.clientX - grab.from) > 5) moved = true; if (moved) land.rotation.y += (e.clientX - grab.x) * .01; grab.x = e.clientX; };
  const lift = () => { grab = null; };
  addEventListener("pointermove", move); addEventListener("pointerup", lift); addEventListener("pointercancel", lift);
  return {
    dragged: () => moved,
    async show(d, color) {
      const [w, s, e, n] = d.bounds, H = await heights(d.bounds);
      if (!live) return false;
      const k = Math.cos((s + n) / 2 * Math.PI / 180), wide = (e - w) * 111320 * k, tall = (n - s) * 111320, fit = Math.min(1, .8 * wide / tall), X = W * fit, Z = X * tall / wide, u = X / wide;
      const sorted = Array.from(H).sort((a, b) => a - b), lo = sorted[0], hi = sorted.at(-1), low = sorted[Math.floor(.02 * sorted.length)], rise = Math.max(12, sorted[Math.floor(.98 * sorted.length)] - low);
      const up = u * Math.min(6, Math.max(1, 15 / Math.max((hi - lo) * u, .01)));
      const c = document.createElement("canvas"), g = c.getContext("2d"), base = document.createElement("canvas"), b = base.getContext("2d"), im = b.createImageData(NX, NY);
      base.width = NX; base.height = NY; c.width = 900; c.height = Math.max(50, Math.round(900 * Z / X));
      H.forEach((h, i) => { const t = Math.max(0, Math.min(1, (h - low) / rise)), j = Math.max(1, LAND.findIndex((p) => p[0] >= t)), a = LAND[j - 1], q = LAND[j], f = (t - a[0]) / (q[0] - a[0]); im.data.set([1, 2, 3].map((m) => a[m] + (q[m] - a[m]) * f).concat(255), 4 * i); });
      b.putImageData(im, 0, 0); g.imageSmoothingQuality = "high"; g.drawImage(base, 0, 0, c.width, c.height);
      const S = document.createElement("canvas"), y = S.getContext("2d"), sm = y.createImageData(d.nx, d.ny);
      S.width = d.nx; S.height = d.ny;
      d.cells.forEach((v, i) => { if (v !== null) sm.data.set([...color(v / 10), 235], 4 * i); });
      y.putImageData(sm, 0, 0); g.drawImage(S, 0, 0, c.width, c.height);
      const geo = new T.PlaneGeometry(X, Z, NX - 1, NY - 1), P = geo.attributes.position; geo.rotateX(-Math.PI / 2);
      for (let i = 0; i < P.count; i++) P.setY(i, (H[i] - lo) * up);
      geo.computeVertexNormals();
      const tex = new T.CanvasTexture(c); tex.colorSpace = T.SRGBColorSpace; tex.anisotropy = 4;
      const rim = [], side = [], ix = [];
      for (let i = 0; i < NX; i++) rim.push((NY - 1) * NX + i);
      for (let j = NY - 1; j >= 0; j--) rim.push(j * NX + NX - 1);
      for (let i = NX - 1; i >= 0; i--) rim.push(i);
      for (let j = 0; j < NY; j++) rim.push(j * NX);
      rim.forEach((q, i) => { side.push(P.getX(q), P.getY(q), P.getZ(q), P.getX(q), -3, P.getZ(q)); if (i) ix.push(2 * i - 2, 2 * i - 1, 2 * i, 2 * i, 2 * i - 1, 2 * i + 1); });
      const wall = new T.BufferGeometry(); wall.setAttribute("position", new T.Float32BufferAttribute(side, 3)); wall.setIndex(ix);
      land = new T.Group(); land.rotation.y = .5;
      land.add(new T.Mesh(geo, new T.MeshLambertMaterial({ map: tex })), new T.Mesh(wall, new T.MeshBasicMaterial({ color: "#24323f", side: T.DoubleSide })));
      scene.add(land); size(); requestAnimationFrame(frame);
      return true;
    },
    free() {
      live = false;
      removeEventListener("pointermove", move); removeEventListener("pointerup", lift); removeEventListener("pointercancel", lift);
      land?.traverse((q) => { q.geometry?.dispose(); q.material?.map?.dispose(); q.material?.dispose(); });
      R.dispose(); R.forceContextLoss(); R.domElement.remove();
    },
  };
}
