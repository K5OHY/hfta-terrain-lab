// HFTA Web front end: station panel -> /api/analyze -> cards and charts.
"use strict";

const FT_PER_M = 3.28084;
const NAVY = "#5ec8d8", AMBER = "#f0a63a", TOWER = "#ff6b5a", GOOD = "#5fd08f";
const PIN_COLORS = ["#5fd08f", "#c792ea", "#ff8fb1", "#7aa7ff", "#d7d36b"];
const SPOT_A = "#d38cff";   // comparing two spots: A is purple, and B, the spot on this page, has the page's own blue. The 3D maps use the same two.
const pinColor = (p, i) => (p.ab ? SPOT_A : PIN_COLORS[i % PIN_COLORS.length]);
const FLOOR_DB = -15;
const PBA_COLOR = "#e8eef4";   // the vertical's pseudo-Brewster angle
const RINGS = [0, -3, -6, -10, -20, -30];
const COMPASS = ["N", "NNE", "NE", "ENE", "E", "ESE", "SE", "SSE", "S", "SSW", "SW", "WSW", "W", "WNW", "NW", "NNW"];
const BAND_MHZ = { "160m": 1.83, "80m": 3.65, "60m": 5.36, "40m": 7.1, "30m": 10.1, "20m": 14.2, "17m": 18.1, "15m": 21.2, "12m": 24.9, "10m": 28.4 };
const DISTANCES = [2, 3, 4.4, 6, 8, 10];
const USDA = "usda";       // soil choice: estimate it from the USDA soil survey (soil.js)
const WETNESS = [["bone", "Bone dry"], ["dry", "Dry"], ["moist", "Moist"], ["wet", "Wet"], ["sat", "Saturated"]];
const VERT = "vert";       // the experimental vertical; locked until the visitor has read why (vertical-info in index.html)
const isVert = (id) => id === VERT;
const antInfo = (id) => (options && options.antennas.find((a) => a.id === id)) || { kind: "horizontal", height: "Height" };
let horizSaved = null;   // stack and heights to restore when switching back from a vertical

const $ = (id) => document.getElementById(id);
const compassName = (d) => COMPASS[Math.round((((d % 360) + 360) % 360) / 22.5) % 16];
const norm360 = (d) => ((Math.round(d) % 360) + 360) % 360;

// ------------------------------------------------------------------ state
const S = {
  src: "map", lat: 41.43889, lon: -73.40383, brg: 45, ant: "dipole", band: "20m",
  n: 1, hs: [40],                     // antenna heights in feet, bottom to top
  soil: "average", dist: 4.4, low: [1, 10], high: [10, 25], custom: "", move: 0, diff: true,
  units: "ft", view: "polar", profile_text: null, profile_name: null, mhz: null,   // mhz: exact frequency, null = band preset
  region: null,                       // Figure of Merit target region; null = the one the beam points at
  lp: false,                          // long path: aim and score the other way around the globe
  to: null,                           // the Quick aim button in use; two can share a heading, so the heading can't identify it
  nr: 2,                              // radials under the vertical
  wet: "dry",                         // ground condition for the USDA soil estimate (soil "usda", the vertical only)
  a: null,                            // [lat, lon] of spot A while two spots are compared; the spot of this page is B
  pattern_text: null, pattern_name: null,   // imported antenna pattern (ant "custom"); never put in links
};
let last = null;          // last /api/analyze result, with .req = the settings it was computed for
let pins = [];
let options = null;

const u = () => S.units;
const toDisp = (ft) => (S.units === "ft" ? ft : ft / FT_PER_M);
const fromDisp = (v) => (S.units === "ft" ? v : v * FT_PER_M);
const fmtLen = (ft) => `${Number(toDisp(ft).toFixed(1))}`;
const fmtKm = (km) => (S.units === "m" ? `${km} km` : `${(km / 1.609344).toFixed(1)} mi`);

function inUS(lat, lon) {
  return (lat >= 24 && lat <= 50 && lon >= -125.5 && lon <= -66) || (lat >= 51 && lat <= 72 && lon >= -180 && lon <= -129) ||
    (lat >= 18.5 && lat <= 22.5 && lon >= -161 && lon <= -154) || (lat >= 17.5 && lat <= 18.7 && lon >= -68 && lon <= -64.5);
}
const store = {
  get(k) { try { return localStorage.getItem("hfta." + k); } catch { return null; } },
  set(k, v) { try { localStorage.setItem("hfta." + k, v); } catch { /* private mode */ } },
};

// ------------------------------------------------------------------ URL hash (shareable links)
function readHash() {
  const p = new URLSearchParams(location.hash.slice(1));
  const num = (k) => (p.has(k) && isFinite(+p.get(k)) ? +p.get(k) : null);
  if (num("lat") !== null) S.lat = num("lat");
  if (num("lon") !== null) S.lon = num("lon");
  if (num("brg") !== null) S.brg = norm360(num("brg"));
  if (num("nr") !== null) S.nr = num("nr");
  if (p.get("ant")) S.ant = p.get("ant") === "custom" ? "dipole" : /^v_/.test(p.get("ant")) ? VERT : p.get("ant");   // a pattern file can't travel in a link
  if (p.get("band")) S.band = p.get("band").toLowerCase();
  if (p.get("h")) {
    const hs = p.get("h").split(",").map(Number).filter((x) => x >= 0).slice(0, 4);
    if (hs.length) { S.hs = hs.sort((a, b) => a - b); S.n = hs.length; }
  }
  if (p.get("soil")) S.soil = p.get("soil");
  if (["bone", "dry", "moist", "wet", "sat"].includes(p.get("wet"))) S.wet = p.get("wet");
  if (S.soil === USDA && !isVert(S.ant)) S.soil = "average";
  if (num("dist") !== null && DISTANCES.includes(num("dist"))) S.dist = num("dist");
  if (p.has("custom")) S.custom = p.get("custom");
  if (num("move") !== null) S.move = Math.max(0, num("move"));
  if (p.has("diff")) S.diff = p.get("diff") !== "0";
  for (const k of ["low", "high"]) {
    const w = (p.get(k) || "").split(",").map(Number);
    if (w.length === 2 && w.every(Number.isFinite) && w[0] >= 0.25 && w[1] <= 90 && w[0] < w[1]) S[k] = w;
  }
  if (p.get("u") === "m") S.units = "m";
  if (num("mhz") !== null) S.mhz = num("mhz");
  if (p.get("view") === "rect") S.view = "rect";
  if (p.get("region")) S.region = p.get("region");
  S.lp = p.get("lp") === "1";
  if (Object.hasOwn(AREAS, p.get("to") || "")) S.to = p.get("to");
  const a = (p.get("a") || "").split(",").map((x) => (x.trim() ? Number(x) : NaN));
  if (a.length === 2 && a.every(Number.isFinite) && Math.abs(a[0]) <= 85 && Math.abs(a[1]) <= 180) S.a = a;
}
function writeHash(state = S) {
  const S = state;
  const p = new URLSearchParams();
  if (S.src === "map") { p.set("lat", S.lat.toFixed(5)); p.set("lon", S.lon.toFixed(5)); p.set("brg", S.brg); }
  p.set("ant", S.ant); p.set("band", S.band); p.set("h", S.hs.map((h) => Number(h.toFixed(3))).join(","));
  if (S.soil !== "average") p.set("soil", S.soil);
  if (S.soil === USDA && S.wet !== "dry") p.set("wet", S.wet);
  if (S.dist !== 4.4) p.set("dist", S.dist);
  if (S.custom.trim()) p.set("custom", S.custom);
  if (S.move) p.set("move", S.move);
  if (!S.diff) p.set("diff", "0");
  if (S.low.join() !== "1,10") p.set("low", S.low.join(","));
  if (S.high.join() !== "10,25") p.set("high", S.high.join(","));
  if (S.units === "m") p.set("u", "m");
  if (S.mhz) p.set("mhz", S.mhz);
  if (isVert(S.ant)) p.set("nr", S.nr);
  if (S.view === "rect") p.set("view", "rect");
  if (S.region) p.set("region", S.region);
  if (S.to && S.src === "map") p.set("to", S.to);
  if (S.lp && S.src === "map") p.set("lp", "1");
  if (S.a && S.src === "map") p.set("a", S.a.join());
  history.replaceState(null, "", "#" + p.toString());
}

// ------------------------------------------------------------------ API
let seq = 0, inflight = null, timer = null;
let sweepAbort = null;   // closing this request lets the server stop a running sweep
function schedule(delay = 250) {
  ++seq;
  if (inflight) inflight.abort();
  if (sweepAbort) sweepAbort.abort();
  setBusy(true);
  if (last) { $("sweep-out").hidden = true; $("sweep-more").hidden = true; }
  writeHash();
  clearTimeout(timer);
  timer = setTimeout(analyze, delay);
}

function snapshot() {
  return {
    src: S.src, lat: S.lat, lon: S.lon, brg: S.brg, ant: S.ant, band: S.band, n: S.n, hs: S.hs.slice(),
    soil: S.soil, wet: S.wet, dist: S.dist, low: S.low.slice(), high: S.high.slice(), custom: S.custom, move: S.move,
    diff: S.diff, profile_text: S.profile_text, profile_name: S.profile_name, units: S.units, mhz: S.mhz, region: S.region, to: S.to, lp: S.lp, nr: S.nr,
    pattern_text: S.pattern_text, pattern_name: S.pattern_name,
  };
}

function payload(R) {
  const body = {
    brg: R.brg, ant: R.ant, band: R.band, h_ft: isVert(R.ant) ? R.hs[0] : Math.max(...R.hs), n: isVert(R.ant) ? 1 : R.n,
    soil: R.soil, dist_km: R.dist, low: R.low, high: R.high, move_ft: R.move, diffraction: R.diff, mhz: R.mhz || null, region: R.region || null, long_path: R.lp,
  };
  if (isVert(R.ant)) {
    body.base_ft = R.hs[0]; body.radials = R.nr;   // one vertical: no stack or custom heights
    if (R.ground) { body.eps = +R.ground.eps.toFixed(2); body.sigma_ms = +R.ground.sig.toFixed(3); }
  } else if (R.custom.trim()) {
    body.custom = R.custom.replace(/,/g, " ").split(/\s+/).filter(Boolean)
      .map((t) => {
        const star = t.endsWith("*");
        const v = R.units === "ft" ? parseFloat(t) : parseFloat(t) * FT_PER_M;
        return isFinite(v) ? v.toFixed(1) + (star ? "*" : "") : t;
      }).join(" ");
  } else if (R.n > 1) {
    body.custom = R.hs.map((h) => h.toFixed(1)).join(" ");
  }
  if (R.src === "file") body.profile_text = R.profile_text;
  else { body.lat = R.lat; body.lon = R.lon; }
  if (R.ant === "custom") { body.pattern_text = R.pattern_text; body.pattern_name = R.pattern_name; }
  return body;
}

async function analyze() {
  if (S.src === "file" && !S.profile_text) { showError("Choose a .PRO profile file to begin."); setBusy(false); return; }
  if (S.ant === "custom" && !S.pattern_text) { showError("Choose an antenna pattern file to begin."); setBusy(false); return; }
  const req = snapshot(), my = ++seq;
  if (inflight) inflight.abort();
  inflight = new AbortController();
  setBusy(true);
  try {
    if (req.soil === USDA) {
      const said = soilNote;
      req.ground = await usdaGround(req);
      if (my !== seq) return;
      if (!req.ground) { req.soil = S.soil = "average"; $("soil").value = S.soil; writeHash(); }
      if (!req.ground || soilNote !== said) buildHeights();
    }
    const r = await fetch("/api/analyze", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload(req)), signal: inflight.signal,
    });
    const data = await r.json();
    if (!r.ok) throw new Error(apiError(data.detail));
    if (my !== seq) return;            // a newer request is on its way
    data.req = req;
    last = data;
    showError(null);
    const old = pins.findIndex((p) => p.ab);
    if (old >= 0 && pins[old].ab !== keyA()) pins.splice(old, 1);      // it was worked out with other settings
    render();
    spotA();
  } catch (e) {
    if (e.name !== "AbortError" && my === seq) showError(e.message);
  } finally {
    if (my === seq) setBusy(false);
  }
}

function setBusy(b) {
  document.querySelector(".live").classList.toggle("busy", b);
  $("live-msg").textContent = b ? "Calculating…" : "Updates automatically";
  $("results").classList.toggle("loading", b && !!last);
  $("results").setAttribute("aria-busy", String(b));
}
function apiError(detail) {
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) return detail.map(e => `${e.loc?.at(-1) || "Setting"}: ${e.msg}`).join(". ");
  return "Couldn't calculate this setup. Check your settings and try again.";
}
function showError(msg) {
  $("error").hidden = !msg;
  $("error").textContent = msg || "";
}

// ------------------------------------------------------------------ station panel
function segment(id, value, onPick) {
  const el = $(id);
  el.querySelectorAll("button").forEach((b) => {
    b.classList.toggle("on", b.dataset.v === String(value));
    b.setAttribute("aria-pressed", String(b.dataset.v === String(value)));
    b.onclick = () => {
      el.querySelectorAll("button").forEach((x) => {
        x.classList.toggle("on", x === b);
        x.setAttribute("aria-pressed", String(x === b));
      });
      onPick(b.dataset.v);
    };
  });
}

let needleAngle = null, needleShown = null, needleAnim = 0, needleDone = 0;
// The needle rotates about the dial's hub at (0,0) via the SVG transform attribute,
// so it doesn't depend on CSS transform-origin rules, which browsers resolve differently for SVG.
function turnNeedle(target, instant) {
  const el = $("needle");
  cancelAnimationFrame(needleAnim);
  clearTimeout(needleDone);
  if (instant || needleShown === null || matchMedia("(prefers-reduced-motion: reduce)").matches) {
    needleShown = target;
    el.setAttribute("transform", `rotate(${target})`);
    return;
  }
  const from = needleShown, t0 = performance.now(), dur = 260;
  const step = (now) => {
    const k = Math.min(1, (now - t0) / dur), e = 1 - Math.pow(1 - k, 3);
    needleShown = from + (target - from) * e;
    el.setAttribute("transform", `rotate(${needleShown})`);
    if (k < 1) needleAnim = requestAnimationFrame(step);
  };
  needleAnim = requestAnimationFrame(step);
  // animation frames don't run in background tabs; always land on the final angle
  needleDone = setTimeout(() => {
    cancelAnimationFrame(needleAnim);
    needleShown = target;
    el.setAttribute("transform", `rotate(${target})`);
  }, dur + 60);
}
function buildCompass() {
  const g = $("ticks");
  for (let d = 0; d < 360; d += 5) {
    const major = d % 90 === 0, mid = d % 30 === 0;
    if (!major && !mid && d % 10) continue;
    const r1 = 55, r2 = major ? 46 : mid ? 49 : 51.5;
    const a = (d * Math.PI) / 180;
    const line = document.createElementNS("http://www.w3.org/2000/svg", "line");
    line.setAttribute("x1", r1 * Math.sin(a)); line.setAttribute("y1", -r1 * Math.cos(a));
    line.setAttribute("x2", r2 * Math.sin(a)); line.setAttribute("y2", -r2 * Math.cos(a));
    line.setAttribute("class", "tick" + (major || mid ? " major" : ""));
    g.appendChild(line);
  }
  const svg = $("compass");
  const pick = (ev) => {
    const box = svg.getBoundingClientRect();
    const x = ev.clientX - (box.left + box.width / 2), y = ev.clientY - (box.top + box.height / 2);
    if (Math.hypot(x, y) < 4) return;
    setHeading((Math.atan2(x, -y) * 180) / Math.PI);
  };
  let dragging = false;
  svg.addEventListener("pointerdown", (e) => { dragging = true; svg.classList.add("dragging"); try { svg.setPointerCapture(e.pointerId); } catch { /* pointer already gone */ } pick(e); });
  svg.addEventListener("pointermove", (e) => dragging && pick(e));
  const end = () => { dragging = false; svg.classList.remove("dragging"); };
  svg.addEventListener("pointerup", end);
  svg.addEventListener("pointercancel", end);
  svg.addEventListener("keydown", (e) => {
    const step = e.shiftKey ? 10 : 1;
    if (e.key === "ArrowRight" || e.key === "ArrowUp") { setHeading(S.brg + step); e.preventDefault(); }
    if (e.key === "ArrowLeft" || e.key === "ArrowDown") { setHeading(S.brg - step); e.preventDefault(); }
  });
}

// Quick aim areas: button name, name in a sentence, and the region whose arrival angles are really from there.
const AREAS = {
  EU: ["Europe", "Europe", "EU"], JA: ["Japan", "Japan", "JA"], AS: ["Asia", "mainland Asia"], OC: ["Oceania", "Oceania", "OC"],
  SA: ["S. America", "South America", "SA"], AF: ["S. Africa", "southern Africa", "AF"], NA: ["N. America", "North America", "US"], Carib: ["Caribbean", "the Caribbean"],
};
// Said when stations in the region are all around, or when the area aimed at has no arrival angles of its own and another region's are used.
function areaNote(R, q) {
  if (q.near) return `You're in or close to this region, so its stations can be in any direction. This score is for the land toward ${R.brg}° only.`;
  return R.to && R.src === "map" && q.region !== AREAS[R.to][2]
    ? `There's no signal data for ${AREAS[R.to][1]} from here, so this score uses ${escapeHtml(q.region_name)}, the closest match.` : "";
}
const wayTo = (deg) => (S.lp ? norm360(deg + 180) : deg);   // Quick aim headings come as the short way
function aimAt({ name, deg, region }) {
  S.to = name; S.region = region;
  setHeading(wayTo(deg), true, true);
}
let quickAreas = [];
function drawQuickAim() {
  const b = $("long-path");
  b.classList.toggle("on", S.lp); b.setAttribute("aria-pressed", S.lp);
  $("dx").innerHTML = "";
  quickAreas.forEach((area) => {
    const { name, region } = area, deg = wayTo(area.deg), label = AREAS[name] ? AREAS[name][0] : name;
    const b = document.createElement("button");
    b.textContent = `${label} ${deg}°`;
    b.dataset.deg = deg; b.dataset.name = name; b.dataset.region = region || "";
    b.title = `${S.lp ? "Long path" : "Great-circle"} heading from your tower to ${AREAS[name] ? AREAS[name][1] : name}`;
    b.onclick = () => aimAt(area);
    $("dx").appendChild(b);
  });
  markAim();
  globeOverlay();
}
// Same place, the other way around the globe: the antenna turns half a circle.
function toggleLongPath() {
  S.lp = !S.lp;
  setHeading(S.brg + 180, true, true);
  drawQuickAim();
}
function markAim() {
  const shown = S.region || (last && last.aoa && last.aoa.region);
  document.querySelectorAll("#dx button").forEach((b) =>
    b.classList.toggle("on", S.to ? b.dataset.name === S.to : +b.dataset.deg === S.brg && !!shown && b.dataset.region === shown));
}

// Turning the antenna by hand lets go of the Quick aim button; a region picked from the list stays.
function setHeading(d, run = true, keepArea = false) {
  S.brg = norm360(d);
  if (run && !keepArea && S.to) { S.to = null; S.region = null; }
  // turn the needle the short way round
  needleAngle = needleAngle === null ? S.brg : needleAngle + ((((S.brg - needleAngle) % 360) + 540) % 360) - 180;
  turnNeedle(needleAngle, $("compass").classList.contains("dragging"));
  $("compass").setAttribute("aria-valuenow", S.brg);
  $("brg-num").textContent = S.brg;
  $("brg-name").textContent = compassName(S.brg);
  $("brg").value = S.brg;
  markAim();
  globeOverlay();
  updateMapLine();
  if (run) schedule();
}

