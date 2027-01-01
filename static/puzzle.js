// The puzzle maker: a full screen over the 3D map that cuts the land into pieces, shows them apart and saves them for a 3D printer.
import * as T from "./vendor/three/three.module.min.js";
import { OrbitControls } from "./vendor/three/OrbitControls.js";
import { FLOOR, grid, plates, stl, threemf } from "./puzzle-cut.js?v=3";
import { coarser } from "./scan.js?v=1";
import { frame } from "./stl.js?v=3";

const POINTS = 601, CELL = .35;                            // heights asked for along a side; mm between them on the print, at the finest
const LEVELS = { jigsaw: [["Easy", 16], ["Medium", 36], ["Hard", 100]], layers: [["Easy", 5], ["Medium", 8], ["Hard", 12]] };
const HOUSE = .5, RISE = .6;                                // square mm and mm: buildings smaller than this on the print are left out, and lower ones made this high
const SMALLEST = 12;                                       // mm across a jigsaw piece
const INKS = { 1: ["#c9a66b"], 2: ["#5b7f52", "#e6dcc3"], 3: ["#2f6b4f", "#c9a66b", "#f1ece0"], 4: ["#2f6b4f", "#8a9a5b", "#c9a66b", "#f1ece0"] };
const GRAMS = 1.24e-3, PACE = { jigsaw: 11e3, layers: 18e3, one: 18e3 };        // of PLA in a cubic mm; cubic mm an hour, from PrusaSlicer at 0.2 mm layers on a fast printer, slower with many small buildings

const el = (tag, set = {}, ...kids) => { const e = document.createElement(tag); for (const [k, v] of Object.entries(set)) k in e ? e[k] = v : e.setAttribute(k, v); e.append(...kids); return e; };
const hours = (h) => (h < 1 ? "under an hour" : `about ${Math.round(h)} hour${Math.round(h) === 1 ? "" : "s"}`);