async function refreshHeadings(reaim = false) {
  const { lat, lon } = S;
  try {
    const r = await fetch(`/api/headings?lat=${lat}&lon=${lon}`);
    const list = await r.json();
    if (lat !== S.lat || lon !== S.lon) return;   // moved again meanwhile
    quickAreas = list;
    drawQuickAim();
    // a new location keeps the place aimed at, so the heading to it changes
    const cur = reaim && list.find((x) => x.name === S.to);
    if (cur && (wayTo(cur.deg) !== S.brg || cur.region !== S.region)) aimAt(cur);
  } catch (e) { /* headings are a convenience */ }
}

// Parks on the Air: any park in the world by its number, with its best spots where POTA Terrain has ranked them.
const POTA_TERRAIN = "https://k5ohy.github.io/pota-terrain/";
let parkAsked = 0;
async function findPark(ref) {
  const n = ++parkAsked, say = (t) => { $("find-msg").textContent = t; };
  const json = async (url) => { const r = await fetch(url); if (!r.ok) throw new Error(url); return r.json(); };
  say("Looking up the park…");
  // the ranked spots are an extra: without them the park still opens at its pin
  const ranked = json(`${POTA_TERRAIN}parks.json`).then(async (L) => {
    const hit = L.find((p) => p[0] === ref);
    if (!hit) return null;
    const area = hit[2].split(" ")[0];
    return { area, park: (await json(`${POTA_TERRAIN}${area}.json`)).find((p) => p.id === ref) };
  }).catch(() => null);
  let p;
  try { p = await json(`https://api.pota.app/park/${ref}`); }
  catch (e) { if (n === parkAsked) say("The POTA park list didn't answer. Try again in a moment."); return; }
  const got = await ranked;
  if (n !== parkAsked) return;
  if (!p) { say(`There's no POTA park numbered ${ref}.`); return; }
  const name = `${p.name} ${p.parktypeDesc || ""}`.trim(), spots = got && got.park ? parkSpots(got.park) : [];
  if (!spots.length) {
    if (!p.latitude && !p.longitude) { say(`POTA has no location for ${name}. Find it on the map.`); return; }
    setLocation(p.latitude, p.longitude, true, true);
    say(`Found ${name}. The pin is where POTA lists the park, so tap the map where you'd set up.`);
    return;
  }
  say(`Found ${name}. Pick a spot, or tap your own on the map.`);
  const box = $("park-spots");
  box.innerHTML = spots.map((s, i) => `<button class="btn" data-i="${i}" aria-pressed="false"><span>${s.label}</span><b>${s.score}</b></button>`).join("")
    + `<p class="hint">Scores are for a 20 m dipole at 30 ft, compared with flat ground. <a href="${POTA_TERRAIN}#${got.area}/${ref}" target="_blank" rel="noopener">See this park on POTA Terrain</a></p>`;
  box.hidden = false;
  const pick = (i) => {
    setLocation(spots[i].lat, spots[i].lon, true, true);
    box.querySelectorAll("button").forEach((b, j) => b.setAttribute("aria-pressed", String(j === i)));
  };
  box.onclick = (e) => { const b = e.target.closest("button"); if (b) pick(+b.dataset.i); };
  pick(0);
}
/** A ranked park's best spots by car and by trail, toward the US and for DX; one entry where both are the same place. */
function parkSpots(park) {
  const out = [], db = (v) => `${v > 0 ? "+" : v < 0 ? "−" : ""}${Math.abs(v).toFixed(1)} dB`;
  for (const [mode, how] of [["drive", "Best by car"], ["walk", "Best on foot"]]) {
    const { e: us, d: dx } = park.m[mode] || {};
    if (us && dx && us.a === dx.a && us.o === dx.o) out.push({ lat: us.a, lon: us.o, label: `${how}, US and DX`, score: `${db(us.e)}, ${db(us.d)}` });
    else {
      if (us) out.push({ lat: us.a, lon: us.o, label: `${how} toward the US`, score: db(us.e) });
      if (dx) out.push({ lat: dx.a, lon: dx.o, label: `${how} for DX`, score: db(dx.d) });
    }
  }
  return out;
}

function setLocation(lat, lon, run = true, recenter = false) {
  lat = +lat; lon = +lon;
  if (!isFinite(lat) || !isFinite(lon) || Math.abs(lat) > 85 || Math.abs(lon) > 180) { showError("Use latitude between −85 and 85, and longitude between −180 and 180."); return; }
  S.lat = +lat.toFixed(5); S.lon = +lon.toFixed(5);
  $("lat").value = S.lat; $("lon").value = S.lon;
  refreshHeadings(run);
  updateMapMarker(recenter);
  drawGlobe();
  locText();
  if (run) schedule();
}

const ROLE = { 1: ["Height"], 2: ["Bottom", "Top"], 3: ["Bottom", "Middle", "Top"], 4: ["Bottom", "Lower middle", "Upper middle", "Top"] };
function buildHeights() {
  const box = $("heights");
  box.innerHTML = "";
  if (isVert(S.ant)) { buildVertical(box); return; }
  const max = Math.max(S.units === "ft" ? 250 : 75, ...S.hs.map(toDisp)), min = 1;
  const step = S.units === "ft" ? 1 : 0.5;   // for the arrows and slider; any height can still be typed
  [...S.hs.keys()].reverse().forEach((i) => {   // top antenna first, like a tower drawing
    const row = document.createElement("div");
    row.className = "hrow";
    const name = S.n === 1 ? "Height" : `${ROLE[S.n][i]} antenna`;
    row.innerHTML = `<div class="height-row"><label class="caps">${name}</label>
      <div class="suffix big"><input type="number" min="1" step="${step}" value="${fmtLen(S.hs[i])}" aria-label="${name}"><span>${u()}</span></div></div>
      <input type="range" min="${min}" max="${max}" step="${step}" value="${fmtLen(S.hs[i])}" aria-label="${name} slider">`;
    const [num, range] = row.querySelectorAll("input");
    const set = (v) => {
      if (!(v > 0)) return;
      S.hs[i] = fromDisp(v);
      num.value = Number(v.toFixed(1)); range.value = Number(v.toFixed(1));
      stackNote(); schedule(350);
    };
    num.addEventListener("change", () => set(+num.value));
    range.addEventListener("input", () => set(+range.value));
    box.appendChild(row);
  });
  stackNote();
}

// The vertical's ground constants from the USDA soil survey, by the method of K5OHY's Ground Constants page (soil.js).
// null, with the reason in soilNote, where there is no answer.
let soilNote = "";
async function usdaGround(R) {
  if (R.src !== "map") { soilNote = "The estimate needs a spot on the map, so this uses average soil."; return null; }
  if (!inUS(R.lat, R.lon)) { soilNote = "The USDA survey only covers the US, so this uses average soil."; return null; }
  try {
    const soil = await import("/static/soil.js?v=1"), found = await soil.soilAt(R.lat, R.lon);
    if (!found) { soilNote = "The survey has no soil for this spot, so this uses average soil."; return null; }
    const g = soil.groundConstants(found, R.wet, R.mhz || BAND_MHZ[R.band]);
    soilNote = "";
    return { ...g, name: found.name, nearby: found.nearby };
  } catch {
    soilNote = "The USDA soil service didn't answer, so this uses average soil. Try again in a minute.";
    return null;
  }
}
const groundText = (g) => `${g.sig < 10 ? g.sig.toFixed(1) : Math.round(g.sig)} mS/m, dielectric constant ${Math.round(g.eps)}`;

// The vertical: how high its base is and how many radials, from the setups Antenna Bench has numbers for.
function buildVertical(box) {
  const V = options.vertical;
  const pick = (label, name, vals, now, say, set) => {
    const row = document.createElement("label");
    row.className = "vert-row";
    row.innerHTML = `<span class="caps">${label}</span><select aria-label="${name}">` +
      vals.map((v) => `<option value="${v}"${v === now ? " selected" : ""}>${say(v)}</option>`).join("") + "</select>";
    row.querySelector("select").addEventListener("change", (e) => { set(e.target.value); schedule(); });
    box.appendChild(row);
  };
  pick("Base", "Height of the base", V.bases_ft, S.hs[0], (v) => (v ? `${fmtLen(v)} ${u()} up` : "Ground"), (v) => { S.hs = [+v]; });
  pick("Radials", "Number of radials", V.radials, S.nr, (v) => v, (v) => { S.nr = +v; });
  const usda = S.soil === USDA, setSoil = (v) => { S.soil = v; $("soil").value = v; soilNote = ""; buildHeights(); box.querySelector("select[aria-label=Soil]").focus(); };
  pick("Soil", "Soil", usda ? [...V.soils, USDA] : V.soils, S.soil, (v) => (v === USDA ? "USDA estimate" : options.soils.find((s) => s.id === v).label), setSoil);
  if (usda) pick("Ground", "How wet the ground is", WETNESS.map((w) => w[0]), S.wet, (v) => WETNESS.find((w) => w[0] === v)[1], (v) => { S.wet = v; });
  else {
    const b = document.createElement("button");
    b.type = "button"; b.className = "linkbtn vert-usda"; b.id = "soil-usda";
    b.textContent = "Estimate it from the USDA soil survey";
    b.onclick = () => { setSoil(USDA); schedule(); };
    box.appendChild(b);
  }
  if (soilNote) { const p = document.createElement("p"); p.className = "hint"; p.textContent = soilNote; box.appendChild(p); }
}

function stackNote() {
  if (isVert(S.ant)) return;
  const note = document.createElement("p");
  note.className = "hint";
  const hs = [...S.hs].sort((a, b) => a - b);
  const lamFt = 983.57 / effMhz();
  if (S.custom.trim()) note.textContent = "Custom heights from More settings are in use.";
  else if (S.n > 1 && hs.some((h, i) => i && h - hs[i - 1] < lamFt / 2 - 0.5))
    note.textContent = `Spacing is under a half wavelength on ${S.band.toUpperCase()} (${fmtLen(lamFt / 2)} ${u()}). Coupling between antennas isn't modeled, so treat this as rough.`;
  else if (S.n > 1) note.textContent = "Fed in phase, with equal power.";
  else if (antInfo(S.ant)?.loop_wl) {   // a loop's height is a point inside it, so say where its wires are
    const [below, above] = antInfo(S.ant).loop_wl.map((x) => x * lamFt), len = (ft) => `${Math.round(toDisp(ft))} ${u()}`;
    note.textContent = S.hs[0] - below < 6.5 ? `Too low for ${S.band.toUpperCase()}: use ${Math.ceil(toDisp(below + 7))} ${u()} or more.`
      : `On ${S.band.toUpperCase()}: bottom wire at ${len(S.hs[0] - below)}, top at ${len(S.hs[0] + above)}.`;
  }
  const old = $("heights").querySelector(":scope > .hint");
  if (old) old.remove();
  if (note.textContent) $("heights").appendChild(note);
}

function setAntenna(id) {
  const was = isVert(S.ant), now = isVert(id);
  if (!was && now) { horizSaved = { n: S.n, hs: S.hs.slice(), soil: S.soil === USDA ? "average" : S.soil }; }
  S.ant = id;
  if (now) { if (!was) S.hs = [4]; fitVertical(); }
  else if (was) {
    S.n = horizSaved?.n || 1; S.hs = horizSaved?.hs || [40]; segment("stack", S.n, (v) => setStack(+v));
    S.soil = horizSaved?.soil || (S.soil === USDA ? "average" : S.soil); $("soil").value = S.soil; soilNote = "";
  }
  kindUI();
  buildHeights();
  schedule();
}

// Keep the vertical to the bands, soils and setups there are numbers for.
function fitVertical() {
  const V = options.vertical, near = (list, v) => list.reduce((a, b) => (Math.abs(b - v) < Math.abs(a - v) ? b : a));
  S.n = 1; S.hs = [near(V.bases_ft, S.hs[0] ?? 4)]; S.nr = near(V.radials, S.nr);
  if (!V.soils.includes(S.soil) && S.soil !== USDA) { S.soil = "average"; $("soil").value = S.soil; }
  if (!V.bands.includes(S.band)) { S.band = S.band === "160m" || S.band === "80m" || S.band === "60m" ? "40m" : "20m"; S.mhz = null; mhzBox(); markBand(); }
}
const markBand = () => document.querySelectorAll("#band button").forEach((b) => b.classList.toggle("on", b.dataset.v === S.band));

const vertOpen = () => store.get("vertical") === "1";
function fillAntennas() {
  const groups = [["wire", "Simple wire antennas"], ["hfta", "Yagi beams"], ["modeled", "Other beams"],
    ["import", "Your own"], ["vertical", "Experimental"]];
  const groupOf = (a) => (WIRE_ANTENNAS.includes(a.id) ? "wire" : a.group || "hfta");
  $("ant").innerHTML = groups.map(([g, label]) => {
    const items = options.antennas.filter((a) => groupOf(a) === g);
    return items.length ? `<optgroup label="${label}">` + items.map((a) =>
      `<option value="${a.id}">${escapeHtml(a.label)}${a.gain_dbi != null ? ` · ${a.gain_dbi.toFixed(1)} dBi` : ""}${isVert(a.id) && !vertOpen() ? " (locked)" : ""}</option>`).join("") + "</optgroup>" : "";
  }).join("");
  $("ant").value = S.ant;
}
// The warning comes first. Closing it any other way than "Unlock it" leaves the antenna as it was.
function askVertical() {
  const box = $("vertical-info");
  $("vert-go").textContent = isVert(S.ant) ? "Got it" : vertOpen() ? "Use the vertical" : "I understand, unlock it";
  $("vert-no").hidden = false;
  $("vert-no").textContent = isVert(S.ant) ? "Lock it again" : "Not now";
  box.showModal();
  box.scrollTop = 0;
}
function bindVertical() {
  const box = $("vertical-info");
  $("vert-open").onclick = askVertical;
  $("vert-trust").onclick = askVertical;
  $("vert-from-intro").onclick = () => { $("intro").close(); askVertical(); };
  $("vert-x").onclick = () => box.close();
  $("vert-go").onclick = () => {
    store.set("vertical", "1");
    vertAgreed = true;
    box.close();
    fillAntennas();
    if (!isVert(S.ant)) { setAntenna(VERT); $("ant").value = VERT; }
  };
  $("vert-no").onclick = () => {
    box.close();
    if (!isVert(S.ant)) return;
    store.set("vertical", "0");
    vertAgreed = false;
    setAntenna("dipole");
    fillAntennas();
  };
}
let vertAgreed = false;    // for browsers that keep nothing between visits

function kindUI() {
  $("ant-hint").textContent = ANT_HELP[S.ant] || "";
  const vert = isVert(S.ant);
  $("pat-field").hidden = S.ant !== "custom";
  if (S.ant === "custom" && !S.pattern_text) showError("Choose an antenna pattern file to begin.");
  $("stack-field").hidden = vert;
  $("custom-field").hidden = vert;
  $("tower-lbl").textContent = vert ? "Base, radials and soil" : "Height above ground";
  $("tower-lbl").nextElementSibling.dataset.help = vert ? "vertical" : "tower";
  $("vert-open").textContent = vert ? "Experimental" : "Horizontal only";
  $("vert-open").title = vert ? "What the vertical's numbers are based on" : "Unlock an experimental vertical";
  $("vert-note").hidden = !vert;
  $("tab-heights").hidden = vert;
  $("sweep-step").value = vert ? "10" : "5";    // the vertical takes several times longer for each heading
  if (vert) $("tab-plan").hidden = true;
  tabAvailable();
  const V = options.vertical;
  document.querySelectorAll("#band button").forEach((b) => { b.disabled = vert && !V.bands.includes(b.dataset.v); });
  document.querySelectorAll("#soil option").forEach((o) => { o.disabled = o.value === USDA ? !vert : vert && !V.soils.includes(o.value); });
}

function setStack(n) {
  const top = Math.max(...S.hs);
  S.n = n;
  S.hs = Array.from({ length: n }, (_, i) => (top * (i + 1)) / n);
  buildHeights();
  schedule();
}

function fillDistances() {
  $("dist").innerHTML = DISTANCES.map((km) =>
    `<option value="${km}">${S.units === "m" ? `${km} km` : `${(km / 1.609344).toFixed(1)} mi (${km} km)`}</option>`).join("");
  $("dist").value = String(S.dist);
}

function setUnits(v) {
  if (v !== S.units && S.custom.trim()) {
    S.custom = S.custom.replace(/,/g, " ").split(/\s+/).filter(Boolean).map(t => {
      const star = t.endsWith("*") ? "*" : "";
      const val = Number(t.replace("*", ""));
      return Number.isFinite(val) ? (v === "m" ? val / FT_PER_M : val * FT_PER_M).toFixed(3) + star : t;
    }).join(" ");
    $("custom").value = S.custom;
  }
  S.units = v;
  document.querySelectorAll(".u-len").forEach((e) => (e.textContent = v));
  $("move").value = Math.round(toDisp(S.move));
  fillDistances();
  buildHeights();
  updateMapLine();
  writeHash();
  if (last) render();
}

// ------------------------------------------------------------------ map
let map = null, marker = null, beam = null, endMark = null, base = null, layerName = "sat", layerUS = null;
const LAYERS = {
  sat: () => L.tileLayer("https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
    { maxZoom: 19, attribution: "Imagery © Esri, Maxar, Earthstar Geographics" }),
  topo: (us) => us
    ? L.tileLayer("https://basemap.nationalmap.gov/arcgis/rest/services/USGSTopo/MapServer/tile/{z}/{y}/{x}",
      { maxZoom: 19, maxNativeZoom: 16, attribution: "USGS The National Map" })
    : L.tileLayer("https://{s}.tile.opentopomap.org/{z}/{x}/{y}.png",
      { maxZoom: 19, maxNativeZoom: 17, attribution: "© OpenTopoMap (CC-BY-SA), © OpenStreetMap contributors" }),
  osm: () => L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png",
    { maxZoom: 19, attribution: "© OpenStreetMap contributors" }),
};

function destination(lat, lon, brg, dist) {
  const R = 6371008.8, p1 = (lat * Math.PI) / 180, l1 = (lon * Math.PI) / 180, b = (brg * Math.PI) / 180, d = dist / R;
  const p2 = Math.asin(Math.sin(p1) * Math.cos(d) + Math.cos(p1) * Math.sin(d) * Math.cos(b));
  const l2 = l1 + Math.atan2(Math.sin(b) * Math.sin(d) * Math.cos(p1), Math.cos(d) - Math.sin(p1) * Math.sin(p2));
  return [(p2 * 180) / Math.PI, (l2 * 180) / Math.PI];
}

function setLayer(name) {
  layerName = name in LAYERS ? name : "sat";
  layerUS = inUS(S.lat, S.lon);
  if (base) map.removeLayer(base);
  base = LAYERS[layerName](layerUS).addTo(map);
  store.set("layer", layerName);
}

/** A spot picked on the map. The map repeats the world sideways, so scrolling left from the US reaches a copy of Japan
    at -221 degrees: move the view the same number of whole turns, which looks the same, and use the real longitude. */
function pick(at) {
  const turn = -360 * Math.floor((at.lng + 180) / 360), c = map.getCenter();
  if (turn) map.setView([c.lat, c.lng + turn], map.getZoom(), { animate: false });
  setLocation(at.lat, at.lng + turn);
}

function initMap() {
  map = L.map("map", { zoomControl: true, attributionControl: true });
  map.attributionControl.setPrefix(false);
  marker = L.marker([S.lat, S.lon], { draggable: true, title: "Tower (drag to move)" }).addTo(map);
  marker.on("dragend", () => pick(marker.getLatLng()));
  beam = L.polyline([], { color: TOWER, weight: 3, opacity: 0.95 }).addTo(map);
  endMark = L.circleMarker([S.lat, S.lon], { radius: 4, color: TOWER, fillColor: "#0e151c", fillOpacity: 1, weight: 2 })
    .bindTooltip("", { permanent: true, direction: "right", className: "end-label", offset: [6, 0] }).addTo(map);
  map.on("click", (e) => pick(e.latlng));
  const saved = store.get("layer");
  segment("layers", saved in LAYERS ? saved : "sat", (v) => setLayer(v));
  setLayer(saved in LAYERS ? saved : "sat");
  updateMapLine();
  fitMap();
  // Leaflet measures its box once; re-measure whenever the layout settles or changes.
  let fitted = false;
  new ResizeObserver(() => {
    map.invalidateSize();
    if (!fitted && $("map").clientWidth > 50) { fitted = true; fitMap(); }
  }).observe($("map"));

  $("enlarge").onclick = () => toggleBigMap();
  document.addEventListener("keydown", (e) => { if (e.key === "Escape" && $("mapbox").classList.contains("big")) toggleBigMap(false); });
}

function fitMap() {
  const end = destination(S.lat, S.lon, S.brg, S.dist * 1000);
  map.fitBounds(L.latLngBounds([[S.lat, S.lon], end]), { padding: [30, 30], maxZoom: 15 });
}

function toggleBigMap(force) {
  const box = $("mapbox"), big = force ?? !box.classList.contains("big");
  box.classList.toggle("big", big);
  document.body.classList.toggle("map-open", big);
  $("enlarge").title = big ? "Shrink map" : "Enlarge map";
  $("enlarge").classList.toggle("done", big);
  $("enlarge").innerHTML = big ? "Done"
    : '<svg viewBox="0 0 24 24" class="ico"><path d="M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5"/></svg>';
  setTimeout(() => { map.invalidateSize(); map.panTo([S.lat, S.lon]); }, 60);
}

function updateMapMarker(recenter) {
  if (!map) return;
  marker.setLatLng([S.lat, S.lon]);
  if (layerName === "topo" && inUS(S.lat, S.lon) !== layerUS) setLayer("topo");
  updateMapLine();
  if (recenter) map.setView([S.lat, S.lon], 16);
}
function updateMapLine() {
  if (!beam) return;
  const end = destination(S.lat, S.lon, S.brg, S.dist * 1000);
  beam.setLatLngs([[S.lat, S.lon], end]);
  endMark.setLatLng(end).setTooltipContent(`${S.brg}° · ${fmtKm(S.dist)}`);
}

// ------------------------------------------------------------------ rendering
const fmtAng = (a, edge) => (edge ? `${+a}° (straight up)` : `${+a}°`);
const sign = (x) => (Math.abs(x) < 0.05 ? "±" : x > 0 ? "+" : "−") + Math.abs(x).toFixed(1);

// "60 ft" for one antenna; "Antennas at 35 ft and 70 ft" for a stack.
function heightsText(hs) {
  const t = hs.map((h) => `${fmtLen(h)} ${u()}`);
  if (t.length === 1) return t[0];
  return "Antennas at " + (t.length === 2 ? t.join(" and ") : t.slice(0, -1).join(", ") + " and " + t.at(-1));
}

// The server's generic-antenna warning is part of the recorded test results, so it's reworded here.
const plainWarning = (t) => (/^(Generic|Modeled) antenna/.test(t)
  ? "This is a typical antenna of its kind, not a particular brand. Yours may differ a little."
  : t.startsWith("Stack model omits") ? "Stacked antennas affect each other a little, and feed lines lose some power. Neither is counted here." : t);

function render() {
  const d = last, s = d.summary, R = d.req;
  const hs = d.heights_ft.slice().sort((a, b) => a - b);
  const where = R.src === "map" ? `${R.brg}° ${compassName(R.brg)}` : (R.profile_name || "Profile file");
  const htxt = d.kind === "vertical"
    ? `${hs[0] ? `base ${fmtLen(hs[0])} ${u()} up` : "on the ground"}, ${R.nr} radials`
    : heightsText(hs);
  $("title").textContent = `${d.label} · ${R.band.toUpperCase()}`;
  $("result-location").textContent = `${htxt} · ${where}` + (R.src === "map" ? ` · ${R.lat.toFixed(4)}, ${R.lon.toFixed(4)}` : "");
  $("model-note").textContent = [d.model.note, ...d.warnings].join(" ");
  $("result-warnings").replaceChildren(...d.warnings.map(plainWarning).map(t => { const li = document.createElement("li"); li.textContent = t; return li; }));
  const srcCls = /^(USGS|Canada)/.test(d.source) ? "badge src dep" : "badge src";
  $("badges").innerHTML = `<span class="badge">${R.band.toUpperCase()} · ${d.freq} MHz</span>` +
    `<span class="${srcCls}" title="Terrain data source">${d.source}</span>` +
    `<span class="badge">${R.ground ? groundText(R.ground) : `${d.soil} ground`}</span>` +
    (d.kind === "vertical" ? `<span class="badge vert" title="OpenHFTA is horizontal only; the vertical uses our own model">Experimental vertical</span>` : "");
  $("ant-hint").textContent = d.kind === "vertical"
    ? "A whip a quarter wave long. Equally strong all around over flat ground, so any difference by direction is your land or water."
    : ANT_HELP[R.ant] || "";

  const approx = (est) => (est ? "≈" : "");
  // Two scopes, never merged: the OpenHFTA range (0.25–34.5°) and the full 0.25–90° range.
  const peakText = (core, full, extra) => {
    if (d.kind === "vertical") return `at ${core.deg}° elevation, looking up to 34.5° · experimental vertical model`;
    let t = `at ${core.deg}° elevation${core.at_edge ? " (the range limit; the pattern may keep rising above it)" : ""} · within the OpenHFTA range 0.25–34.5°${extra || ""}`;
    if (full && full.deg !== core.deg)
      t += `<br><span class="muted">Experimental, not validated: ≈${full.dbi.toFixed(1)} dBi at ${full.deg}°${full.at_edge ? " (straight up)" : ""}` +
        (full.method === "continuation" ? " from the simpler model above 35°" : ` (${full.method})`) + "</span>";
    return t;
  };
  const headline = (core, full) => (core ? `${core.dbi.toFixed(1)}` : `≈${full.dbi.toFixed(1)}`) + "<small>dBi</small>";
  $("s-peak").innerHTML = headline(s.core_peak, s.full_peak);
  $("s-peak-sub").innerHTML = peakText(s.core_peak, s.full_peak);
  const low = s.low_delta;
  const pr = s.metrics.low.power_ratio_db;
  $("s-low").innerHTML = low === null ? "–" :
    `<div class="row"><b>${sign(low)} dB</b><span>mean difference</span></div>` +
    (pr === null ? "" : `<div class="row"><b>${sign(pr)} dB</b><span>average-power ratio</span></div>`);
  $("s-low").className = "val pair" + (low >= 1 ? " good" : low <= -1 ? " bad" : "");
  const mL = s.metrics.low, mH = s.metrics.high;
  const est = (m) => (m.method === "OpenHFTA" ? "" : " ≈");
  $("s-low-sub").innerHTML = `terrain vs flat over ${mL.range_deg[0]}–${mL.range_deg[1]}°${est(mL)}. ` +
    `A pattern comparison, not a prediction of contacts or DX.` +
    (mH.mean_db_diff === null ? "" : `<br>${mH.range_deg[0]}–${mH.range_deg[1]}°: ${sign(mH.mean_db_diff)} dB mean, ` +
      `${sign(mH.power_ratio_db)} dB power${est(mH)}`);
  $("s-flat").innerHTML = headline(s.core_flat_peak, s.full_flat_peak);
  $("s-flat-sub").innerHTML = peakText(s.core_flat_peak, s.full_flat_peak, ", same antenna and height");
  const slope = s.slope_deg, word = slope > 0.05 ? "Rises" : slope < -0.05 ? "Falls" : "Flat";
  $("s-ground").innerHTML = word === "Flat" ? "Flat" : `${word} ${Math.abs(slope).toFixed(1)}°`;
  $("s-ground-sub").textContent = `over the first ${fmtKm(s.slope_over_km)}` +
    (s.horizon_deg > 0 ? `; hills block the view below ${s.horizon_deg}°` : "; clear view to the horizon");

  const v = $("verdict");
  const toward = R.src === "map" ? `toward ${compassName(R.brg)}` : "on this profile";
  const range = `low angles (${R.low[0]}–${R.low[1]}°)`;
  const vt = s.verdict || {};
  v.className = "verdict" + (vt.tone === "good" ? " good" : vt.tone === "bad" ? " bad" : "");
  v.textContent = low === null ? "" : vt.text + (mL.power_ratio_db === null ? "" :
    ` Average-power ratio over the same angles: ${sign(mL.power_ratio_db)} dB. Neither figure is weighted by arrival angle.`);

  drawAnswer();
  drawPattern();
  drawScore();
  drawTerrain();
  drawQuality();
  $("sweep-card").hidden = R.src !== "map";
  $("tab-around").hidden = R.src !== "map";
  $("tab-plan").hidden = R.src !== "map" || d.kind === "vertical";
  drawPlanPicks();
  tabAvailable();

  const lobeList = (arr) => arr.map(([g, a, m]) => `<li><b>${g.toFixed(1)} dBi</b> at ${a}°${m && m !== "OpenHFTA" ? ` <span class=estimate-mark title="${m}">≈</span>` : ""}</li>`).join("");
  $("lobes-terrain").innerHTML = lobeList(d.lobes.terrain);
  $("lobes-flat").innerHTML = lobeList(d.lobes.flat);
  $("sel").querySelector("tbody").innerHTML = d.selected.map((r) =>
    `<tr class="${r.method === "experimental" ? "estimate-row" : ""}"><td>${r.angle}°${r.method === "experimental" ? ' <span title="Experimental estimate">≈</span>' : ""}</td><td>${r.terrain.toFixed(1).replace("-", "−")}</td><td>${r.flat.toFixed(1).replace("-", "−")}</td>
     <td class="${r.diff >= 1 ? "pos" : r.diff <= -1 ? "neg" : ""}">${sign(r.diff)}</td></tr>`).join("");
  renderPins();
  inspectAngle();
}