/** A drawing of the pieces that can be turned, taken apart and clicked. */
function stage(box, picked) {
  const R = new T.WebGLRenderer({ antialias: true }), scene = new T.Scene(), cam = new T.PerspectiveCamera(32, 1, 5, 4000), all = new T.Group();
  R.setPixelRatio(Math.min(2, devicePixelRatio)); box.append(R.domElement); scene.background = new T.Color("#0e151c");
  R.domElement.tabIndex = 0; R.domElement.setAttribute("aria-label", "The puzzle in 3D. Drag to turn it, scroll to zoom, click a piece to pick it.");
  scene.add(new T.HemisphereLight(0xffffff, 0x55606c, 1.5), all);
  const sun = new T.DirectionalLight(0xffffff, 2.5); sun.position.set(-1.2, 1.3, -.7); scene.add(sun);
  all.rotation.x = -Math.PI / 2;                           // the print's up is z
  const ctl = new OrbitControls(cam, R.domElement); ctl.maxPolarAngle = 1.5; ctl.minDistance = 40; ctl.maxDistance = 1500;
  let size = 150, apart = .4, kind = "jigsaw", chosen = null, due = 0;
  const draw = () => { due ||= requestAnimationFrame(() => { due = 0; R.render(scene, cam); }); };
  ctl.addEventListener("change", draw);
  const fit = () => { const w = box.clientWidth, h = box.clientHeight; if (!w || !h) return; R.setSize(w, h); cam.aspect = w / h; cam.updateProjectionMatrix(); draw(); };
  const seen = new ResizeObserver(fit); seen.observe(box);
  const place = () => {
    for (const g of all.children) {
      const p = g.userData, k = kind === "layers" ? 0 : apart * .45;
      g.position.set((p.x - size / 2) * k - size / 2, (p.y - size / 2) * k - size / 2, p.z + (p.tray ? -apart * 40 : kind === "layers" ? apart * 14 * p.layer : 0) + (g === chosen ? 12 : 0));
    }
    draw();
  };
  const clear = () => { for (const g of [...all.children]) { g.traverse((m) => { m.geometry?.dispose(); m.material?.dispose(); }); all.remove(g); } };
  const choose = (g) => { chosen = g; for (const c of all.children) for (const m of c.children) m.material.emissive.set(c === g ? "#3a2a00" : "#000000"); place(); picked(g?.userData || null); };
  let down = null;
  R.domElement.addEventListener("pointerdown", (e) => { down = [e.clientX, e.clientY]; });
  R.domElement.addEventListener("pointerup", (e) => {
    if (!down || Math.hypot(e.clientX - down[0], e.clientY - down[1]) > 5) return;
    const b = R.domElement.getBoundingClientRect(), ray = new T.Raycaster();
    ray.setFromCamera(new T.Vector2((e.clientX - b.left) / b.width * 2 - 1, 1 - (e.clientY - b.top) / b.height * 2), cam);
    const hit = ray.intersectObjects(all.children, true)[0], g = hit?.object.parent;
    choose(g && g !== chosen ? g : null);
  });
  return {
    show(pieces, o) {
      const first = !all.children.length || o.size !== size || o.kind !== kind; clear(); chosen = null; size = o.size; kind = o.kind;
      for (const p of pieces) {
        const g = new T.Group(); g.userData = p;
        for (const q of p.parts) {
          let geo = new T.BufferGeometry(); geo.setAttribute("position", new T.BufferAttribute(q.v, 3)); geo.setIndex(new T.BufferAttribute(q.f, 1));
          const flat = geo.toNonIndexed(); geo.dispose(); flat.computeVertexNormals();
          g.add(new T.Mesh(flat, new T.MeshStandardMaterial({ color: p.tray ? "#4a5560" : o.inks[q.color], roughness: .9 })));
        }
        all.add(g);
      }
      if (first) { const tall = kind === "layers" ? 25 : 5; ctl.target.set(0, tall, 0); cam.position.set(-size * .55, size * 1.65 + tall, size * 1.95); ctl.update(); }
      place(); fit();
    },
    ink(inks) { for (const g of all.children) if (!g.userData.tray) g.children.forEach((m, i) => m.material.color.set(inks[g.userData.parts[i].color])); draw(); },
    apart(k) { apart = k; place(); },
    none() { choose(null); },
    free() { seen.disconnect(); cancelAnimationFrame(due); clear(); ctl.dispose(); R.dispose(); R.forceContextLoss(); R.domElement.remove(); },
  };
}

/**
 * Opens the puzzle maker in `box`, a dialog. land: what stl.js's panel takes too (wide, deep, outline, heights, stretch, name, credit, file), and houses from buildings.js with frac(lat, lon), or null; type: the kind to start with; kept: {get, set} remembers the choices; close: called by its Back button.
 * Returns {free()}.
 */