// The result in plain words. The site score leads when there is one, because it counts the
// angles signals really use; otherwise the low-angle comparison does.
const LITTLE_DB = 1;   // smaller differences aren't worth acting on
function drawAnswer() {
  markAim();
  const d = last, s = d.summary, R = d.req, q = d.aoa && d.aoa.pct && d.aoa.fom_delta_db !== null ? d.aoa : null;
  const db = q ? q.fom_delta_db : s.low_delta;
  const place = q ? q.region_name : R.src === "map" ? (R.to ? AREAS[R.to][1] : compassName(R.brg)) : "";
  const to = place ? ` toward ${place}` : " in this direction";
  const tone = db === null ? "" : db >= LITTLE_DB ? "good" : db <= -LITTLE_DB ? "bad" : "even";
  $("answer").className = "answer " + tone;
  $("answer-head").textContent = tone === "good" ? `Your land helps${to}.` : tone === "bad" ? `Your land hurts${to}.`
    : tone === "even" ? `Your land makes little difference${to}.` : "There isn't enough data to compare here.";
  const watts = Math.round(100 * Math.pow(10, db / 10));
  $("answer-sub").innerHTML = db === null ? "" : `<b>${sign(db)} dB</b> compared with flat ground, on average. ` +
    (q ? (tone === "even" ? "That's too small to notice on the air." : `That's like running ${watts} watts instead of 100, with the same antenna.`)
      : `This looks at low angles (${R.low[0]}–${R.low[1]}°), which usually travel farthest.`);
  const facts = [], pk = s.core_peak || s.full_peak;
  if (pins.length) {
    const p = pins[pins.length - 1], v = versusPin(p);
    if (v.tone && !p.ab) facts.push(`<b class="${v.tone}">${sign(v.db)} dB</b> compared with your saved ${escapeHtml(p.label)}, ${escapeHtml(v.basis)}.`);
  }
  if (d.vertical) {
    const w = d.vertical.water_m, far = w.length && w[0][0] * FT_PER_M;
    if (w.length) facts.push(`Salt water ahead, ${far < 60 ? "right in front of you" : `about <b>${Math.round(toDisp(far) / 10) * 10} ${u()}</b> away`}. It helps a vertical at low angles, and it's counted here. The shoreline can be off by about ${S.units === "m" ? "30 m" : "100 ft"}.`);
    const g = R.ground;
    facts.push(g ? `Soil from the USDA survey: ${g.nearby ? `there's none to go by at this exact spot${g.name ? ` (${escapeHtml(g.name)})` : ""}, so this uses soils within ${fmtKm(g.nearby)}` : `<b>${escapeHtml(g.name)}</b>`}. On ${R.band.toUpperCase()} that's about <b>${groundText(g)}</b> when ${WETNESS.find((w) => w[0] === R.wet)[1].toLowerCase()}. It's an estimate, not a measurement. <a href="https://k5ohy.github.io/Ground_Constants/" target="_blank" rel="noopener">How it's worked out</a>`
      : `These numbers assume <b>${d.soil.toLowerCase()}</b> soil. A wrong guess can move the low angles by several dB, so try the others${R.src === "map" && inUS(R.lat, R.lon) ? " or the USDA estimate" : ""} too.`);
  }
  if (d.vertical) {
    const v = d.vertical, sea = v.water_m.length && R.soil !== "salt-water";
    facts.push(`The <b>pseudo-Brewster angle (PBA)</b> is about <b>${v.pba_deg}°</b> on ${R.band.toUpperCase()} with this soil${sea ? `, but only ${v.pba_salt_deg}° over the salt water` : ""}. Below it, the bounce off the ground works against your signal, so lower is better. It's worked out for flat ground.`);
  }
  facts.push(`Your signal is strongest at <b>${pk.deg}°</b> above the horizon${pk.at_edge && pk.deg < 90 ? " or higher" : ""}.`);
  if (q) facts.push(`Signals between here and ${escapeHtml(q.region_name)} on ${R.band.toUpperCase()} most often use about <b>${q.most_common_deg}°</b>.`);
  if (q && areaNote(R, q)) facts.push(areaNote(R, q));
  else if (q && q.off_beam_deg > 20) facts.push(`You're aimed ${q.off_beam_deg}° away from ${escapeHtml(q.region_name)}, so this is the land in the direction you're aimed, not the land toward it.`);
  if (q && q.long_path) {
    const far = q.regions.find((r) => r.id === q.region);
    const trip = Math.round((S.units === "m" ? far.km : far.km / 1.609344) / 100) * 100;
    facts.push(`This is the long path: the other way around the world, about ${trip.toLocaleString("en-US")} ${S.units === "m" ? "km" : "mi"}. It's usually open only around sunrise or sunset. The angles are a rougher estimate than for the short path, so read this score as give or take a few dB.`);
  }
  const sl = s.slope_deg, dist = fmtKm(s.slope_over_km);
  facts.push(sl < -0.3 ? `The ground falls away in front of you (${Math.abs(sl).toFixed(1)}° over the first ${dist}).${s.horizon_deg > 0 ? "" : " That usually sends the signal out lower and farther."}`
    : sl > 0.3 ? `The ground rises in front of you (${sl.toFixed(1)}° over the first ${dist}). That usually pushes the signal up.`
    : `The ground is close to level for the first ${dist}.`);
  if (s.horizon_deg > 0) facts.push(`Hills hide everything lower than ${s.horizon_deg}° above the horizon.`);
  $("facts").innerHTML = facts.map((t) => `<li>${t}</li>`).join("");
  $("try-height").hidden = !q;
}

const PLOT_CONFIG = { displayModeBar: false, responsive: true, scrollZoom: false, doubleClick: false,
  showAxisDragHandles: false, showAxisRangeEntryBoxes: false, editable: false };
const baseLayout = () => ({
  font: { family: "Inter, system-ui, sans-serif", size: 12.5, color: "#e6edf2" },
  paper_bgcolor: "rgba(0,0,0,0)", plot_bgcolor: "rgba(0,0,0,0)",
  margin: { t: 12, r: 64, b: 52, l: 64 }, showlegend: false, hovermode: false, dragmode: false,
  hoverlabel: { bgcolor: "#0e151c", bordercolor: "#33475a", font: { color: "#e6edf2", family: "Inter, sans-serif" } },
});
const axis = (title, extra = {}) => ({ title: { text: title, font: { size: 12.5, color: "#9fb0bf" } }, gridcolor: "#24323f", zerolinecolor: "#33475a", linecolor: "#33475a", fixedrange: true, ...extra });

// The land of a saved setup, when it isn't the land already on the chart (another place or heading).
const sameLand = (a, b) => a.d_m.length === b.d_m.length && a.h_m.every((h, i) => Math.abs(h - b.h_m[i]) < 0.05);
function savedLands() {
  const out = [];
  pins.forEach((p, i) => {
    if (sameLand(p.land, last.profile)) return;
    const twin = out.findIndex((o) => sameLand(o.p.land, p.land));
    if (twin >= 0) out.splice(twin, 1);   // saved twice on the same land: one line, in the newer color
    out.push({ p, color: pinColor(p, i) });
  });
  return out;
}
// Ground height d meters out, straight between the profile's points.
function landAt(land, d) {
  const D = land.d_m, H = land.h_m, i = D.findIndex((x) => x >= d);
  return i < 0 ? H.at(-1) : i === 0 ? H[0] : H[i - 1] + (H[i] - H[i - 1]) * (d - D[i - 1]) / (D[i] - D[i - 1]);
}
function metersApart(a, b) {
  const rad = Math.PI / 180, s = (x) => Math.sin(x * rad / 2) ** 2;
  return 12742000 * Math.asin(Math.sqrt(s(b.lat - a.lat) + Math.cos(a.lat * rad) * Math.cos(b.lat * rad) * s(b.lon - a.lon)));
}
// What sets the two pieces of land apart, in words. The first few hundred feet and the hills on the
// horizon are what move the low angles.
const NOTE_M = 150;
function landNote(p) {
  const R = last.req, metric = S.units === "m", k = metric ? 1 : FT_PER_M, near = metric ? "150 m" : "500 ft";
  const does = (land, hor) => {
    // the biggest rise or fall on the way, so a hilltop right in front counts even if the land drops again behind it
    const steps = land.d_m.filter((m) => m < NOTE_M).map((m) => landAt(land, m)).concat(landAt(land, NOTE_M)).map((h) => h - land.h_m[0]);
    const dh = Math.round(steps.reduce((a, b) => (Math.abs(b) > Math.abs(a) ? b : a), 0) * k);
    return `${Math.abs(dh) < 3 * k ? "stays about level" : `${dh < 0 ? "drops" : "climbs"} ${Math.abs(dh)} ${u()}`} in the first ${near}, ` +
      (hor > 0 ? `and hills hide everything below ${hor}°` : "and no hills block the horizon");
  };
  let where = "";
  if (R.src === "map" && p.req.src === "map") {
    const m = metersApart(R, p.req), short = Math.round(m * k / 10) * 10;
    where = m < 5 ? `, same place aimed ${p.req.brg}° ${compassName(p.req.brg)}`
      : `, ${m < 1000 ? `${short || "under 10"} ${u()}` : fmtKm(+(m / 1000).toFixed(1))} away`;
  }
  if (p.ab) return `<b class="ab-a">A</b> The ground ${does(p.land, p.horizon)}. <b class="ab-b">B</b> It ${does(last.profile, last.summary.horizon_deg)}.`;
  return `<b>Now:</b> the ground ${does(last.profile, last.summary.horizon_deg)}. <b>Saved${where}:</b> it ${does(p.land, p.horizon)}.`;
}

let landView = "near";   // while comparing: the close-up, where two spots differ most, or the whole slice
const NEAR_M = 1000;
function drawTerrain() {
  const d = last, R = d.req, metric = S.units === "m";
  const div = metric ? 1000 : 1609.344, du = metric ? "km" : "mi", k = metric ? 1 : FT_PER_M;
  const x = d.profile.d_m.map((m) => m / div);
  const base = d.profile.h_m[0] * k;
  const rel = d.profile.h_m.map((h) => h * k - base);
  const far = d.profile.d_m.at(-1), others = savedLands(), comparing = others.length > 0;
  const near = comparing && landView === "near" && far > NEAR_M, end = near ? NEAR_M : far;
  // every line starts at the ground under its own antenna
  const saved = others.map(({ p, color }) => {
    const ms = p.land.d_m.filter((m) => m < end && m < p.land.d_m.at(-1)).concat(Math.min(end, p.land.d_m.at(-1)));
    return { p, color, x: ms.map((m) => m / div), y: ms.map((m) => (landAt(p.land, m) - p.land.h_m[0]) * k) };
  });
  const shown = rel.filter((_, i) => d.profile.d_m[i] <= end).concat((landAt(d.profile, end) - d.profile.h_m[0]) * k, ...saved.map((o) => o.y));
  const tops = d.heights_ft.map((h) => toDisp(h));
  const top = Math.max(...tops);
  const tx = 0;   // the returned profile already includes any setback, with the tower at 0
  // On big terrain (a mountain falling 3,000 ft) a 30 ft tower would be a flat stub, so draw it
  // at least 8% of the terrain span tall; the label and hover keep the real heights.
  const span0 = Math.max(...shown, 0) - Math.min(0, ...shown);
  const drawTop = Math.max(top, span0 * 0.08), sc = top > 0 ? drawTop / top : 1, notToScale = sc > 1.05;
  const lo = Math.min(0, ...shown), hi = Math.max(drawTop, ...shown), pad = (hi - lo) * 0.12 + 5;
  const range = [lo - pad * 0.6, hi + pad];
  // grey: the detailed profile; navy: the reduced profile the engine actually used
  const src = d.profile_source;
  const traces = [
    ...(src ? [{ x: src.d_m.map((m) => m / div), y: src.h_m.map((h) => h * k - base), type: "scatter", mode: "lines",
      line: { color: "#6f8294", width: 1 }, hoverinfo: "skip" }] : []),
    { x, y: rel, type: "scatter", mode: "lines", fill: "tozeroy", line: { color: NAVY, width: 2.2 },
      fillcolor: "rgba(94,200,216,0.13)", hovertemplate: `%{x:.2f} ${du}: %{y:+.0f} ${u()}<extra></extra>` },
    ...saved.map((o) => ({ x: o.x, y: o.y, type: "scatter", mode: "lines", line: { color: o.color, width: 2.4, dash: "dot" }, hoverinfo: "skip" })),
    // the sea-level scale only fits the current land, so it goes while saved land is drawn too
    ...(comparing ? [] : [{ x, y: rel.map((r) => r + base), yaxis: "y2", type: "scatter", mode: "lines", line: { width: 0 }, hoverinfo: "skip", opacity: 0 }]),
    { x: [tx, tx], y: [0, drawTop], type: "scatter", mode: "lines", line: { color: TOWER, width: 3 }, hoverinfo: "skip" },
    { x: tops.map(() => tx), y: tops.map((t) => t * sc), customdata: tops, type: "scatter", mode: "markers",
      hovertemplate: `%{customdata:.0f} ${u()} above the tower base<extra></extra>`,
      marker: { symbol: "line-ew", size: 18, line: { width: 4, color: TOWER } } },
  ];
  const layout = {
    ...baseLayout(), ...(comparing ? { margin: { t: 12, r: 18, b: 52, l: 64 } } : {}),
    xaxis: axis(`Distance from your antenna (${du})`, { zeroline: false, ...(comparing ? { range: [-0.07 * end / div, end / div] } : {}) }),
    yaxis: axis(comparing ? `Height vs. antenna (${u()})` : `Height vs. you (${u()})`, { range }),
    ...(comparing ? {} : { yaxis2: axis(`Above sea level (${u()})`, { overlaying: "y", side: "right", range: [range[0] + base, range[1] + base], showgrid: false, tickformat: ",.0f" }) }),
    annotations: comparing ? [
      // to the left of the tower, where neither piece of land runs through it
      { x: tx, y: drawTop, xanchor: "right", xshift: -12, showarrow: false, text: `<b>${Math.round(top)} ${u()}</b>`, font: { color: TOWER, size: 12.5 } },
      ...(notToScale ? [{ xref: "paper", yref: "paper", x: 1, y: 1, xanchor: "right", yanchor: "top", showarrow: false, text: "tower drawn taller than scale", font: { color: TOWER, size: 11 } }] : []),
    ] : [{ x: tx, y: drawTop, xanchor: "left", xshift: 10, showarrow: false,
      text: `<b>${Math.round(top)} ${u()}</b> (${Math.round(top + base).toLocaleString()} ${u()} above sea level)` +
        (notToScale ? `<br><span style="font-size:11px">tower drawn taller than scale</span>` : ""),
      font: { color: TOWER, size: 12.5 } }],
  };
  terrCtx = { x, rel, base, du, div, k, end: end / div, saved: others };
  $("land-legend").innerHTML = others.map(({ p, color }) => `<span class="pin-sw" style="border-color:${color}"></span>${p.ab ? "Spot A" : others.length > 1 ? `Saved: ${escapeHtml(p.label)}` : "Saved land"}`).join(" ");
  $("land-view").hidden = far <= NEAR_M;
  segment("land-view", landView, (v) => { landView = v; drawTerrain(); });
  $("land-compare").hidden = !comparing;
  $("terrain-chart").classList.toggle("comparing", comparing);
  $("land-note").innerHTML = comparing ? landNote(others.at(-1).p) : "";
  Plotly.react("terrain-chart", traces, layout, PLOT_CONFIG).then(() => terrainCursor(null));
  const gm = d.profile.h_m[0];
  $("terrain-cap").textContent = (R.src === "map" ? `Tower at ${R.lat.toFixed(5)}, ${R.lon.toFixed(5)}, ` : "") +
    `ground ${Math.round(gm)} m / ${Math.round(gm * FT_PER_M).toLocaleString()} ft. ` +
    (R.src === "map" ? `Heading ${R.brg}° ${compassName(R.brg)}; ` : "") +
    `${d.source} terrain every ${Math.round(d.spacing_m)} m to ${fmtKm((d.profile.d_m.at(-1) / 1000).toFixed(1))}.` +
    (d.reduction && d.reduction.reduced
      ? ` The engine takes ${d.reduction.max_points} points: it used ${d.reduction.points_out} of ${d.reduction.points_in}, ` +
        `keeping ridges and the horizon (largest difference ${d.reduction.max_error_m} m; grey line: the detailed profile).`
      : "");
  // where the numbers came from
  const pv = d.provenance || {}, t = pv.terrain || {}, e = pv.engine || {};
  $("prov-cap").textContent = "Data and model: " +
    [t.product, t.output_resolution, t.vertical_datum, t.retrieved && t.retrieved !== "unknown" ? `retrieved ${t.retrieved}` : null]
      .filter(Boolean).join(" · ") +
    (t.fallback_reason ? ` (fallback: ${t.fallback_reason})` : "") +
    `. Engine ${e.core || "OpenHFTA"} (${(e.sha256 || "").slice(0, 12)}…); model ${d.model_version || ""}.`;
}

// Log scale for the polar plot: 0 dB at the outer ring.
const logR = (db) => Math.pow(0.89, -Math.max(Math.min(db, 0), -40) / 2);

function drawPattern() {
  const d = last, R = d.req, A = d.angles;
  const series = [
    ...pins.map((p, i) => ({ name: p.label, g: p.gain, color: pinColor(p, i), dash: "dot", width: 2 })),
    { name: "Flat ground", g: d.flat, color: AMBER, dash: "dash", width: 2.2 },
    { name: "Your terrain", g: d.gain, color: NAVY, dash: "solid", width: 2.8 },
  ];
  const ref = Math.max(...d.gain, ...d.flat, ...pins.flatMap((p) => p.gain));
  const pk = A.indexOf(d.summary.peak[1]);
  // the vertical's pseudo-Brewster angles: over the soil, and over salt water where that's ahead
  const pba = d.vertical ? [d.vertical.pba_deg, ...(d.vertical.water_m.length && R.soil !== "salt-water" ? [d.vertical.pba_salt_deg] : [])] : [];
  $("pba-key").hidden = !pba.length;
  $("pba-text").textContent = `PBA ${pba[0]}°${pba.length > 1 ? `, ${pba[1]}° over salt water` : ""}`;
  const pbaTick = pba[0] >= 4 ? pba[0] : null;     // lower than that it would sit on the horizon's label
  let traces, layout;
  if (S.view === "polar") {
    const r = (g) => g.map((v) => logR(v - ref));
    traces = [
      { type: "barpolar", theta: [(R.low[0] + R.low[1]) / 2], width: [R.low[1] - R.low[0]], r: [1],
        marker: { color: "rgba(95,208,143,0.12)", line: { width: 0 } }, hoverinfo: "skip" },
      { type: "scatterpolar", mode: "lines", theta: [0, ...A, A.at(-1)], r: [0, ...r(d.gain), 0], fill: "toself",
        fillcolor: "rgba(94,200,216,0.16)", line: { width: 0 }, hoverinfo: "skip" },
      ...series.flatMap((s) => {
        const cut = d.kind === "horizontal" ? A.findIndex(a => a >= d.model_from) : 0;
        const part = (start, end, approx) => ({ type: "scatterpolar", mode: "lines", theta: A.slice(start, end), r: r(s.g.slice(start, end)), name: s.name,
          customdata: s.g.slice(start, end), line: { color: s.color, dash: approx ? "dot" : s.dash, width: s.width },
          hovertemplate: `%{theta}°: %{customdata:.1f} dBi${approx ? " · estimate" : ""}<extra>${escapeHtml(s.name)}</extra>` });
        return cut ? [part(0, cut, false), part(cut - 1, A.length, true)] : [part(0, A.length, true)];
      }),
      ...pba.map((a) => ({ type: "scatterpolar", mode: "lines", theta: [a, a], r: [0, 1], line: { color: PBA_COLOR, dash: "dash", width: 1.6 }, hoverinfo: "skip" })),
      { type: "scatterpolar", mode: "markers", theta: [A[pk]], r: [logR(d.gain[pk] - ref)], marker: { color: NAVY, size: 8 },
        customdata: [d.gain[pk]], hovertemplate: "Peak %{customdata:.1f} dBi at %{theta}°<extra></extra>" },
      { type: "scatterpolar", mode: "markers", theta: d.nulls.map((n) => n[1]), r: d.nulls.map((n) => logR(n[0] - ref)),
        customdata: d.nulls.map((n) => n[0]), marker: { symbol: "circle-x-open", size: 12, color: NAVY, line: { width: 1.5 } },
        hovertemplate: "Deep null at %{theta}°: %{customdata:.1f} dBi<extra></extra>" },
    ];
    layout = { ...baseLayout(), margin: { t: 30, r: 72, b: 34, l: 46 },
      polar: { sector: [0, 90], bgcolor: "rgba(0,0,0,0)", hole: 0, domain: { x: [0, 1], y: [0, 1] },
        radialaxis: { range: [0, 1], tickvals: RINGS.map(logR), ticktext: RINGS.map((db) => (db ? `${db}` : "0 dB")),
          angle: 0, tickangle: 0, gridcolor: "#24323f", linecolor: "#33475a", tickfont: { size: 11, color: "#9fb0bf" }, showline: true },
        angularaxis: { direction: "counterclockwise", rotation: 0, tickvals: [0, 10, 20, 30, 35, 40, 50, 60, 70, 80, 90],
          ticktext: ["0° horizon", "10°", "20°", "30°", "", "40°", "50°", "60°", "70°", "", "90° straight up"],
          gridcolor: "#24323f", linecolor: "#33475a", tickfont: { size: 11.5 } } },
 };
    if (pbaTick) {     // its label takes the place of the nearest one on the rim
      const rim = layout.polar.angularaxis, keep = rim.tickvals.map((v, i) => [v, rim.ticktext[i]]).filter(([v]) => v === 0 || Math.abs(v - pbaTick) >= 4.5);
      rim.tickvals = [...keep.map((t) => t[0]), pbaTick]; rim.ticktext = [...keep.map((t) => t[1]), `<b>PBA ${pbaTick}°</b>`];
    }
    $("ringnote").innerHTML = `Outer ring = <b>${ref.toFixed(1)} dBi</b> · dotted curves: experimental estimates`;
    $("pattern-cap").textContent = "Elevation angle runs counterclockwise from the horizon (0°) to straight up (90°). " +
      "Rings are dB below the strongest point. " +
      (d.kind === "vertical" ? "Experimental vertical: our own model at all angles, roughest above 60°." : "Solid curves: OpenHFTA through 34.5°. Dotted curves above that: experimental estimates.");
  } else {
    const clip = (g) => g.map((v) => Math.max(v, FLOOR_DB));
    traces = series.map((s) => ({ type: "scatter", mode: "lines", x: A, y: clip(s.g), customdata: s.g, name: s.name,
      line: { color: s.color, dash: s.dash, width: s.width },
      fill: s.name === "Your terrain" ? "tozeroy" : "none", fillcolor: "rgba(94,200,216,0.08)",
      hovertemplate: `%{x}°: %{customdata:.1f} dBi<extra>${escapeHtml(s.name)}</extra>` }));
    traces.push({ type: "scatter", mode: "markers", x: [A[pk]], y: [d.gain[pk]], marker: { color: NAVY, size: 9 }, hovertemplate: "Peak %{y:.1f} dBi at %{x}°<extra></extra>" });
    traces.push({ type: "scatter", mode: "markers", x: d.nulls.map((n) => n[1]), y: d.nulls.map((n) => Math.max(n[0], FLOOR_DB)),
      marker: { symbol: "circle-x-open", size: 13, color: NAVY, line: { width: 1.5 } }, hovertemplate: "Deep null at %{x}°<extra></extra>" });
    layout = { ...baseLayout(), margin: { t: 12, r: 20, b: 52, l: 60 },
      xaxis: axis("Angle above the horizon", { range: [0, 90.5], ticksuffix: "°", dtick: 10, zeroline: false }),
      yaxis: axis("Signal strength (dBi)", { range: [FLOOR_DB, ref + 2], zeroline: false }),
      shapes: [{ type: "rect", xref: "x", yref: "paper", x0: R.low[0], x1: R.low[1], y0: 0, y1: 1, fillcolor: "rgba(95,208,143,0.09)", line: { width: 0 }, layer: "below" }] };
    $("ringnote").textContent = "";
    for (const a of pba) layout.shapes.push({ type: "line", xref: "x", yref: "paper", x0: a, x1: a, y0: 0, y1: 1, line: { color: PBA_COLOR, dash: "dash", width: 1.6 } });
    if (pbaTick) layout.annotations = [{ x: pbaTick, y: 0, yref: "paper", xanchor: "left", yanchor: "bottom", xshift: 5, yshift: 4, showarrow: false, text: `<b>PBA ${pbaTick}°</b>`, font: { size: 12, color: PBA_COLOR } }];
    if (d.kind === "horizontal") {
      layout.shapes.push({ type: "rect", xref: "x", yref: "paper", x0: 34.5, x1: 90, y0: 0, y1: 1, fillcolor: "rgba(240,166,58,0.08)", line: { color: "#6f8294", dash: "dot", width: 1 } });
      layout.annotations = [{ x: 35, y: 1, yref: "paper", xanchor: "left", yanchor: "top", xshift: 6, showarrow: false,
        text: "experimental continuation", font: { size: 11.5, color: "#9fb0bf" } }];
    }
    $("pattern-cap").textContent = "Gain toward the beam heading at each elevation angle. Solid blue: your terrain. Dashed orange: the same antenna and height over flat ground. " +
      (d.kind === "vertical" ? "Experimental vertical: our own model, roughest above 60°." : "Shaded region above 34.5°: experimental continuation; a peak found there is marked ≈.");
  }
  $("pattern-plain").textContent = S.view === "polar"
    ? "You're at the bottom-left corner, looking at your signal from the side. The farther the blue shape reaches along an angle, the stronger your signal there. Where blue reaches past the dashed line, your land helps."
    : "Left is the horizon, right is straight up. Higher on the graph is stronger. Where the blue line is above the dashed one, your land helps.";
  patternCtx = { ref };
  $("angle-pick").value = pinnedAngle ?? hoverAngle ?? d.summary.peak[1];
  Plotly.react("pattern-chart", traces, layout, PLOT_CONFIG).then(drawCursor);
  $("pin-legend").innerHTML = pins.map((p, i) => `<span class="pin-sw" style="border-color:${pinColor(p, i)}"></span>${p.ab ? "Spot A" : escapeHtml(p.label)}`).join(" ");
}

// The current result against a saved one, in dB: over the angles signals use when both are on
// the same band and there's a site score, otherwise over the low angles.
const toneOf = (db) => (db >= 0.05 ? "pos" : db <= -0.05 ? "neg" : "");
function versusPin(p) {
  const R = last.req, f = pinFom(p);
  const low = last.angles.map((a, j) => (a >= R.low[0] && a <= R.low[1] ? j : -1)).filter((j) => j >= 0);
  const lowDb = low.reduce((s, j) => s + last.gain[j] - p.gain[j], 0) / Math.max(low.length, 1);
  const db = f === null ? lowDb : -f;
  return { db, lowDb, scored: f !== null, tone: toneOf(db),
    words: Math.abs(db) < 0.05 ? "Same strength as saved" : db > 0 ? "Stronger now than saved" : "Weaker now than saved",
    basis: f === null ? `at low angles (${R.low[0]}–${R.low[1]}°)` : `on average toward ${last.aoa.region_name}` };
}

/** Back to one spot. */
function stopAB() { S.a = null; pins = pins.filter((p) => !p.ab); writeHash(); if (last) drawPins(); }

function renderPins() {
  $("pins").innerHTML = "";
  $("pins-empty").hidden = pins.length > 0;
  const R = last.req;
  pins.forEach((p, i) => {
    const li = document.createElement("li"), v = versusPin(p);
    li.innerHTML = `<div class="pin-top"><span class="pin-sw" style="border-color:${pinColor(p, i)}"></span><span class="lbl">${p.ab ? "Spot A, " : ""}${escapeHtml(p.label)}</span>
      <button title="Remove" aria-label="Remove">✕</button></div>
      <div class="pin-diff"><b class="${v.tone}">${sign(v.db)} dB</b><span>${v.words}, ${escapeHtml(v.basis)}.${p.fomBand !== R.band ? ` The saved one is on ${p.fomBand.toUpperCase()}.` : ""}</span></div>
      <details class="tech"${document.body.classList.contains("advanced") ? " open" : ""}><summary>Technical details</summary><p class="caption">Saved: ` +
      (p.core ? `peak ${p.core.dbi.toFixed(1)} dBi at ${p.core.deg}° (OpenHFTA range)` : `≈${p.full.dbi.toFixed(1)} dBi at ${p.full.deg}° (experimental)`) +
      `${p.core && p.full && p.full.deg !== p.core.deg ? `, full range ≈${p.full.dbi.toFixed(1)} at ${p.full.deg}°` : ""}. ` +
      `Current minus saved at low angles (${R.low[0]}–${R.low[1]}°): ${sign(v.lowDb)} dB.</p></details>`;
    li.querySelector("button").onclick = () => { pins.splice(i, 1); if (p.ab) { stopAB(); return; } drawPins(); };
    $("pins").appendChild(li);
  });
}

const drawPins = () => { drawAB(); drawPattern(); drawTerrain(); drawScore(); drawAnswer(); renderPins(); };
/** A result as it is kept for comparing. at: say where it is, for telling spots apart. */
function pinOf(d, at = false) {
  const R = d.req, hs = d.heights_ft.slice().sort((a, b) => a - b).map(fmtLen).join(" & ");
  const where = R.src === "map" ? `${R.brg}° ${compassName(R.brg)}` : R.profile_name;
  return { label: `${at ? `${R.lat.toFixed(4)}, ${R.lon.toFixed(4)}: ` : ""}${d.label} ${hs} ${u()}, ${R.band.toUpperCase()}, ${where}`, gain: d.gain.slice(), req: structuredClone(R),
    land: { d_m: d.profile.d_m.slice(), h_m: d.profile.h_m.slice() }, horizon: d.summary.horizon_deg,
    core: d.summary.core_peak, full: d.summary.full_peak, fom: d.aoa && d.aoa.fom_terrain_dbi, fomRegion: d.aoa && d.aoa.region, fomBand: R.band };
}
// "Compare" on the 3D maps opens a spot here with the earlier ones as vs=lat,lon;lat,lon. Those are saved for comparing, with the same setup.
const earlier = () => (new URLSearchParams(location.hash.slice(1)).get("vs") || "").split(";").map((t) => t.split(",").map(Number))
  .filter((p) => p.length === 2 && p.every(Number.isFinite) && Math.abs(p[0]) <= 85 && Math.abs(p[1]) <= 180).slice(-3);
const samePlace = (R, [lat, lon]) => R.src === "map" && Math.abs(R.lat - lat) < 2e-5 && Math.abs(R.lon - lon) < 2e-5;
async function saveEarlier(spots) {
  const R = snapshot(), missing = spots.filter((p) => !pins.some((q) => samePlace(q.req, p)));
  const got = await Promise.all(missing.map(async ([lat, lon]) => {
    const req = { ...R, lat, lon }, r = await fetch("/api/analyze", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload(req)) });
    const d = await r.json();
    if (!r.ok) throw new Error(apiError(d.detail));
    return pinOf({ ...d, req }, true);
  })).catch((e) => { showError(`The earlier spot couldn't be compared. ${e.message}`); return []; });
  pins.push(...got);
  if (got.length && last) drawPins();
}
/** Two spots picked on a 3D map (a=lat,lon in the link): A is kept beside B, the spot of this page, always with B's settings. */
const setupA = () => ({ ...last.req, lat: S.a[0], lon: S.a[1] }), keyA = () => (S.a && last.req.src === "map" ? JSON.stringify(payload(setupA())) : null);
async function spotA() {
  drawAB();
  const key = keyA();
  if (!key || pins.some((p) => p.ab === key)) return;
  const req = setupA();
  try {
    const r = await fetch("/api/analyze", { method: "POST", headers: { "Content-Type": "application/json" }, body: key }), d = await r.json();
    if (!r.ok) throw new Error(apiError(d.detail));
    if (key !== keyA() || pins.some((p) => p.ab === key)) return;     // the settings changed meanwhile
    pins.push({ ...pinOf({ ...d, req }, true), ab: key });
    drawPins();
  } catch (e) { if (key === keyA()) $("ab-say").textContent = `Spot A couldn't be worked out. ${e.message}`; }
}
/** The answer to "A or B?", over everything else. */
function drawAB() {
  const on = !!S.a && last.req.src === "map", p = pins.find((q) => q.ab);
  $("ab").hidden = !on; document.body.classList.toggle("comparing-ab", on);
  document.querySelectorAll("[data-mine]").forEach((e) => { e.textContent = on ? "Spot B" : "Your terrain"; });
  markAB(on);
  if (!on) return;
  const at = (lat, lon) => `${(+lat).toFixed(5)}, ${(+lon).toFixed(5)}`;
  $("ab-a").textContent = at(...S.a); $("ab-b").textContent = at(last.req.lat, last.req.lon);
  if (!p) { $("ab-say").textContent = "Comparing the two spots…"; $("ab-sub").textContent = ""; return; }
  const v = versusPin(p), n = Math.abs(v.db), even = n < LITTLE_DB, win = v.db > 0 ? "B" : "A";
  $("ab-say").innerHTML = even ? "A and B are about the same." : `<b class="ab-${win.toLowerCase()}">${win}</b> is stronger by <b>${n.toFixed(1)} dB</b>.`;
  $("ab-sub").textContent = `${v.basis[0].toUpperCase()}${v.basis.slice(1)}.${even ? ` The difference is ${n.toFixed(1)} dB, too small to notice.` : ` Picking ${win} over ${win === "A" ? "B" : "A"} is like running ${Math.round(100 * 10 ** (n / 10)).toLocaleString()} watts instead of 100.`} Both use the same antenna and settings, so change anything and both update.`;
}
let abMarks = null;
/** A and B on the small map. */
function markAB(on) {
  abMarks?.remove(); abMarks = null;
  if (!on || !map) return;
  const pin = (n, at) => L.marker(at, { interactive: false, zIndexOffset: 900, icon: L.divIcon({ className: "", html: `<span class="ab-pin ab-${n.toLowerCase()}">${n}</span>`, iconSize: [22, 22], iconAnchor: [11, -4] }) });
  abMarks = L.layerGroup([pin("A", S.a), pin("B", [last.req.lat, last.req.lon])]).addTo(map);
}
/** A compare link in a tab that's already open: keep the setup and what's saved, save the spot shown now, and go to the new one. */
function compareHere(spots) {
  const p = new URLSearchParams(location.hash.slice(1)), lat = +p.get("lat"), lon = +p.get("lon");
  if (last && spots.some((q) => samePlace(last.req, q)) && !pins.some((q) => samePlace(q.req, [last.req.lat, last.req.lon]))) pins.push(pinOf(last, true));
  pins = pins.filter((q) => !samePlace(q.req, [lat, lon]));
  setLocation(lat, lon, true, true);
  saveEarlier(spots);
}

// ------------------------------------------------------------------ .PRO upload
function srcBox() {
  $("src-map").hidden = S.src !== "map";
  $("src-file").hidden = S.src !== "file";
  $("heading-grp").hidden = S.src !== "map";
  $("dx-grp").hidden = S.src !== "map";
  locText();
  if (S.src === "file" && !S.profile_text) showError("Choose a .PRO profile file to begin.");
  else if (S.src === "map") showError(null);
}

async function loadPro(file) {
  const box = $("pro-check");
  if (!file) return;
  box.hidden = false; box.className = "pro-check"; box.textContent = "Reading the file…";
  try {
    if (file.size > 1_000_000) throw new Error("That file is over 1 MB, too big for a terrain profile.");
    const text = await file.text();
    const r = await fetch("/api/profile/check", {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ text }) });
    const c = await r.json();
    if (!r.ok) throw new Error(apiError(c.detail));
    S.profile_text = text; S.profile_name = file.name; locText();
    const m = (x) => (S.units === "m" ? `${Math.round(x)} m` : `${Math.round(x * FT_PER_M)} ft`);
    box.innerHTML = `<b>${escapeHtml(file.name)}</b><br>` +
      `Units: ${escapeHtml(c.units)} · ${c.points} points · ${fmtKm(Math.round(c.length_m / 100) / 10)} long · ` +
      `spacing ${m(c.spacing_m.median)}${c.spacing_m.min !== c.spacing_m.max ? ` (${m(c.spacing_m.min)}–${m(c.spacing_m.max)})` : ""} · ` +
      `ground ${m(c.height_m.min)}–${m(c.height_m.max)}, ${m(c.height_m.start)} at the tower` +
      (c.notes.length ? `<ul>${c.notes.map((n) => `<li>${escapeHtml(n)}</li>`).join("")}</ul>` : "<br>") +
      `<button class="linkbtn" id="pro-clean">Download the cleaned profile (.PRO, meters)</button>` +
      `<br><span class="muted">The site score, height scan and 360° sweep need a map location.</span>`;
    $("pro-clean").onclick = () => download(file.name.replace(/\.[^.]*$/, "") + "_clean.PRO", c.pro_meters);
    showError(null);
    schedule(0);
  } catch (e) {
    S.profile_text = null; S.profile_name = null;
    box.className = "pro-check bad"; box.textContent = e.message;
  }
}

async function loadPattern(file) {
  const box = $("pat-check");
  if (!file) return;
  box.hidden = false; box.className = "pro-check"; box.textContent = "Reading the pattern…";
  try {
    if (file.size > 2_000_000) throw new Error("That file is over 2 MB, too big for a pattern.");
    const text = await file.text();
    const r = await fetch("/api/pattern/check", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text, band: S.band, mhz: S.mhz ?? null }) });
    const c = await r.json();
    if (!r.ok) throw new Error(apiError(c.detail));
    S.pattern_text = text; S.pattern_name = file.name;
    box.innerHTML = `<b>${escapeHtml(file.name)}</b> · ${escapeHtml(c.format)}${c.freq_mhz ? ` at ${c.freq_mhz} MHz` : ""}<br>` +
      `Free-space gain ${c.gain_0_dbi.toFixed(2)} dBi at the horizon` +
      (c.peak_deg > 0 ? `, peak ${c.peak_dbi.toFixed(2)} dBi at ${c.peak_deg}°` : "") +
      (c.half_power_deg !== null ? `; 3 dB down at ${c.half_power_deg}°` : "") +
      c.warnings.map((w) => `<p class="warn">${escapeHtml(w)}</p>`).join("") +
      `<ul>${c.notes.map((n) => `<li>${escapeHtml(n)}</li>`).join("")}</ul>`;
    showError(null);
    schedule(0);
  } catch (e) {
    S.pattern_text = null; S.pattern_name = null;
    box.className = "pro-check bad"; box.textContent = e.message;
  }
}

// ------------------------------------------------------------------ data quality and sensitivity
let sensFor = null, sensAbort = null;
function drawQuality() {
  const d = last, R = d.req, t = (d.provenance || {}).terrain || {}, red = d.reduction || {};
  const m = (x) => (S.units === "m" ? `${x.toFixed(1)} m` : `${(x * FT_PER_M).toFixed(1)} ft`);
  const rows = [
    ["Where the land data came from", (t.product || d.source) + (t.output_resolution ? ` (${t.output_resolution})` : "")],
    ["Backup data used", t.fallback_reason ? `Yes: ${t.fallback_reason.split(" (")[0]}` : "No"],
    ["Land checked", `${fmtKm(Math.round((t.length_m || d.profile_source?.d_m?.at(-1) || d.profile.d_m.at(-1)) / 100) / 10)} long, ${red.points_in || t.points} points, spacing ${m(t.sampling_step_m || d.spacing_m || 0)}`],
    ["Land points used", `${red.points_out} of ${red.max_points} allowed`],
    ["Detail lost by using fewer points", red.reduced ? `${m(red.max_error_m)} (rms ${m(red.rms_error_m)})` : "None, every point used"],
  ];
  if (red.horizon_source_deg !== undefined)
    rows.push(["Horizon angle, full vs. used", `${red.horizon_source_deg}° vs. ${red.horizon_engine_deg}°`]);
  $("quality").innerHTML = rows.map(([k, v]) => `<dt>${k}</dt><dd>${escapeHtml(String(v))}</dd>`).join("");
  runSensitivity();
}

async function runSensitivity() {
  const R = last.req, key = JSON.stringify(payload(R));
  const badge = $("sens-badge"), msg = $("sens-msg"), tbl = $("sens-table");
  if (last.kind !== "horizontal") {
    badge.hidden = true; tbl.hidden = true; msg.textContent = "This check is for horizontal antennas. For the vertical, try another soil or ground condition to see how much that matters."; return;
  }
  if (sensFor === key) return;
  sensFor = key;
  if (sensAbort) sensAbort.abort();
  sensAbort = new AbortController();
  badge.hidden = true; tbl.hidden = true;
  msg.textContent = "Checking how much the result depends on small changes in the terrain…";
  try {
    const r = await fetch("/api/sensitivity", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload(R)), signal: sensAbort.signal });
    const s = await r.json();
    if (!r.ok) throw new Error(apiError(s.detail));
    if (sensFor !== key) return;
    const hasSite = s.rows.some((x) => x.site_db !== null);
    $("sens-site-h").hidden = !hasSite;
    const b = s.rows[0];
    const cell = (v, ref, unit = " dB") => (v === null ? "–" : `${sign(v)}${unit}` + (ref !== undefined && v !== ref ? ` <span class="muted">(${sign(v - ref)})</span>` : ""));
    tbl.querySelector("tbody").innerHTML = s.rows.map((x, i) => `<tr><td>${escapeHtml(x.label)}</td>` +
      `<td class="${i ? "" : "big"}">${cell(x.mean_db, i ? b.mean_db : undefined)}</td>` +
      `<td>${cell(x.power_db, i ? b.power_db : undefined)}</td>` +
      `<td>${x.peak_dbi.toFixed(1)} dBi at ${x.peak_deg}°</td>` +
      (hasSite ? `<td>${cell(x.site_db, i ? b.site_db : undefined)}</td>` : "") + "</tr>").join("");
    tbl.hidden = false;
    const words = { robust: "Holds up", moderate: "Somewhat sensitive", sensitive: "Sensitive" };
    badge.textContent = words[s.level]; badge.className = `badge ${s.level}`; badge.hidden = false;
    const mv = s.moves, worst = Math.max(...["mean_db", "power_db", "peak_dbi", "site_db"].map((k) => mv[k] ?? 0));
    msg.textContent = (s.level === "robust"
      ? `Small changes in how the terrain is read move the results by at most ${worst.toFixed(1)} dB, so the data supports this result.`
      : s.level === "moderate"
      ? `Small changes in how the terrain is read move the results by up to ${worst.toFixed(1)} dB. Treat the numbers as a range.`
      : `Small changes in how the terrain is read move the results by up to ${worst.toFixed(1)} dB. The terrain near the tower matters a lot here: check the pin position and heading, and treat the numbers as a range rather than exact values.`) +
      (s.odd_height_db !== null ? ` This exact height reads ${Math.abs(s.odd_height_db).toFixed(1)} dB ${s.odd_height_db > 0 ? "better" : "worse"} than 1 ft either side, which is a quirk of the ray steps, not a real effect. Trust the neighboring heights.` : "") +
      (mv.peak_deg > 3 ? ` The peak jumps between lobes of similar size (up to ${mv.peak_deg}° apart).` : "");
  } catch (e) {
    if (e.name !== "AbortError" && sensFor === key) { msg.textContent = `Sensitivity check failed: ${e.message}`; sensFor = null; }
  }
}

function escapeHtml(s) { return String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c])); }

async function runSweep() {
  if (S.src !== "map") return;
  const btn = $("sweep-go");
  btn.disabled = true; btn.textContent = "Checking…";
  try {
    const req = snapshot(), generation = seq;
    const step = $("sweep-step").value;
    if (isVert(req.ant) && req.soil === USDA) {     // already looked up for the result on screen, so this is instant
      req.ground = await usdaGround(req);
      if (!req.ground) throw new Error(soilNote);
      if (generation !== seq) return;
    }
    if (sweepAbort) sweepAbort.abort();
    sweepAbort = new AbortController();
    const r = await fetch(`/api/sweep?step=${step}`, { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload(req)), signal: sweepAbort.signal });
    const d = await r.json();
    if (!r.ok) throw new Error(d.detail || "Sweep failed");
    if (generation !== seq) return;
    sweepCtx = d;
    $("sweep-out").hidden = false; $("sweep-more").hidden = false;
    drawSweepDisc();
    if ($("sweep-more").open) await drawSweepHeat();
    $("sweep-readout").innerHTML = '<span class="muted">Point at a column to read it; click to use that heading.</span>';
  } catch (e) { if (e.name !== "AbortError") showError(e.message); }
  finally { btn.disabled = false; btn.textContent = "Check every direction"; }
}

function download(name, text, type = "text/plain") {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([text], { type }));
  a.download = name; a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
}