export function open(box, land, kept, close, type) {
  const old = kept.get() || {}, o = { kind: "jigsaw", jigsaw: 36, layers: 8, size: 150, colors: 1, tray: "", numbers: true, gap: .2, bed: 256, inks: {}, ...old, kind: type || (old.kind === "layers" ? "layers" : "jigsaw"), seed: 1 + Math.floor(Math.random() * 9999) };
  const view = el("div", { className: "pz-view" }), say = el("p", { className: "pz-say", role: "status" }), one = el("div", { className: "pz-one", hidden: true }), ends = el("div", { className: "pz-get" }), sum = el("p", { className: "pz-sum" });
  let workers = [], field = null, pieces = [], no = 0, left = 0, live = true, picked = null, soon = 0, tall = land.stretch();

  const group = (title, ...kids) => { const f = el("fieldset", {}, el("legend", { textContent: title }), ...kids); return f; };
  /** Buttons of which one is on. list: [[value, words, small print]] */
  const pick = (name, list, go) => {
    const b = list.map(([v, text, sub]) => { const x = el("button", { type: "button", className: "pz-pick" }, text); if (sub) x.append(el("small", { textContent: sub })); x.onclick = () => { go(v); }; return [v, x]; });
    const row = el("div", { className: "pz-row", role: "group" }, ...b.map((q) => q[1])); row.set = (now) => b.forEach(([v, x]) => x.setAttribute("aria-pressed", v === now)); return row;
  };
  const change = (k, v) => { o[k] = v; remember(); face(); again(); };
  const remember = () => { const { seed, ...rest } = o; kept.set(rest); };
  const kinds = pick("type", [["jigsaw", "Jigsaw", "pieces with tabs"], ["layers", "Stacking layers", "flat steps, one color each"], ["one", "One piece", "no puzzle"]], (v) => change("kind", v));
  const level = el("div"), count = el("input", { type: "number", min: 4, max: 256, step: 1, ariaLabel: "Your own number" }), unit = el("span");
  const sizes = pick("size", [[100, "100 mm", "4 in"], [150, "150 mm", "6 in"], [200, "200 mm", "8 in"]], (v) => change("size", v));
  const colors = pick("colors", [1, 2, 3, 4].map((n) => [n, String(n)]), (v) => change("colors", v)), inks = el("div", { className: "pz-inks" });
  const trays = el("select", {}, new Option("No tray", ""), new Option("Tray", "plain"), new Option("Tray with outlines", "lines")); trays.onchange = () => change("tray", trays.value);
  const nums = el("input", { type: "checkbox" }); nums.onchange = () => change("numbers", nums.checked);
  const hills = el("input", { type: "range", min: 1, max: 5, step: .1 }), much = el("span"); hills.oninput = () => { tall = +hills.value; face(); again(); };
  const gap = el("select", {}, ...[[.15, "Tight, 0.15 mm"], [.2, "Normal, 0.2 mm"], [.3, "Loose, 0.3 mm"]].map(([v, t]) => new Option(t, v))); gap.onchange = () => change("gap", +gap.value);
  const beds = el("select", {}, ...[180, 220, 256, 300, 350].map((n) => new Option(`${n} mm`, n))); beds.onchange = () => { o.bed = +beds.value; remember(); files(); };
  const mix = el("button", { type: "button", className: "btn small", textContent: "Cut it differently" }); mix.onclick = () => { o.seed = 1 + Math.floor(Math.random() * 9999); face(); again(); };
  const seed = el("input", { type: "number", min: 1, max: 9999, step: 1 }); seed.onchange = () => { o.seed = Math.max(1, Math.min(9999, Math.round(+seed.value) || 1)); face(); again(); };
  const apart = el("input", { type: "range", min: 0, max: 1, step: .01, value: .4 }); apart.oninput = () => scene.apart(+apart.value);
  const head = el("h2"), hard = group("How hard", level), under = el("label", {}, "Numbers underneath", nums);
  const jig = [el("label", {}, "Gap between pieces", gap), el("label", {}, "Tray", trays), el("label", { title: "The same number and settings cut the same pieces again, in case one gets lost. It's in the file's name." }, "Puzzle number", seed)], tallRow = el("label", {}, "Stretch hills", hills, much);
  const back = el("button", { type: "button", className: "btn small", textContent: "Back to the 3D map" }); back.onclick = close;
  const side = el("div", { className: "pz-side" }, back, head, group("Type", kinds), hard, group("Size", sizes), group("Colors", colors, inks),
    el("details", { className: "pz-more" }, el("summary", { textContent: "More options" }), tallRow, under, ...jig, el("label", {}, "Printer bed", beds)), sum, ends);
  const scene = stage(view, (p) => { picked = p; chosen(); });
  const apartRow = el("label", { className: "pz-apart" }, "Together", apart, "Apart");
  view.append(apartRow, mix, say, one);
  box.replaceChildren(view, side);
  mix.classList.add("pz-mix");

  const most = () => (o.kind === "layers" ? 16 : Math.min(256, Math.floor(o.size / SMALLEST) ** 2));
  const theInks = () => (o.inks[o.colors] ||= [...INKS[o.colors]]);
  /** Puts every control in step with the choices. */
  function face() {
    const lay = o.kind === "layers", single = o.kind === "one", many = lay ? "layers" : "jigsaw", n = Math.max(4, Math.min(most(), o[many])); o[many] = n;
    head.textContent = single ? "3D print" : "Make a puzzle"; hard.hidden = under.hidden = apartRow.hidden = single;
    kinds.set(o.kind); sizes.set(o.size); colors.set(o.colors); trays.value = o.tray; nums.checked = o.numbers; gap.value = o.gap; beds.value = o.bed; seed.value = o.seed; hills.value = tall; much.textContent = `${tall.toFixed(1)}×`;
    const g = grid(n), list = LEVELS[many].filter((q) => q[1] <= most()), lv = pick("level", list.map(([t, k]) => [k, t, `${k} ${lay ? "layers" : "pieces"}`]), (v) => change(many, v));
    lv.set(n); count.value = lay ? n : g.rows * g.cols; count.max = most(); unit.textContent = lay ? "layers" : `pieces (${g.cols} × ${g.rows})`;
    level.replaceChildren(lv, el("label", { className: "pz-own" }, "Or type a number", count, unit));
    for (const e of [...jig, mix]) e.hidden = lay || single; tallRow.hidden = lay;
    inks.replaceChildren(...theInks().map((c, i) => { const x = el("input", { type: "color", value: c, ariaLabel: `Color ${i + 1}` }); x.oninput = () => { theInks()[i] = x.value; scene.ink(theInks()); }; x.onchange = remember; return x; }), el("span", { textContent: o.colors === 1 ? "" : lay ? "low to high, each printed by itself" : land.houses ? "low to high, the last one for buildings. Hills beside buildings mean more color changes" : `low to high, only ${o.colors - 1} color change${o.colors === 2 ? "" : "s"}` }));
  }
  count.onchange = () => change(o.kind === "layers" ? "layers" : "jigsaw", Math.round(+count.value) || 4);

  function again() {                                       // waits until the choices stand still
    clearTimeout(soon); no++; ends.replaceChildren(); sum.textContent = ""; one.hidden = true; if (field) { say.hidden = false; say.textContent = o.kind === "one" ? "Shaping the land…" : "Cutting the pieces…"; } soon = setTimeout(cut, 300);
  }
  function print() {                                       // the land as it's printed, at the size chosen
    const n = Math.min(POINTS - 1, Math.round(o.size / CELL)), z = new Float32Array((n + 1) ** 2), N = field.n, k = o.size / field.side * tall; let low = Infinity, top = -Infinity;
    for (let j = 0; j <= n; j++) for (let i = 0; i <= n; i++) {
      const u = i / n * (N - 1), v = j / n * (N - 1), a = Math.min(N - 2, Math.floor(u)), b = Math.min(N - 2, Math.floor(v)), s = u - a, t = v - b, q = b * N + a;
      const m = (field.h[q] * (1 - s) + field.h[q + 1] * s) * (1 - t) + (field.h[q + N] * (1 - s) + field.h[q + N + 1] * s) * t, y = FLOOR + (m - field.lo) * k;
      z[j * (n + 1) + i] = y; low = Math.min(low, y); top = Math.max(top, y);
    }
    return { n, size: o.size, z, low, top, houses: land.houses && o.kind !== "layers" ? town(z, n, k) : null };
  }
  /** The buildings where they stand on the print. */
  function town(z, n, k) {
    const [x0, y0, x1, y1] = f.part, s = o.size, out = []; left = 0;
    for (const q of land.houses) {
      const rings = q.rings.map((l) => l.map(([la, lo]) => { const [x, y] = land.frac(la, lo); return [(x - x0) / (x1 - x0) * s, s - (y - y0) / (y1 - y0) * s]; })), l = rings[0], box = [Infinity, Infinity, -Infinity, -Infinity];
      for (const [x, y] of l) { box[0] = Math.min(box[0], x); box[1] = Math.min(box[1], y); box[2] = Math.max(box[2], x); box[3] = Math.max(box[3], y); }
      if (box[0] >= s || box[1] >= s || box[2] <= 0 || box[3] <= 0) continue;
      if (q.m2 * (s / field.side) ** 2 < HOUSE) { left++; continue; }
      const to = (x) => Math.max(0, Math.min(n, Math.round(x / s * n))), feet = l.map(([x, y]) => z[to(s - y) * (n + 1) + to(x)]), low = Math.min(...feet), mid = feet.reduce((a, b) => a + b, 0) / feet.length;
      const b = { rings, box, low: Math.max(1, low - 1), top: Math.max(Math.max(...feet) + RISE, mid + q.h * k) };
      if (q.roof) {
        const at = (la, lo) => { const [x, y] = land.frac(la, lo); return [(x - x0) / (x1 - x0) * s, s - (y - y0) / (y1 - y0) * s]; }, [a, d] = at(q.roof.north, q.roof.west), [c, e] = at(q.roof.south, q.roof.east), r = coarser(q.roof, Math.max(1, .3 / ((c - a) / (q.roof.nx - 1))));
        b.roof = { nx: r.nx, ny: r.ny, x0: a, y0: e, x1: c, y1: d, z: r.h.map((h) => Math.max(b.low + .3, mid + h * k)) };
      }
      out.push(b);
    }
    return out;
  }
  function cut() {
    if (!live || !field) return;
    const single = o.kind === "one", g = single ? { rows: 1, cols: 1 } : grid(o.jigsaw), mine = ++no, job = { ...o };
    rest();                                                // whatever is still being cut is out of date
    const team = o.kind !== "jigsaw" ? 1 : Math.max(1, Math.min(4, (navigator.hardwareConcurrency || 2) - 1)), got = [], whole = print(); let done = 0, home = 0;
    const sorry = () => { if (mine === no && live) { rest(); say.hidden = false; say.textContent = single ? "The print couldn't be made. Try another size." : "The puzzle couldn't be cut. Try fewer pieces or another size."; } };
    workers = Array.from({ length: team }, (_, i) => {
      const w = new Worker(new URL("./puzzle-worker.js?v=3", import.meta.url), { type: "module" });
      w.onerror = (e) => { console.error(e.message); sorry(); };
      w.onmessage = ({ data: m }) => {
        if (m.no !== no || !live) return;
        if (m.error) return sorry();
        if (!m.pieces) { if (!single) say.textContent = `Cutting the pieces… ${++done} of ${m.all}`; return; }
        got.push(...m.pieces);
        if (++home < team) return;
        rest(); pieces = got.sort((a, b) => a.no - b.no); say.hidden = true; scene.show(pieces, { size: job.size, kind: job.kind, inks: theInks() }); files();
      };
      w.postMessage({ no: mine, kind: o.kind, tray: o.tray, land: whole, o: { ...g, layers: o.layers, thick: 2.4, seed: o.seed, gap: single ? 0 : o.gap, numbers: o.numbers && !single, colors: o.colors, share: [i, team] } });
      return w;
    });
  }
  const rest = () => { for (const w of workers) w.terminate(); workers = []; };      // gives their memory back

  const save = async (button, plate, name, color) => {
    const words = button.firstChild.textContent; button.disabled = true; button.firstChild.textContent = "Making the file…";
    await new Promise((r) => setTimeout(r, 30));
    try {
      const title = `${land.name}${o.kind === "jigsaw" ? `, puzzle ${o.seed}` : ""}, ${land.credit}`;
      const a = el("a", { href: URL.createObjectURL(new Blob([color ? await threemf(plate, title, theInks()) : stl(plate, title)], { type: color ? "model/3mf" : "model/stl" })), download: `${land.file}-${name}.${color ? "3mf" : "stl"}` });
      document.body.append(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(a.href), 60000);
    } catch (e) { console.error(e); say.hidden = false; say.textContent = "The file couldn't be made. Try a smaller size."; }
    button.disabled = false; button.firstChild.textContent = words;
  };
  /** The download buttons: one for each plate of the printer. */
  function files() {
    if (!pieces.length) return;
    const lay = o.kind === "layers", mine = pieces.filter((p) => !p.tray), base = pieces.filter((p) => p.tray), color = o.colors > 1, wide = Math.max(...pieces.map((p) => Math.max(p.box[1][0] - p.box[0][0], p.box[1][1] - p.box[0][1])));
    if (wide > o.bed - 16) { sum.textContent = `The biggest part is ${Math.ceil(wide)} mm wide, too big for a ${o.bed} mm bed. Pick a smaller size${base.length ? " or no tray" : ""}.`; ends.replaceChildren(); return; }
    const list = [...plates(mine, o.bed, lay && color), ...plates(base, o.bed)], use = pieces.reduce((s, p) => s + p.use, 0), high = lay ? Math.max(...mine.map((p) => p.z + p.box[1][2])) : Math.max(...mine.map((p) => p.box[1][2]));
    sum.textContent = `${o.kind === "one" ? "" : `${mine.length} pieces, `}${Math.round(high)} mm tall. About ${Math.round(use * GRAMS / 5) * 5} g of filament and ${hours(use / PACE[o.kind] * (land.houses && !lay ? 1.4 : 1))} of printing, on ${list.length} plate${list.length > 1 ? "s" : ""}.${!land.houses ? "" : lay ? " Buildings can't go on stacking layers." : left ? ` ${left.toLocaleString()} buildings are too small to print at this size and are left out.` : ""}`;
    ends.classList.toggle("many", list.length > 2);
    ends.replaceChildren(...list.map((plate, i) => {
      const t = plate[0].piece.tray, what = list.length === 1 ? (o.kind === "one" ? "Download print" : "Download puzzle") : t ? "Download tray" : `Download plate ${i + 1}`, b = el("button", { type: "button", className: "btn primary" }, el("span", { textContent: what }));
      if (lay && color) { const dot = el("i"); dot.style.background = theInks()[plate[0].piece.parts[0].color]; b.append(dot); }
      b.onclick = () => save(b, plate, `${lay ? "layers" : o.kind === "one" ? "print" : `puzzle-${o.seed}-${mine.length}-pieces`}-${o.size}mm${lay ? "" : `-hills-${tall.toFixed(1)}x`}${t ? "-tray" : list.length > 1 ? `-plate-${i + 1}` : ""}`, color && !t); return b;
    }), el("small", { textContent: color ? `3MF files for Bambu Studio and OrcaSlicer. No supports needed. They keep your own printer and nozzle settings, but not the colors: set filaments 1 to ${o.colors} to yours, 1 is the lowest.` : "STL files for any 3D printer. No supports needed." }), ...(o.kind === "jigsaw" ? [el("p", { className: "pz-lost" }, el("b", { textContent: `Puzzle number ${o.seed}.` }), " Lost a piece? Type this number under More options, with the same settings, to cut it again. It's in the file name too.")] : []));
  }
  /** The box of the piece someone clicked. */
  function chosen() {
    one.hidden = !picked; if (!picked) return;
    const b = el("button", { type: "button", className: "btn small primary" }, el("span", { textContent: "Save only this one" })), x = el("button", { type: "button", className: "btn small", textContent: "Put it back" }), p = picked; x.onclick = () => scene.none();
    b.onclick = () => save(b, plates([p], o.bed)[0], p.name.toLowerCase().replace(/[^a-z0-9]+/g, "-") + (o.kind === "jigsaw" ? `-of-puzzle-${o.seed}` : ""), o.colors > 1 && !p.tray);
    one.replaceChildren(el("b", { textContent: p.name }), b, x);
  }

  const f = frame(land);
  face(); say.textContent = "Getting the land…";
  land.heights(f.part, POINTS).then((h) => {
    if (!live) return;
    let lo = Infinity, hi = -Infinity; for (const x of h) { lo = Math.min(lo, x); hi = Math.max(hi, x); }
    field = { h, n: POINTS, side: f.side, lo };
    const flat = (hi - lo) * o.size / f.side; hills.max = Math.max(5, Math.min(60, Math.ceil(12 / Math.max(.01, flat))));
    if (!land.houses && flat * tall < 8) tall = Math.min(+hills.max, Math.max(tall, 8 / Math.max(.01, flat)));      // flat country makes a dull puzzle
    face(); again();
  }, (e) => { console.error(e); say.textContent = e.say || "The land didn't load. Go back and try again."; });
  back.focus();
  return { free() { live = false; clearTimeout(soon); rest(); scene.free(); box.replaceChildren(); } };
}