// ------------------------------------------------------------------ wiring
async function init() {
  document.querySelectorAll('a[href^="#"]').forEach(a => a.addEventListener("click", e => {
    const target = document.querySelector(a.getAttribute("href"));
    if (target) {
      e.preventDefault();
      const tab = target.closest(".tabpanel");
      if (tab) showTab(tab.dataset.panel);
      if (target.tagName === "DETAILS") target.open = true;
      target.scrollIntoView({ behavior: "smooth", block: "start" });
    }
  }));
  const fromLink = /(^#|&)lat=/.test(location.hash), vs = earlier();
  readHash();
  setupWorkbench(fromLink);
  // a pasted result link (new #lat=…&ant=…) in an open tab: start again from it
  window.addEventListener("hashchange", () => {
    const spots = earlier();
    if (spots.length && last && S.src === "map" && /(^#|&)lat=.*&lon=/.test(location.hash)) compareHere(spots);
    else if (/(^#|&)(lat|ant|band)=/.test(location.hash)) location.reload();
  });
  options = await (await fetch("/api/options")).json();
  $("pages").hidden = !options.area;                 // only the copy on your own computer can do whole areas
  $("home-open").hidden = $("intro-home").hidden = !!options.area;   // so the website says where to get that copy
  $("home-open").onclick = () => $("run-home").showModal();
  $("home-open2").onclick = () => { $("intro").close(); $("run-home").showModal(); };
  ["run-home-x", "run-home-close"].forEach((id) => { $(id).onclick = () => $("run-home").close(); });
  $("soil").innerHTML = options.soils.map((s) => `<option value="${s.id}">${s.label}</option>`).join("") + `<option value="${USDA}">USDA estimate (vertical only)</option>`;
  if (!options.antennas.some((a) => a.id === S.ant)) S.ant = "dipole";
  // a link to a vertical shows the warning first, with a dipole behind it
  const linkedVert = isVert(S.ant) && !vertOpen() ? { hs: S.hs, nr: S.nr } : null;
  if (linkedVert) { S.ant = "dipole"; S.n = 1; S.hs = [40]; }
  if (!options.bands.includes(S.band)) S.band = "20m";
  fillAntennas(); $("soil").value = S.soil;
  $("band").innerHTML = options.bands.map((b) => `<button data-v="${b}">${b.toUpperCase()}</button>`).join("");

  $("custom").value = S.custom;
  for (const [k, w] of [["low", S.low], ["high", S.high]]) { $(k + "0").value = w[0]; $(k + "1").value = w[1]; }
  $("diff").checked = S.diff;
  $("angle-pick").addEventListener("input", (e) => pinAngle(+e.target.value));
  bindAngle("pattern-layer", patternAngleAt);
  bindAngle("aoa-layer", scoreAngleAt);
  for (const id of ["angle-readout", "aoa-readout"]) $(id).addEventListener("click", (e) => { if (e.target.closest(".release")) pinAngle(null); });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape" && pinnedAngle !== null) pinAngle(null); });
  bindLayer("terrain-layer", (x) => terrainCursor(x), null, () => terrainCursor(null));
  bindLayer("sweep-layer", (x, y) => sweepRead(x, y), (x, y) => { const p = sweepRead(x, y); if (p) useSweepHeading(p.b); });
  $("pattern-chart").on?.("plotly_afterplot", drawCursor);
  segment("band", S.band, (v) => { S.band = v; S.mhz = null; mhzBox(); stackNote(); schedule(); });
  mhzBox();
  $("mhz").addEventListener("change", (e) => {
    const raw = e.target.value.trim(), bi = options.band_info[S.band];
    if (!raw) { S.mhz = null; mhzBox(); schedule(); return; }
    const v = Number(raw);
    if (!Number.isFinite(v) || v < bi.min_mhz || v > bi.max_mhz) {
      $("mhz-hint").textContent = `${S.band.toUpperCase()} runs ${bi.min_mhz}–${bi.max_mhz} MHz. Pick another band for ${raw} MHz.`;
      $("mhz-hint").classList.add("bad");
      return;
    }
    S.mhz = v === bi.preset_mhz ? null : v;
    mhzBox(); stackNote(); schedule();
  });
  segment("stack", S.n, (v) => setStack(+v));
  segment("units", S.units, setUnits);
  segment("src", S.src, (v) => { S.src = v; srcBox(); if (v === "map" || S.profile_text) schedule(0); });
  srcBox();
  $("pro-file").addEventListener("change", (e) => loadPro(e.target.files[0]));
  $("pat-file").addEventListener("change", (e) => loadPattern(e.target.files[0]));
  segment("view", S.view, (v) => { S.view = v; writeHash(); if (last) drawPattern(); });

  buildCompass();
  bindGlobe();
  initMap();
  setHeading(S.brg, false);
  setLocation(S.lat, S.lon, false);
  setUnits(S.units);

  $("brg").addEventListener("input", (e) => setHeading(+e.target.value));
  $("lat").addEventListener("change", () => setLocation($("lat").value, S.lon, true, true));
  $("lon").addEventListener("change", () => setLocation(S.lat, $("lon").value, true, true));
  $("ant").addEventListener("change", (e) => {
    if (isVert(e.target.value) && !vertOpen() && !vertAgreed) { e.target.value = S.ant; askVertical(); return; }
    setAntenna(e.target.value);
  });
  bindVertical();
  $("soil").addEventListener("change", (e) => { S.soil = e.target.value; if (isVert(S.ant)) buildHeights(); schedule(); });
  $("dist").addEventListener("change", (e) => { S.dist = +e.target.value; updateMapLine(); schedule(); });
  // keep each window inside 0.25-90° and at least 0.25° wide, so the server never rejects it
  const windowFrom = (a, b, fallback) => {
    let w = [+$(a).value, +$(b).value].map((v) => (Number.isFinite(v) ? Math.min(90, Math.max(0.25, v)) : NaN));
    if (w.some(Number.isNaN)) w = fallback.slice();
    w.sort((x, y) => x - y);
    if (w[1] - w[0] < 0.25) { if (w[1] <= 89.75) w[1] = w[0] + 0.25; else w[0] = w[1] - 0.25; }
    $(a).value = w[0]; $(b).value = w[1];
    return w;
  };
  ["low0", "low1", "high0", "high1"].forEach((id) => $(id).addEventListener("change", () => {
    S.low = windowFrom("low0", "low1", S.low);
    S.high = windowFrom("high0", "high1", S.high);
    schedule();
  }));
  $("custom").addEventListener("input", (e) => { S.custom = e.target.value; stackNote(); schedule(500); });
  $("move").addEventListener("change", (e) => { S.move = fromDisp(Math.max(0, +e.target.value || 0)); schedule(); });
  $("diff").addEventListener("change", (e) => { S.diff = e.target.checked; schedule(); });

  const find = async () => {
    const q = $("find-q").value.trim();
    if (!q) return;
    $("park-spots").hidden = true;
    const park = q.match(/^([a-z]{1,2})(?:-(\d{1,6})|(\d{4,6}))$/i);
    if (park) { findPark(`${park[1].toUpperCase() === "K" ? "US" : park[1].toUpperCase()}-${(park[2] || park[3]).padStart(4, "0")}`); return; }
    $("find-msg").textContent = "Looking up…";
    try {
      const r = await fetch(`/api/find?q=${encodeURIComponent(q)}`);
      const d = await r.json();
      if (!r.ok) throw new Error(d.detail);
      setLocation(d.lat, d.lon, true, true);
      $("find-msg").textContent = `Found ${d.label}. Now tap the tower base on the map.`;
    } catch (e) { $("find-msg").textContent = e.message; }
  };
  $("find-go").onclick = find;
  $("find-q").addEventListener("keydown", (e) => e.key === "Enter" && find());
  $("locate").onclick = () => {
    if (!navigator.geolocation) { $("find-msg").textContent = "This browser can't share its location."; return; }
    $("find-msg").textContent = "Asking your browser for this device's position…";
    navigator.geolocation.getCurrentPosition(
      (p) => { setLocation(p.coords.latitude, p.coords.longitude, true, true); $("find-msg").textContent = "Using this device's position. Tap the tower base on the map to fine-tune."; },
      (e) => { $("find-msg").textContent = `Couldn't get your location (${e.message}).`; },
      { enableHighAccuracy: true, timeout: 15000 });
  };


  $("ab-stop").onclick = stopAB;
  $("pin").onclick = () => { if (last) { pins.push(pinOf(last)); drawPins(); } };
  $("sweep-go").onclick = runSweep;
  bindSweepDisc();
  $("long-path").onclick = toggleLongPath;
  $("region").onchange = (e) => { S.region = e.target.value || null; S.to = null; markAim(); schedule(0); };
  $("hscan-go").onclick = runHeightScan;
  $("plan-go").onclick = runPlan;
  const wide = (on) => {
    $("score-card").classList.toggle("wide", on);
    $("score-wide").textContent = on ? "Shrink" : "Enlarge";
    $("score-wide").setAttribute("aria-pressed", String(on));
    store.set("scorewide", on ? "1" : "0");
  };
  wide(store.get("scorewide") === "1");
  $("score-wide").onclick = () => wide(!$("score-card").classList.contains("wide"));
  const csvHead = () => {
    const s = last.summary, pk = (p) => (p ? `${p.dbi} dBi at ${p.deg} deg (${p.method})` : "n/a");
    const w = (m) => `${m.range_deg[0]}-${m.range_deg[1]} deg: mean dB difference ${m.mean_db_diff} dB, average-power ratio ${m.power_ratio_db} dB (${m.method})`;
    return [`# HF Terrain Lab ${last.model_version || ""}`, `# core peak (${last.kind === "vertical" ? "experimental vertical," : "OpenHFTA"} 0.25-34.5 deg): ${pk(s.core_peak)}`,
      `# full-range peak (0.25-90 deg): ${pk(s.full_peak)}`, `# flat-ground core peak: ${pk(s.core_flat_peak)}`,
      `# flat-ground full-range peak: ${pk(s.full_flat_peak)}`, `# low window ${w(s.metrics.low)}`, `# high window ${w(s.metrics.high)}`,
      "# no arrival-angle weighting is applied", ""].join("\n");
  };
  $("dl-csv").onclick = () => last && download("pattern.csv", csvHead() +
    "elevation_deg,terrain_dbi,flat_dbi,method\n" + last.angles.map((a, i) => `${a},${last.gain[i]},${last.flat[i]},${last.kind === "vertical" || a >= last.model_from ? "experimental" : "OpenHFTA"}`).join("\n") + "\n", "text/csv");
  $("dl-pro").onclick = () => last && download(`profile_${last.req.src === "map" ? last.req.brg : "file"}.PRO`,
    "meters\n" + last.profile.d_m.map((d, i) => `${d.toFixed(1).padStart(12)} ${last.profile.h_m[i].toFixed(1).padStart(8)}`).join("\n") + "\n");
  $("copy-link").onclick = async () => {
    if (S.src === "file") { showError("Uploaded profile contents stay on this computer and cannot be included in a link. Download the .PRO file to share it."); return; }
    if (S.ant === "custom") { showError("An imported antenna pattern can't be included in a link. Share the pattern file with the link."); return; }
    if (last) writeHash({ ...last.req, view: S.view });
    try { await navigator.clipboard.writeText(location.href); $("copy-link").textContent = "Link copied"; }
    catch { $("copy-link").textContent = "Copy the address bar"; }
    setTimeout(() => ($("copy-link").textContent = "Copy link"), 2000);
  };

  if (isVert(S.ant)) { fitVertical(); vertAgreed = true; }
  kindUI();
  buildHeights();
  schedule(0);
  if (vs.length && S.src === "map") saveEarlier(vs);
  if (linkedVert) {
    askVertical();
    $("vert-go").addEventListener("click", () => { S.hs = linkedVert.hs; S.nr = linkedVert.nr; fitVertical(); buildHeights(); schedule(0); }, { once: true });
  }
}

function inspectAngle() { drawCursor(); }

// exact frequency: empty box = the band's preset; anything else must sit inside the band
function effMhz() {
  return S.mhz || (options && options.band_info ? options.band_info[S.band].preset_mhz : BAND_MHZ[S.band]);
}
function mhzBox() {
  if (!options || !options.band_info) return;
  const bi = options.band_info[S.band];
  $("mhz").min = bi.min_mhz; $("mhz").max = bi.max_mhz;
  $("mhz").placeholder = String(bi.preset_mhz);
  $("mhz").value = S.mhz ? S.mhz : "";
  $("mhz-hint").classList.remove("bad");
  $("mhz-hint").textContent = S.mhz ? `Calculating at ${S.mhz} MHz.` :
    `Using ${bi.preset_mhz} MHz for ${S.band.toUpperCase()}; type an exact frequency (${bi.min_mhz}–${bi.max_mhz}) to change it.`;
}

// ------------------------------------------------------------------ chart cursors
// A transparent layer sits over each chart and takes the mouse/touch, so Plotly
// never zooms or pans. Mouse: hover moves the cursor. Touch: tap or drag sideways
// (vertical swipes scroll the page).
let patternCtx = null, terrCtx = null, sweepCtx = null;
const SVGNS = "http://www.w3.org/2000/svg";

function bindLayer(id, onMove, onTap, onLeave) {
  const layer = $(id);
  let down = false;
  const pos = (e) => { const r = layer.getBoundingClientRect(); return [e.clientX - r.left, e.clientY - r.top]; };
  layer.addEventListener("pointermove", (e) => { if (e.pointerType === "mouse" || down) onMove(...pos(e)); });
  layer.addEventListener("pointerdown", (e) => { down = true; onMove(...pos(e)); });
  layer.addEventListener("pointerup", (e) => { if (down && onTap) onTap(...pos(e)); down = false; });
  layer.addEventListener("pointercancel", () => { down = false; });
  if (onLeave) layer.addEventListener("pointerleave", (e) => { if (e.pointerType === "mouse") onLeave(); });
}

function svgOf(id) { const s = $(id).querySelector("svg"); s.replaceChildren(); return s; }
function svgEl(svg, tag, attrs) {
  const el = document.createElementNS(SVGNS, tag);
  for (const [k, v] of Object.entries(attrs)) el.setAttribute(k, v);
  svg.appendChild(el);
  return el;
}

function patternAngleAt(x, y) {
  const fl = $("pattern-chart")._fullLayout;
  if (!fl) return null;
  let a;
  if (S.view === "polar") {
    const p = fl.polar && fl.polar._subplot;
    if (!p) return null;
    a = (Math.atan2(Math.max(p.cy - y, 0), Math.max(x - p.cx, 0)) * 180) / Math.PI;
  } else {
    const xa = fl.xaxis;
    if (!xa) return null;
    a = xa.p2l(x - xa._offset);
  }
  return Math.min(90, Math.max(0.25, Math.round(a * 4) / 4));
}

function scoreAngleAt(x) {
  const xa = $("aoa-chart")._fullLayout?.xaxis;
  return xa ? Math.min(SCORE_TOP_DEG, Math.max(0.25, Math.round(xa.p2l(x - xa._offset) * 4) / 4)) : null;
}

// One reading angle for both charts. It follows the mouse and goes when the mouse leaves. A click
// keeps it, another lets go. Touch has no hover: a tap or sideways drag keeps an angle, and
// tapping that angle again lets go.
const SCORE_TOP_DEG = 34;
let pinnedAngle = null, hoverAngle = null;
function pinAngle(a) { pinnedAngle = a; drawCursor(); }
function bindAngle(id, angleAt) {
  const layer = $(id);
  let start = null, moved = false;
  const read = (e) => { const r = layer.getBoundingClientRect(); return angleAt(e.clientX - r.left, e.clientY - r.top); };
  layer.addEventListener("pointermove", (e) => {
    const a = read(e);
    if (a === null) return;
    if (e.pointerType === "mouse") { hoverAngle = a; if (pinnedAngle === null) drawCursor(); }
    else if (start) { if (Math.hypot(e.clientX - start[0], e.clientY - start[1]) > 8) moved = true; if (moved) pinAngle(a); }
  });
  layer.addEventListener("pointerleave", (e) => { if (e.pointerType === "mouse") { hoverAngle = null; drawCursor(); } });
  layer.addEventListener("pointerdown", (e) => { start = e.button ? null : [e.clientX, e.clientY]; moved = false; });
  layer.addEventListener("pointercancel", () => { start = null; });
  layer.addEventListener("pointerup", (e) => {
    const a = read(e), tap = start && !moved;
    start = null;
    if (!tap || a === null) return;
    const mouse = e.pointerType === "mouse";
    if (mouse) hoverAngle = a;
    pinAngle(pinnedAngle !== null && (mouse || Math.abs(pinnedAngle - a) <= 3) ? null : a);
  });
}

// Inside a weak spot of a curve: over 10 dB below a stronger angle on both sides (the same depth
// as the marked weak spots). Next to one, a big difference says little about the other curve.
// Low angles, where flat ground only fades toward the horizon, don't count.
function inWeakSpot(curve, i, depth = 10) {
  return Math.min(Math.max(...curve.slice(0, i + 1)), Math.max(...curve.slice(i))) - curve[i] > depth;
}

// Every reading at one angle, for the line above each chart. Nothing sits on the chart, so
// nothing gets hidden. Differences are always the current setup minus the other.
function readingHtml(i, used) {
  const a = last.angles[i], g = last.gain[i], f = last.flat[i], diff = g - f, n1 = (v) => v.toFixed(1).replace("-", "−");
  const at = `<span class="muted">at ${a}°${last.kind === "vertical" || a >= last.model_from ? " (estimate)" : ""}</span>`;
  const keep = pinnedAngle === null ? "" : '<button type="button" class="release" title="Stop keeping this angle">Kept ✕</button>';
  const share = used === undefined ? "" : `<span class="muted">used ${used.toFixed(1)}% of the time</span>`;
  if (Math.max(g, f) <= -29.5) return `<b>Almost no signal</b> ${at}${share}${keep}`;
  const flatWeak = diff >= LITTLE_DB && inWeakSpot(last.flat, i), ownWeak = diff <= -LITTLE_DB && inWeakSpot(last.gain, i);
  const tone = flatWeak || Math.abs(diff) < LITTLE_DB ? "" : diff > 0 ? "pos" : "neg";
  const p = pins[pins.length - 1], sd = p && g - p.gain[i];
  return `<span><b class="big ${tone}">${sign(diff)} dB</b> vs flat${flatWeak ? " (flat has a weak spot)" : ownWeak ? " (your weak spot)" : ""}</span>` +
    (p ? `<span><b class="big ${toneOf(sd)}">${sign(sd)} dB</b> vs ${p.ab ? "spot A" : pins.length > 1 ? "last saved" : "saved"}</span>` : "") +
    `${at}${share || `<span class="muted">yours ${n1(g)}, flat ${n1(f)} dBi</span>`}${keep}`;
}

function drawReading(svg, [x1, y1, x2, y2], dots) {
  svgEl(svg, "line", { x1, y1, x2, y2, stroke: "#e6edf2", "stroke-width": pinnedAngle === null ? 1.2 : 1.8, "stroke-dasharray": pinnedAngle === null ? "2 4" : "none", opacity: 0.75 });
  dots.forEach(([cx, cy, r, fill]) => svgEl(svg, "circle", { cx, cy, r, fill, stroke: "#0e151c", "stroke-width": 2 }));
}

// The same angle on the pattern and the site score charts.
function drawCursor() {
  document.body.classList.toggle("has-saved", pins.length > 0);
  const svg = svgOf("pattern-layer"), svg2 = svgOf("aoa-layer"), out = $("angle-readout"), out2 = $("aoa-readout");
  const angle = pinnedAngle ?? hoverAngle;
  const hint = `<span class="muted">${matchMedia("(hover: none)").matches ? "Tap the chart to read an angle." : "Point at the chart to read an angle. Click to keep it."}</span>`;
  out.innerHTML = out2.innerHTML = hint;
  if (!last || angle === null || !patternCtx) return;
  const i = Math.max(0, Math.min(last.angles.length - 1, Math.round(angle * 4) - 1));
  const a = last.angles[i], saved = pins[pins.length - 1];
  const curves = [[last.flat[i], 4.5, AMBER], ...(saved ? [[saved.gain[i], 4.5, pinColor(saved, pins.length - 1)]] : []), [last.gain[i], 5.5, NAVY]];
  $("angle-pick").value = a;
  out.innerHTML = readingHtml(i);
  const fl = $("pattern-chart")._fullLayout;
  const upright = (l) => {
    const xa = l.xaxis, ya = l.yaxis, X = xa._offset + xa.l2p(a), lo = Math.min(...ya.range);
    return [[X, ya._offset, X, ya._offset + ya._length], curves.map(([v, r, c]) => [X, ya._offset + ya.l2p(Math.max(v, lo)), r, c])];
  };
  if (S.view === "polar" && fl && fl.polar && fl.polar._subplot) {
    const p = fl.polar._subplot, t = (a * Math.PI) / 180, at = (r) => [p.cx + r * Math.cos(t), p.cy - r * Math.sin(t)];
    drawReading(svg, [p.cx, p.cy, ...at(p.radius)], curves.map(([v, r, c]) => [...at(logR(v - patternCtx.ref) * p.radius), r, c]));
  } else if (fl && fl.xaxis && fl.yaxis) drawReading(svg, ...upright(fl));
  const q = last.aoa, fl2 = $("aoa-chart")._fullLayout;
  if (!q || !q.pct || !fl2 || !fl2.xaxis) return;
  if (a > SCORE_TOP_DEG) { out2.innerHTML = `<span class="muted">${a}° is above the angles this score uses (1–${SCORE_TOP_DEG}°).</span>`; return; }
  out2.innerHTML = readingHtml(i, q.pct[Math.max(1, Math.round(a)) - 1] ?? 0);
  drawReading(svg2, ...upright(fl2));
}

function terrainCursor(x) {
  const svg = svgOf("terrain-layer"), out = $("terrain-readout");
  const fl = $("terrain-chart")._fullLayout;
  if (!terrCtx || !fl || !fl.xaxis || x === null) {
    out.innerHTML = '<span class="muted">Point at the chart to read the ground height.</span>';
    return;
  }
  const xa = fl.xaxis, ya = fl.yaxis, v = xa.p2l(x - xa._offset), X = terrCtx.x;
  let i = 0;
  for (let j = 1; j < X.length && X[j] <= terrCtx.end; j++) if (Math.abs(X[j] - v) < Math.abs(X[i] - v)) i = j;
  const px = xa._offset + xa.l2p(X[i]), py = ya._offset + ya.l2p(terrCtx.rel[i]);
  svgEl(svg, "line", { x1: px, y1: ya._offset, x2: px, y2: ya._offset + ya._length, stroke: "#e6edf2", "stroke-width": 1.2, "stroke-dasharray": "2 4", opacity: 0.75 });
  svgEl(svg, "circle", { cx: px, cy: py, r: 5, fill: NAVY, stroke: "#0e151c", "stroke-width": 2 });
  const rel = terrCtx.rel[i];
  const o = terrCtx.saved.at(-1), m = X[i] * terrCtx.div;
  if (o && m <= o.p.land.d_m.at(-1)) {
    const dh = (landAt(o.p.land, m) - o.p.land.h_m[0]) * terrCtx.k;
    svgEl(svg, "circle", { cx: px, cy: ya._offset + ya.l2p(dh), r: 4.5, fill: o.color, stroke: "#0e151c", "stroke-width": 2 });
    const say = (v) => `${v < 0 ? "−" : "+"}${Math.abs(Math.round(v))} ${u()}`;
    out.innerHTML = `<b>${X[i].toFixed(2)} ${terrCtx.du}:</b> now ${say(rel)}, saved ${say(dh)}`;
    return;
  }
  out.innerHTML = `<b>${X[i].toFixed(2)} ${terrCtx.du}:</b> ${Math.abs(Math.round(rel))} ${u()} ${rel >= 0 ? "above" : "below"} the ground at your antenna` +
    ` <span class="muted">(${Math.round(rel + terrCtx.base).toLocaleString()} ${u()} above sea level)</span>`;
}

function sweepRead(x, y) {
  const fl = $("sweep-chart")._fullLayout;
  if (!sweepCtx || !fl || !fl.xaxis) return null;
  const xa = fl.xaxis, ya = fl.yaxis, bv = xa.p2l(x - xa._offset), av = ya.p2l(y - ya._offset);
  const near = (arr, v) => arr.reduce((best, cur, j) => (Math.abs(cur - v) < Math.abs(arr[best] - v) ? j : best), 0);
  const bi = near(sweepCtx.bearings, bv), ai = near(sweepCtx.angles, av);
  const b = sweepCtx.bearings[bi], a = sweepCtx.angles[ai], z = sweepCtx.delta[bi][ai];
  $("sweep-readout").innerHTML = `<b>Heading ${b}°, ${a}°:</b> ${z === null ? "flat-ground null" : sign(z) + " dB vs flat"} <span class="muted">· click to use this heading</span>`;
  return { b, a, z };
}

// ------------------------------------------------------------------ world map beside Aim at
// An azimuthal map centered on the station: straight lines from the middle are great-circle headings.
let azimap = null, globeKey = "", globeBroken = false;
const GLOBE_R = 100, EARTH_HALF_MI = Math.PI * 3958.8;
async function drawGlobe() {
  if (globeBroken) return;
  try { azimap ??= await import("/static/azimap.js?v=1"); }
  catch (e) { globeBroken = true; $("globe").hidden = true; return; }
  const key = `${S.lat},${S.lon}`;
  if (key !== globeKey) {
    globeKey = key;
    try { await azimap.draw($("globe").querySelector("canvas"), [S.lat, S.lon], inUS(S.lat, S.lon)); }
    catch (e) { globeKey = ""; }
  }
  globeOverlay();
}
function globeSpot(pt) {
  const t = azimap.toward([S.lat, S.lon], pt), r = Math.min(1, t.mi / EARTH_HALF_MI) * GLOBE_R * .96, a = t.deg * Math.PI / 180;
  return { x: r * Math.sin(a), y: -r * Math.cos(a), deg: t.deg, mi: t.mi };
}
function globeOverlay() {
  if (!azimap) return;
  const svg = $("globe").querySelector("svg"), a = S.brg * Math.PI / 180, R = GLOBE_R;
  let h = `<circle r="${R - 1}" class="g-rim"/><path d="M0 ${-R} v10" class="g-n"/>` +
    `<line x1="0" y1="0" x2="${(R * Math.sin(a)).toFixed(1)}" y2="${(-R * Math.cos(a)).toFixed(1)}" class="g-beam"/>`;
  quickAreas.forEach((area) => {
    if (!area.pt) return;
    const p = globeSpot(area.pt), on = S.to === area.name;
    h += `<circle cx="${p.x.toFixed(1)}" cy="${p.y.toFixed(1)}" r="${on ? 6 : 4.5}" class="g-dot${on ? " on" : ""}"><title>${escapeHtml(AREAS[area.name] ? AREAS[area.name][1] : area.name)}: ${Math.round(p.deg)}°, ${Math.round(p.mi).toLocaleString()} mi</title></circle>`;
  });
  h += `<circle r="4" class="g-you"/>`;
  svg.innerHTML = h;
}
function bindGlobe() {
  const box = $("globe");
  let down = false;
  const at = (e) => {
    const r = box.getBoundingClientRect(), x = (e.clientX - r.left - r.width / 2) / (r.width / 2) * GLOBE_R,
      y = (e.clientY - r.top - r.height / 2) / (r.height / 2) * GLOBE_R;
    return { x, y };
  };
  const aimFrom = (e, tap) => {
    const { x, y } = at(e);
    if (Math.hypot(x, y) < 6) return;
    if (tap && azimap) {   // a click on a place's dot aims at that place
      const hit = quickAreas.find((area) => area.pt && Math.hypot(globeSpot(area.pt).x - x, globeSpot(area.pt).y - y) < 9);
      if (hit) { aimAt(hit); return; }
    }
    setHeading(Math.round(Math.atan2(x, -y) * 180 / Math.PI));
  };
  box.addEventListener("pointerdown", (e) => { down = true; try { box.setPointerCapture(e.pointerId); } catch { /* gone */ } aimFrom(e, true); });
  box.addEventListener("pointermove", (e) => { if (down) aimFrom(e, false); });
  const end = () => { down = false; };
  box.addEventListener("pointerup", end); box.addEventListener("pointercancel", end);
}

// ------------------------------------------------------------------ workbench: tabs and the location drawer
function showTab(id) {
  if (!document.querySelector(`.tabpanel[data-panel="${id}"]`)) id = "heading";
  document.querySelectorAll(".wb-tabs [role=tab]").forEach((t) => {
    const on = t.dataset.tab === id;
    t.setAttribute("aria-selected", on); t.tabIndex = on ? 0 : -1;
  });
  document.querySelectorAll(".tabpanel").forEach((p) => { p.hidden = p.dataset.panel !== id; });
  store.set("tab", id);
  // a chart drawn while its tab was hidden has to measure its box again
  requestAnimationFrame(() => document.querySelectorAll(`.tabpanel[data-panel="${id}"] .js-plotly-plot`)
    .forEach((g) => { if (g.offsetWidth) Plotly.Plots.resize(g); }));
}
function tabAvailable() {
  const t = document.querySelector('.wb-tabs [aria-selected="true"]');
  if (t && t.hidden) showTab("heading");
}
function openDrawer(open) {
  const d = $("station");
  d.classList.toggle("open", open);
  d.setAttribute("aria-hidden", String(!open));
  d.inert = !open;
  document.body.classList.toggle("drawer-open", open);
  $("loc-open").setAttribute("aria-expanded", String(open));
  if (open) setTimeout(() => { if (map) map.invalidateSize(); $("drawer-close").focus({ preventScroll: true }); }, 260);
  else $("loc-open").focus({ preventScroll: true });
}
function locText() {
  $("loc-text").textContent = S.src === "file" ? (S.profile_name || "Terrain from a .PRO file")
    : `${(+S.lat).toFixed(4)}, ${(+S.lon).toFixed(4)}`;
}
// Simple or Advanced: the same page and numbers, with the technical parts open or folded.
// Single sections can still be opened or closed by hand.
function setLevel(v) {
  const adv = v === "advanced";
  document.body.classList.toggle("advanced", adv);
  document.querySelectorAll("details.tech").forEach((d) => { if (!d.closest("#intro")) d.open = adv; });
  document.querySelectorAll("[data-adv]").forEach((e) => {
    e.dataset.simple ??= e.textContent;
    e.textContent = adv ? e.dataset.adv : e.dataset.simple;
  });
}
function setupWorkbench(fromLink) {
  const tabs = [...document.querySelectorAll(".wb-tabs [role=tab]")];
  tabs.forEach((t) => {
    t.onclick = () => showTab(t.dataset.tab);
    t.addEventListener("keydown", (e) => {
      if (e.key !== "ArrowRight" && e.key !== "ArrowLeft") return;
      const vis = tabs.filter((x) => !x.hidden), i = vis.indexOf(t);
      const n = vis[(i + (e.key === "ArrowRight" ? 1 : vis.length - 1)) % vis.length];
      showTab(n.dataset.tab); n.focus();
    });
  });
  showTab(store.get("tab") || "heading");
  // charts follow their box (tabs, the score card appearing, the window), not only the window
  const fit = new ResizeObserver((es) => es.forEach(({ target: g }) => {
    if (g.offsetWidth && g._fullLayout) Plotly.Plots.resize(g).then(() => { if (g.id === "pattern-chart" || g.id === "aoa-chart") drawCursor(); });
  }));
  document.querySelectorAll(".chart").forEach((g) => fit.observe(g));
  $("station").inert = true;
  $("loc-open").onclick = () => openDrawer(true);
  ["drawer-close", "drawer-done", "drawer-bg"].forEach((id) => { $(id).onclick = () => openDrawer(false); });
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && $("station").classList.contains("open") && !$("mapbox").classList.contains("big")) openDrawer(false);
  });
  initHelp();
  // first visit: say what this is, then go to the location. A shared link goes straight to its result.
  const first = !fromLink && !store.get("intro");
  if (first) store.set("intro", "1");
  initIntro(first, () => openDrawer(true));
  const level = store.get("level") === "advanced" ? "advanced" : "simple";
  segment("level", level, (v) => { store.set("level", v); setLevel(v); });
  setLevel(level);
  $("try-height").onclick = () => { showTab("heights"); runHeightScan(); };
}

init().catch(e => { showError("Couldn't load the app: " + e.message); setBusy(false); });

// ------------------------------------------------------------------ site score (Figure of Merit)
// HFTA's Figure of Merit: 10·log10(Σ linear gain × share of arrivals) over 1–34°.
function fomOf(gain, angles, pct) {
  let sum = 0;
  for (let a = 1; a <= 34 && a <= pct.length; a++) {
    const i = angles.indexOf(a);
    if (i >= 0) sum += Math.pow(10, gain[i] / 10) * pct[a - 1] / 100;
  }
  return sum > 0 ? 10 * Math.log10(sum) : null;
}
// A pin's score against the current result's statistics (same band and region only).
function pinFom(p) {
  const q = last && last.aoa;
  if (!q || !q.pct || q.fom_terrain_dbi === null || p.fomBand !== last.req.band) return null;
  const f = fomOf(p.gain, last.angles, q.pct);
  return f === null ? null : Math.round((f - q.fom_terrain_dbi) * 10) / 10;
}

function drawScore() {
  const d = last, q = d.aoa, card = $("score-card");
  if (!hscanFor || hscanFor !== scanKey()) { $("hscan-chart").hidden = true; $("hscan-msg").textContent = ""; }
  $("hscan-card").classList.toggle("na", !q);
  if (!q) { card.hidden = true; return; }
  card.hidden = false;
  const sel = $("region");
  const opts = [`<option value="">Auto${q.auto_region ? ` (${escapeHtml(q.regions.find((r) => r.id === q.auto_region).name)})` : " (none ahead)"}</option>`]
    .concat(q.regions.map((r) => `<option value="${r.id}">${escapeHtml(r.name)} · ${r.deg}° · ${fmtKm(Math.round(r.km / 100) * 100)}</option>`));
  if (d.req.region === "none") opts.push(`<option value="none">${escapeHtml(AREAS[d.req.to] ? AREAS[d.req.to][0] : "This area")}: no data</option>`);
  sel.innerHTML = opts.join("");
  sel.value = d.req.region || "";
  if (!q.pct) {
    $("fom-delta").textContent = "–"; $("fom-delta").className = "val";
    $("fom-sub").textContent = q.note || "";
    $("aoa-cap").textContent = ""; $("aoa-plain").textContent = ""; $("aoa-why").textContent = ""; $("fom-list").innerHTML = "";
    Plotly.purge("aoa-chart");
    $("aoa-readout").hidden = true; $("aoa-layer").hidden = true;
    return;
  }
  const dlt = q.fom_delta_db;
  $("fom-delta").innerHTML = `${sign(dlt)}<small>dB</small>`;
  $("fom-delta").className = "val" + (dlt >= LITTLE_DB ? " good" : dlt <= -LITTLE_DB ? " bad" : "");
  const off = q.off_beam_deg > 20 ? ` <span class="muted">(the beam is ${q.off_beam_deg}° off this region's direction)</span>` : "";
  $("fom-sub").innerHTML = `on average, toward <b>${escapeHtml(q.region_name)}</b> on ${d.req.band}${off}.<br>${q.fom_terrain_dbi.toFixed(1)} dBi over your land, ` +
    `${q.fom_flat_dbi.toFixed(1)} dBi over flat ground.` + (areaNote(d.req, q) ? `<br>${areaNote(d.req, q)}` : "") +
    pins.filter((p) => p.fomBand === d.req.band).map((p) => { const v = versusPin(p); return `<span class="vs-saved"><b class="${v.tone}">${sign(v.db)} dB</b> compared with ${p.ab ? "spot A" : `saved ${escapeHtml(p.label)}`}</span>`; }).join("");
  const A = d.angles, top = SCORE_TOP_DEG, idx = A.map((a, i) => (a <= top ? i : -1)).filter((i) => i >= 0);
  const mine = pins.some((p) => p.ab) ? "Spot B" : pins.length ? "Current setup" : "Your terrain";
  const traces = [
    { type: "bar", x: q.angles, y: q.pct, yaxis: "y2", marker: { color: "rgba(95,208,143,0.38)", line: { width: 0 } } },
    { type: "scatter", mode: "lines", x: idx.map((i) => A[i]), y: idx.map((i) => d.gain[i]), line: { color: NAVY, width: 2.6 } },
    { type: "scatter", mode: "lines", x: idx.map((i) => A[i]), y: idx.map((i) => d.flat[i]), line: { color: AMBER, dash: "dash", width: 2 } },
  ];
  const rows = [[mine, NAVY, "solid", q.fom_terrain_dbi], ["Flat ground", AMBER, "dashed", q.fom_flat_dbi]];
  pins.forEach((p, i) => {
    const color = pinColor(p, i), same = p.fomBand === d.req.band;
    if (!same) return;   // the arrival angles shown are for one band
    traces.push({ type: "scatter", mode: "lines", x: idx.map((j) => A[j]), y: idx.map((j) => p.gain[j]), line: { color, dash: "dot", width: 2 } });
    rows.push([p.ab ? "Spot A" : `Saved: ${p.label}`, color, "dotted", fomOf(p.gain, A, q.pct)]);
  });
  // the last column always reads from the current setup's side, like the score above it
  const now = rows[0][3];
  $("fom-list").innerHTML = `<li class="fom-head"><span></span><span></span><span>Strength</span><span>Now vs this</span></li>` + rows.map(([name, color, dash, f], i) =>
    `<li><span class="pin-sw" style="border-color:${color};border-top-style:${dash}"></span><span>${escapeHtml(name)}</span><b>${f === null ? "–" : f.toFixed(1)}<small> dBi</small></b>` +
    `<span class="fom-diff ${i && f !== null ? toneOf(now - f) : ""}">${!i || f === null ? "" : sign(now - f) + " dB"}</span></li>`).join("");
  const gmax = Math.max(...idx.flatMap((i) => [d.gain[i], d.flat[i], ...pins.filter((p) => p.fomBand === d.req.band).map((p) => p.gain[i])]));
  const layout = { ...baseLayout(), margin: { t: 8, r: 52, b: 44, l: 52 },
    xaxis: axis("Angle above the horizon", { range: [0, top + 0.5], ticksuffix: "°", dtick: 5, zeroline: false }),
    yaxis: axis("Signal strength (dBi)", { range: [Math.max(FLOOR_DB, gmax - 30), gmax + 2], zeroline: false }),
    yaxis2: axis("How often it's used", { overlaying: "y", side: "right", showgrid: false, rangemode: "tozero", ticksuffix: "%", tickformat: ".0f", nticks: 5 }) };
  $("aoa-readout").hidden = false; $("aoa-layer").hidden = false;
  Plotly.react("aoa-chart", traces, layout, { ...PLOT_CONFIG }).then(drawCursor);
  // why the average differs from the number at any one angle
  const at = q.angles.filter((a) => a <= top && q.pct[a - 1] >= 1).map((a) => { const i = A.indexOf(a); return { a, diff: d.gain[i] - d.flat[i], weak: inWeakSpot(d.flat, i) }; }).filter((x) => !x.weak);
  const hi = at.reduce((m, x) => (!m || x.diff > m.diff ? x : m), null), lo = at.reduce((m, x) => (!m || x.diff < m.diff ? x : m), null);
  $("aoa-why").innerHTML = !hi || hi.diff - lo.diff < 3 ? "" :
    `<b>${sign(dlt)} dB is the average</b>, with the busiest angles counting most. Single angles range from ` +
    `<b>${sign(lo.diff)} dB</b> at ${lo.a}° to <b>${sign(hi.diff)} dB</b> at ${hi.a}°.`;
  $("aoa-plain").textContent = `The green bars show which angles signals between here and ${q.region_name} really use. A tall bar means that angle is used often. You want the blue line to be high where the bars are tall.`;
  const src = q.source;
  $("aoa-cap").textContent = `The average strength is HFTA's Figure of Merit. Green bars: how often signals between here and ${q.region_name} use each elevation angle on ${d.req.band}, ` +
    `over a solar cycle (VOACAP, sunspot numbers ${src.ssn_levels.map((x) => x[0]).join("–").replace(/–.*–/, "–")}, every hour of ${src.months.length} months). ` +
    `${q.share_in_range_pct}% of them fall at 1–34°, the range the score uses, as in HFTA. ` +
    "A long-term average, not a forecast; the statistics come from a " + `${src.grid_deg}° worldwide grid and are ours, not HFTA's.`;
}

// ------------------------------------------------------------------ height scan
let hscanFor = null, hscanAbort = null;
const scanKey = () => last ? JSON.stringify({ ...payload(last.req), h_ft: 0, custom: "" , n: last.req.n }) + (last.aoa && last.aoa.region) : "";
async function runHeightScan() {
  if (!last || !last.aoa || !last.aoa.pct) return;
  if (hscanAbort) hscanAbort.abort();
  hscanAbort = new AbortController();
  const btn = $("hscan-go"), key = scanKey();
  btn.disabled = true; $("hscan-msg").textContent = "Calculating the site score at about 25 heights…";
  try {
    const body = { ...payload(last.req), region: last.aoa.region || last.req.region };
    const r = await fetch("/api/heights", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body), signal: hscanAbort.signal });
    const q = await r.json();
    if (!r.ok) throw new Error(apiError(q.detail));
    hscanFor = key;
    const x = q.rows.map((p) => toDisp(p.top_ft));
    const cur = q.rows.find((p) => p.top_ft === q.current_ft);
    const traces = [
      { type: "scatter", mode: "lines", x, y: q.rows.map((p) => p.fom_flat_dbi), line: { color: AMBER, dash: "dash", width: 2 },
        hovertemplate: `%{x:.0f} ${u()}: %{y:.1f} dBi<extra>Flat ground</extra>` },
      { type: "scatter", mode: "lines+markers", x, y: q.rows.map((p) => p.fom_terrain_dbi), line: { color: NAVY, width: 2.6 }, marker: { size: 5, color: NAVY },
        customdata: q.rows.map((p) => sign(p.fom_terrain_dbi - p.fom_flat_dbi)), hovertemplate: `%{x:.0f} ${u()}: %{y:.1f} dBi, <b>%{customdata} dB vs flat</b><extra>Your terrain</extra>` },
      ...(cur ? [{ type: "scatter", mode: "markers", x: [toDisp(cur.top_ft)], y: [cur.fom_terrain_dbi], marker: { size: 12, color: TOWER, symbol: "diamond" },
        hovertemplate: `Now: %{x:.0f} ${u()}, %{y:.1f} dBi<extra></extra>` }] : []),
    ];
    const layout = { ...baseLayout(), hovermode: "x unified", margin: { t: 8, r: 20, b: 44, l: 52 },
      xaxis: axis(`${q.stack_ratio.length > 1 ? "Top antenna height" : "Antenna height"} (${u()})`, { zeroline: false }),
      yaxis: axis("Average strength (dBi)", { zeroline: false }) };
    $("hscan-chart").hidden = false;
    await Plotly.react("hscan-chart", traces, layout, PLOT_CONFIG);
    const best = q.rows.find((p) => p.top_ft === q.best_ft);
    // the lowest height that gives up less than a noticeable amount, as in Plan my station
    const enough = q.rows.find((p) => best.fom_terrain_dbi - p.fom_terrain_dbi <= LITTLE_DB), more = best.fom_terrain_dbi - enough.fom_terrain_dbi;
    const below = cur ? best.fom_terrain_dbi - cur.fom_terrain_dbi : 0;
    $("hscan-msg").innerHTML = `Toward ${escapeHtml(q.region_name)} on ${q.band.toUpperCase()}, <b>${fmtLen(enough.top_ft)} ${u()}</b> is enough. ` +
      (enough === best ? "It's the best height we tried." : `The best height we tried, ${fmtLen(q.best_ft)} ${u()}, is only ${more.toFixed(1)} dB better, too little to notice.`) +
      (cur ? ` You're at ${fmtLen(cur.top_ft)} ${u()} now, ` + (below < 0.05 ? "the best height." : `${below.toFixed(1)} dB below the best.`) : "") +
      (q.stack_ratio.length > 1 ? " Heights are for the top antenna; the others keep their proportions." : "") +
      " Blue line: your land. Dashed line: flat ground." + (cur ? " Red diamond: where you are now." : "");
  } catch (e) {
    if (e.name !== "AbortError") $("hscan-msg").textContent = e.message;
  } finally { btn.disabled = false; }
}

// 360° sweep: top-down relief disc ringed by petals of terrain benefit (site score vs flat) per heading.
const SWEEP_SHORT = { EU: "Europe", JA: "Japan", SA: "S America", AS: "S Asia", AF: "S Africa", OC: "Pacific", US: "USA" };
function sweepInfo(i) {
  const x = sweepCtx.dx && sweepCtx.dx[i];
  const reg = x && x.region, r = (sweepCtx.regions || []).find((q) => q.id === reg);
  return { b: sweepCtx.bearings[i], v: x ? x.delta_db : null, reg, name: r ? r.name : null };
}
function sweepSel() {
  const n = sweepCtx.bearings.length, step = 360 / n;
  return Math.round(norm360(S.brg) / step) % n;
}
function earthColor(t) {
  const a = [[0, [85, 100, 63]], [0.5, [154, 160, 106]], [1, [232, 220, 188]]];
  t = Math.max(0, Math.min(1, t));
  for (let i = 1; i < a.length; i++) if (t <= a[i][0]) {
    const u = (t - a[i - 1][0]) / (a[i][0] - a[i - 1][0]), p = a[i - 1][1], q = a[i][1];
    return `rgb(${p.map((v, k) => Math.round(v + (q[k] - v) * u))})`;
  }
}
function drawSweepDisc() {
  const d = sweepCtx, svg = $("sweep-disc");
  if (!d || !d.relief) return;
  const W = 500, c = W / 2, R0 = W * .3, Rmax = W * .45, sc = (Rmax - R0) / 12;
  const n = d.bearings.length, step = 360 / n, sel = sweepSel();
  const rel = d.relief.flat(), lo = Math.min(-1, ...rel), hi = Math.max(0, ...rel);
  const pt = (b, r) => [c + r * Math.sin(b * Math.PI / 180), c - r * Math.cos(b * Math.PI / 180)];
  const quad = (a0, a1, r0, r1) => { const p = [pt(a0, r0), pt(a1, r0), pt(a1, r1), pt(a0, r1)]; return "M" + p.map((q) => q.map((v) => v.toFixed(1)).join(",")).join("L") + "Z"; };
  const css = getComputedStyle(document.documentElement), cv = (k) => css.getPropertyValue(k).trim();
  const help = cv("--navy"), hurt = cv("--bad"), ink = cv("--text"), muted = cv("--muted"), line = cv("--line-strong");
  let h = "";
  d.relief.forEach((row, i) => {
    const b = d.bearings[i], K = row.length;
    row.forEach((v, k) => {
      const t = hi - lo < 1 ? 1 : (v - lo) / (hi - lo), col = earthColor(t);
      h += `<path d="${quad(b - step / 2, b + step / 2, R0 * k / K, R0 * (k + 1) / K)}" fill="${col}" stroke="${col}" stroke-width=".6"/>`;
    });
  });
  h += `<circle cx="${c}" cy="${c}" r="${R0}" fill="none" stroke="${ink}" stroke-opacity=".45"/>`;
  [5, 10].forEach((v) => {
    const [tx, ty] = pt(20, R0 + v * sc);
    h += `<circle cx="${c}" cy="${c}" r="${R0 + v * sc}" fill="none" stroke="${line}" stroke-dasharray="3 4"/>` +
      `<text x="${tx + 3}" y="${ty - 2}" font-size="11" fill="${muted}">+${v} dB</text>`;
  });
  d.bearings.forEach((b, i) => {
    const v = sweepInfo(i).v;
    if (v === null) return;
    const r1 = R0 + 2 + Math.max(-R0 * .25, Math.min(12, v) * sc);
    h += `<path d="${quad(b - step * .42, b + step * .42, R0 + 2, r1)}" fill="${v >= 0 ? help : hurt}" opacity="${i === sel ? 1 : .72}"/>`;
  });
  (d.regions || []).forEach((r) => {
    const [x, y] = pt(r.deg, Rmax + 16), s = Math.sin(r.deg * Math.PI / 180);
    const anc = s > .3 ? "start" : s < -.3 ? "end" : "middle";
    h += `<text x="${x.toFixed(1)}" y="${(y + 4).toFixed(1)}" text-anchor="${anc}" font-size="13" font-weight="600" fill="${ink}">${escapeHtml(SWEEP_SHORT[r.id] || r.name)}</text>`;
  });
  ["N", "E", "S", "W"].forEach((t, k) => {
    const [x, y] = pt(k * 90, R0 - 13);
    h += `<text x="${x}" y="${y + 4}" text-anchor="middle" font-size="12" font-weight="700" fill="#fff" stroke="#3b4a33" stroke-width="3" paint-order="stroke">${t}</text>`;
  });
  const [sx, sy] = pt(d.bearings[sel], Rmax - 4);
  h += `<line x1="${c}" y1="${c}" x2="${sx.toFixed(1)}" y2="${sy.toFixed(1)}" stroke="${ink}" stroke-width="2"/><circle cx="${sx.toFixed(1)}" cy="${sy.toFixed(1)}" r="5" fill="${ink}"/>` +
    `<circle cx="${c}" cy="${c}" r="6" fill="${ink}" stroke="#0e151c" stroke-width="2"/>`;
  svg.setAttribute("viewBox", `0 0 ${W} ${W}`);
  svg.innerHTML = h;
  drawSweepVerdict(sel);
}
function drawSweepVerdict(sel) {
  const o = sweepInfo(sel), band = last ? last.req.band : "";
  const big = $("sweep-big");
  big.textContent = o.v === null ? "–" : `${sign(o.v)} dB`;
  big.className = "sweep-big " + (o.v === null ? "" : o.v >= 0 ? "pos" : "neg");
  $("sweep-hd").textContent = `Heading ${o.b}° ${compassName(o.b)}` + (o.reg ? `, toward ${o.name}` : "");
  $("sweep-sub").textContent = o.v === null ? "No arrival-angle statistics here, so no score for this heading." :
    sweepCtx.dx[sel].low_deg ? `Your land and water vs flat ground, averaged over the low angles (${sweepCtx.dx[sel].low_deg.join("–")}°). Experimental vertical.` :
    o.reg ? `Your terrain vs flat ground, weighted by how often ${band} signals from ${o.name} arrive at each angle.` :
      `No target region within 35° of this heading, so this uses typical DX arrival angles from your station.`;
  const all = sweepCtx.bearings.map((_, i) => ({ i, ...sweepInfo(i) })).filter((x) => x.v !== null);
  // one entry per direction: skip headings within 20° of one already listed
  const pick = (arr) => arr.filter((o2, k, a) => a.findIndex((p) => Math.abs(((p.b - o2.b + 540) % 360) - 180) < 30) === k).slice(0, 4);
  const li = (arr) => arr.map((x) => `<button type="button" data-b="${x.b}"><span>${x.b}° ${compassName(x.b)}` +
    (x.reg ? ` <small>${escapeHtml(SWEEP_SHORT[x.reg] || x.name)}</small>` : "") +
    `</span><b class="${x.v >= 0 ? "pos" : "neg"}">${sign(x.v)} dB</b></button>`).join("");
  $("sweep-best").innerHTML = li(pick([...all].sort((a, b) => b.v - a.v)));
  $("sweep-worst").innerHTML = li(pick([...all].sort((a, b) => a.v - b.v)));
}
async function drawSweepHeat() {
  const d = sweepCtx;
  if (!d) return;
  const z = d.angles.map((_, j) => d.delta.map((row) => row[j]));
  const vals = d.delta.flat().filter((v) => v !== null).map(Math.abs).sort((a, b) => a - b);
  const lim = Math.min(10, vals[Math.floor(vals.length * 0.98)] || 1);
  await Plotly.react("sweep-chart", [{ type: "heatmap", x: d.bearings, y: d.angles, z, zmin: -lim, zmax: lim, hoverongaps: false,
    colorscale: [[0, "#ff6b5a"], [0.5, "#1a2733"], [1, "#5ec8d8"]],
    colorbar: { title: { text: "dB vs flat", side: "right" }, thickness: 12 },
    hovertemplate: "Heading %{x}°, %{y}°: %{z:+.1f} dB<extra></extra>" }],
    { ...baseLayout(), plot_bgcolor: "#24323f", margin: { t: 12, r: 20, b: 52, l: 60 },
      xaxis: axis("Heading", { ticksuffix: "°", dtick: 45 }), yaxis: axis("Elevation angle", { ticksuffix: "°", range: [0, 35] }),
      shapes: [{ type: "line", x0: S.brg, x1: S.brg, yref: "paper", y0: 0, y1: 1, line: { color: "#e6edf2", dash: "dot", width: 1 } }] },
    PLOT_CONFIG);
  $("sweep-readout").innerHTML = '<span class="muted">Point at a column to read it; click to use that heading.</span>';
}
function sweepDiscHeading(e) {
  const r = $("sweep-disc").getBoundingClientRect(), x = e.clientX - r.left - r.width / 2, y = e.clientY - r.top - r.height / 2;
  const step = 360 / sweepCtx.bearings.length;
  return norm360(Math.round(((Math.atan2(x, -y) * 180 / Math.PI + 360) % 360) / step) * step);
}
function bindSweepDisc() {
  const disc = $("sweep-disc");
  disc.addEventListener("click", (e) => { if (sweepCtx) useSweepHeading(sweepDiscHeading(e)); });
  disc.addEventListener("keydown", (e) => {
    if (!sweepCtx) return;
    const step = 360 / sweepCtx.bearings.length;
    if (e.key === "ArrowRight" || e.key === "ArrowUp") { useSweepHeading(S.brg + step); e.preventDefault(); }
    if (e.key === "ArrowLeft" || e.key === "ArrowDown") { useSweepHeading(S.brg - step); e.preventDefault(); }
  });
  ["sweep-best", "sweep-worst"].forEach((id) => $(id).addEventListener("click", (e) => {
    const b = e.target.closest("button"); if (b) useSweepHeading(+b.dataset.b);
  }));
  $("sweep-more").addEventListener("toggle", () => { if ($("sweep-more").open) drawSweepHeat(); });
}
// Picking a heading from the sweep keeps the sweep on screen; the main charts update for that heading.
function useSweepHeading(b) {
  const keep = sweepCtx;
  if (S.lp) { S.lp = false; drawQuickAim(); }   // the sweep is scored on the short path
  setHeading(b);
  sweepCtx = keep;
  $("sweep-out").hidden = false; $("sweep-more").hidden = false;
  drawSweepDisc();
}

// ------------------------------------------------------------------ plan my station
// One height for the whole tower: every chosen band toward every chosen region.
const plan = { bands: null, regions: null, max: 100 };
let planFor = null, planAbort = null, planData = null;
const planKey = () => last ? JSON.stringify([{ ...payload(last.req), brg: 0, band: "", region: null, low: 0, high: 0,
  h_ft: 0, custom: last.req.n > 1 || last.req.custom.trim() ? payload(last.req).custom : "" }, plan]) : "";

function planChips(id, items, chosen, onChange) {
  $(id).innerHTML = "";
  items.forEach(({ v, label }) => {
    const b = document.createElement("button");
    b.type = "button"; b.textContent = label;
    const show = () => { b.classList.toggle("on", chosen.includes(v)); b.setAttribute("aria-pressed", String(chosen.includes(v))); };
    b.onclick = () => {
      const i = chosen.indexOf(v);
      if (i >= 0) chosen.splice(i, 1); else chosen.push(v);
      show(); onChange();
    };
    show(); $(id).appendChild(b);
  });
}

function drawPlanPicks() {
  if (!last || last.req.src !== "map" || !last.aoa) return;
  const saved = (k) => { try { const v = JSON.parse(store.get(k)); return Array.isArray(v) ? v : null; } catch { return null; } };
  plan.bands ??= saved("plan.bands")?.filter((b) => options.bands.includes(b)) || ["20m", "15m", "10m"];
  plan.regions ??= saved("plan.regions")?.filter((k) => last.aoa.regions.some((r) => r.id === k)) || ["EU", "JA", "SA", "AF"];
  const changed = () => { store.set("plan.bands", JSON.stringify(plan.bands)); store.set("plan.regions", JSON.stringify(plan.regions)); planStale(); };
  planChips("plan-bands", options.bands.map((b) => ({ v: b, label: b.toUpperCase() })), plan.bands, changed);
  planChips("plan-regions", last.aoa.regions.map((r) => ({ v: r.id, label: `${r.name} ${last.aoa.long_path ? norm360(r.deg + 180) : r.deg}°` })), plan.regions, changed);
  $("plan-max").innerHTML = [50, 70, 100, 120, 160, 200].map((h) => `<option value="${h}">${Math.round(toDisp(h))} ${u()}</option>`).join("");
  $("plan-max").value = String(plan.max);
  $("plan-max").onchange = (e) => { plan.max = +e.target.value; planStale(); };
  planStale();
}

// Results stay on screen only while they match the settings they were made for.
function planStale() {
  if (planAbort && planFor !== planKey()) planAbort.abort();
  const fresh = planData && planFor === planKey();
  $("plan-out").hidden = !fresh;
  if (fresh) drawPlan(); else $("plan-msg").textContent = planData ? "Settings changed. Compare again to update." : "";
}

async function runPlan() {
  if (!last || !plan.bands) { $("plan-msg").textContent = "Still loading your location. Try again in a moment."; return; }
  if (last.req.src !== "map") return;
  if (!plan.bands.length || !plan.regions.length) { $("plan-msg").textContent = "Pick at least one band and one region."; return; }
  if (planAbort) planAbort.abort();
  const ctl = planAbort = new AbortController();
  const btn = $("plan-go"), key = planFor = planKey();
  planData = null; btn.disabled = true; $("plan-out").hidden = true;
  $("plan-msg").textContent = `Scoring ${plan.bands.length * plan.regions.length} paths at each height. This can take up to a minute…`;
  let msg = "";
  try {
    const r = await fetch("/api/plan", { method: "POST", headers: { "Content-Type": "application/json" }, signal: ctl.signal,
      body: JSON.stringify({ ...payload(last.req), bands: plan.bands, regions: plan.regions, max_ft: plan.max }) });
    const q = await r.json();
    if (!r.ok) throw new Error(apiError(q.detail));
    if (key !== planKey()) return;
    planData = q;
    drawPlan();
  } catch (e) {
    msg = e.name === "AbortError" ? (planAbort === ctl ? "Settings changed. Compare again to update." : null) : e.message;
  } finally {
    if (planAbort === ctl) { btn.disabled = false; planAbort = null; if (msg !== null) $("plan-msg").textContent = msg; }
  }
}

function drawPlan() {
  const q = planData, len = (ft) => `${fmtLen(ft)} ${u()}`, stack = q.stack_ratio.length > 1;
  const pick = q.rows.find((r) => r.top_ft === q.pick_ft), best = q.rows.find((r) => r.top_ft === q.best_ft);
  const worst = pick.loss_db.indexOf(Math.max(...pick.loss_db));
  const pathName = (p) => `${escapeHtml(p.region_name)} on ${p.band.toUpperCase()}`;
  $("plan-out").hidden = false;
  $("plan-msg").textContent = "";
  $("plan-answer").innerHTML = `<b>${len(q.pick_ft)}</b>${stack ? " for the top antenna" : ""} is enough. ` +
    (q.pick_ft === q.best_ft
      ? "It has the best average over your paths."
      : `Going up to ${len(q.best_ft)} gains only ${(pick.avg_loss_db - best.avg_loss_db).toFixed(1)} dB on average, too little to notice.`) +
    (pick.loss_db[worst] >= 1 ? ` It gives up the most toward ${pathName(q.paths[worst])}: ${pick.loss_db[worst].toFixed(1)} dB below ${len(q.paths[worst].best_ft)}.` : "");
  const cls = (v) => (v <= 1 ? "p0" : v <= 3 ? "p1" : "p2");
  const byBand = q.bands.map((b) => [b, q.paths.filter((p) => p.band === b).length]).filter((x) => x[1]);
  const short = { EU: "Europe", JA: "Japan", SA: "S. Am.", AS: "S. Asia", AF: "Africa", OC: "Pacific", US: "USA" };
  const first = new Set(); let n = 0; byBand.forEach(([, c]) => { first.add(n); n += c; });
  const edge = (j) => (first.has(j) ? " edge" : "");
  $("plan-table").innerHTML = `<thead><tr><th rowspan="2">${stack ? "Top height" : "Height"}</th><th rowspan="2">Average</th>` +
    byBand.map(([b, c]) => `<th colspan="${c}" class="edge band">${b.toUpperCase()}</th>`).join("") + "</tr><tr>" +
    q.paths.map((p, j) => `<th class="${edge(j)}" title="${escapeHtml(p.region_name)}, ${p.deg}°">${short[p.region]}</th>`).join("") + "</tr></thead><tbody>" +
    q.rows.map((r) => `<tr class="${r === pick ? "pick" : ""}"><td><button class="linkbtn" data-h="${r.top_ft}" title="Use this height">${len(r.top_ft)}</button></td>` +
      `<td><b>${sign(-r.avg_loss_db)}</b></td>` + r.loss_db.map((v, j) =>
        `<td class="${cls(v)}${edge(j)}"><button data-h="${r.top_ft}" data-j="${j}" title="${escapeHtml(pathName(q.paths[j]))} at ${len(r.top_ft)}: site score ${r.fom_dbi[j].toFixed(1)} dBi. Click to see the pattern.">${v < 0.05 ? "best" : sign(-v)}</button></td>`).join("") + "</tr>").join("") +
    `</tbody><tfoot><tr><td colspan="2">Your terrain vs flat, at ${len(q.pick_ft)}</td>` +
    q.paths.map((p, j) => `<td class="${p.terrain_vs_flat_db >= 1 ? "pos" : p.terrain_vs_flat_db <= -1 ? "neg" : ""}${edge(j)}">${sign(p.terrain_vs_flat_db)}</td>`).join("") + "</tr></tfoot>";
  const odd = q.paths.filter((p) => p.one_foot_db >= 1);
  $("plan-notes").textContent = "dB below the best height for each path. Click a cell to open that path." +
    (last.req.ant === "dipole" || last.req.ant === "inv_v" || last.req.ant === "delta" ? " A wire antenna that can't turn is only broadside to two opposite directions; each path here assumes it faces the region." : "") +
    (stack ? " The stack keeps its proportions." : "") +
    (odd.length ? ` At ${len(q.pick_ft)}, moving 1 ft changes ${odd.map((p) => `${p.region_name} on ${p.band.toUpperCase()}`).join(", ")} by 1 dB or more, so treat those as rough.` : "") +
    (q.skipped.length ? ` Left out, no arrival-angle statistics: ${q.skipped.map((p) => `${p.region_name} on ${p.band.toUpperCase()}`).join(", ")}.` : "");
  $("plan-table").onclick = (e) => {
    const b = e.target.closest("button[data-h]");
    if (b) usePlan(+b.dataset.h, b.dataset.j === undefined ? null : q.paths[+b.dataset.j]);
  };
}

// Take a height (and a path) from the plan into the main view.
function usePlan(topFt, path) {
  const top = Math.max(...last.heights_ft);
  S.hs = last.heights_ft.map((h) => (h * topFt) / top).sort((a, b) => a - b);
  if (S.custom.trim()) {
    const k = topFt / top;
    S.custom = S.custom.replace(/,/g, " ").split(/\s+/).filter(Boolean)
      .map((t) => Number((parseFloat(t) * k).toFixed(3)) + (t.endsWith("*") ? "*" : "")).join(" ");
    $("custom").value = S.custom;
  }
  if (path) {
    if (S.band !== path.band) { S.band = path.band; S.mhz = null; mhzBox(); }
    segment("band", S.band, (v) => { S.band = v; S.mhz = null; mhzBox(); stackNote(); schedule(); });
    S.region = path.region; S.to = null;
    if (S.lp) { S.lp = false; drawQuickAim(); }   // plans are for the short path
    setHeading(path.deg, false);
  }
  buildHeights();
  showTab("heading");
  schedule(0);
}
