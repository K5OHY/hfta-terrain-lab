// The "Analyze an area" page: mark an area, run it on this computer, look at the colored map and the spots.
const $ = (id) => document.getElementById(id);
const store = {
  get(k) { try { return JSON.parse(localStorage.getItem("hfta.area." + k)); } catch { return null; } },
  set(k, v) { try { localStorage.setItem("hfta.area." + k, JSON.stringify(v)); } catch { /* private mode */ } },
};
const REGIONS = [["EU", "Europe"], ["JA", "Japan"], ["SA", "South America"], ["AF", "Southern Africa"], ["OC", "Australia / Pacific"], ["AS", "South Asia"], ["US", "USA"], ["POP", "US population"]];
const NAMES = Object.fromEntries(REGIONS);
const sign = (x) => (Math.abs(x) < .05 ? "0.0" : (x > 0 ? "+" : "−") + Math.abs(x).toFixed(1));
const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text !== undefined) e.textContent = text; return e; };
const sizeText = (km2) => (km2 / 2.58999 >= 1 ? `${(km2 / 2.58999).toFixed(km2 > 26 ? 0 : 1)} square miles` : `${Math.max(1, Math.round(km2 * 247.105))} acres`);
const timeText = (s) => (s < 90 ? `${Math.max(5, Math.round(s / 5) * 5)} seconds` : s < 5400 ? `${Math.round(s / 60)} minutes` : `${(s / 3600).toFixed(1)} hours`);

/** The same, short enough for a button, from the least to the most. */
function rangeText([a, b]) {
  const [k, unit, r] = b < 90 ? [1, "sec", (v) => Math.max(5, Math.round(v / 5) * 5)] : b < 5400 ? [60, "min", (v) => Math.max(1, Math.round(v))] : [3600, "hr", (v) => (v < 10 ? +v.toFixed(1) : Math.round(v))];
  const lo = r(a / k), hi = r(b / k);
  return lo === hi ? `${hi} ${unit}` : `${lo}–${hi} ${unit}`;
}

const saved = store.get("setup") || {};
const S = { ring: null, park: null, spot: null, band: saved.band || "20m", h: saved.h || 30, regions: saved.regions || ["EU", "JA", "SA", "AF", "OC", "AS", "US"], detail: saved.detail || "normal", make: saved.make || "full", miles: saved.miles || 5, peakMiles: saved.peakMiles || 0 };
/** What the page can make. id is the server's mode. */
const MODES = [
  { id: "full", name: "Find the best radio spots", text: "3D map with the land colored by how your signal does.", go: "Find the best radio spots" },
  { id: "map", name: "Just the 3D map", text: "The land only, ready in seconds. You can add scores later.", go: "Make the 3D map" },
  { id: "sota", name: "Score the SOTA summits", text: "3D map with scores only in the activation zones.", go: "Score the summits" },
];
if (!MODES.some((m) => m.id === S.make)) S.make = "full";
const bare = (d) => d.mode === "map";                      // only the land: no engine run, so no scores or targets
const tops1 = (d) => d.mode === "sota";                    // the land, with scores only in the activation zones (d.zones)
let current = null, polling = null;

async function api(path, body, method) {
  const r = await fetch(path, body ? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) } : { method: method || "GET" });
  const j = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(typeof j.detail === "string" ? j.detail : "Check the settings and try again.");
  return j;
}
/** Says what went wrong under the settings, with a button to try again when that can help. */
function fail(e, again) {
  $("error").hidden = !e;
  $("error").textContent = e ? (e instanceof TypeError ? "The app isn't answering. Is it still running?" : e.message) : "";
  if (e && again) { const b = el("button", "btn small", "Try again"); b.onclick = () => { fail(); again(); }; $("error").append(" ", b); }
}

// ------------------------------------------------------------------ map
const map = L.map("map", { zoomControl: true, worldCopyJump: false });
map.attributionControl.setPrefix(false);
const view = store.get("view");
map.setView(view ? view.c : [31.5, -100], view ? view.z : 5);
/** The map repeats the world sideways, so scrolling left from the US reaches a copy of Japan at -221 degrees. Moves the view the
    same number of whole turns, which looks the same, and gives how many degrees that was. */
function home(lng) {
  const turn = -360 * Math.floor((lng + 180) / 360), c = map.getCenter();
  if (turn) map.setView([c.lat, c.lng + turn], map.getZoom(), { animate: false });
  return turn;
}
map.on("click", (e) => { if (!mode) e.latlng = L.latLng(e.latlng.lat, e.latlng.lng + home(e.latlng.lng)); });      // first, so every other click sees the real place
map.on("moveend", () => { if (!mode) home(map.getCenter().lng); });      // so parks and summits show there too; not halfway through a drawing
map.on("moveend", () => store.set("view", { c: map.getCenter(), z: map.getZoom() }));
const LAYERS = {
  sat: () => L.tileLayer("https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}", { maxZoom: 19, attribution: "Imagery © Esri, Maxar, Earthstar Geographics" }),
  topo: () => L.tileLayer("https://{s}.tile.opentopomap.org/{z}/{x}/{y}.png", { maxZoom: 19, maxNativeZoom: 17, attribution: "© OpenTopoMap (CC-BY-SA), © OpenStreetMap contributors" }),
  osm: () => L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", { maxZoom: 19, attribution: "© OpenStreetMap contributors" }),
};
let base = null;
function setLayer(v) {
  if (base) map.removeLayer(base);
  base = LAYERS[v]().addTo(map).bringToBack();
  store.set("layer", v);
  $("layers").querySelectorAll("button").forEach((b) => b.classList.toggle("on", b.dataset.v === v));
}
$("layers").onclick = (e) => { if (e.target.dataset.v) setLayer(e.target.dataset.v); };
setLayer(LAYERS[store.get("layer")] ? store.get("layer") : "topo");
const outline = L.polygon([], { color: "#f0a63a", weight: 2.5, fillOpacity: .06, interactive: false }).addTo(map);
const spots = L.layerGroup().addTo(map);
let colors = null;

// ------------------------------------------------------------------ marking the area
let mode = null, corners = [], from = null;
function draw(m) {
  mode = mode === m ? null : m;
  corners = []; from = null;
  $("draw-box").setAttribute("aria-pressed", mode === "box");
  $("draw-line").setAttribute("aria-pressed", mode === "line");
  document.querySelector(".area-map-wrap").classList.toggle("drawing", !!mode);
  showDots();
  map.dragging[mode === "box" ? "disable" : "enable"]();
  map.doubleClickZoom[mode ? "disable" : "enable"]();
  landSay();
}
/** What the sidebar says about the land: where to start, how to draw, or what is picked. It only shows what fits that step. */
function landSay() {
  const on = !!S.ring && !mode;
  $("setup").classList.toggle("has-land", on);
  $("unpick").hidden = !on;
  $("land-title").textContent = mode ? "Mark your area" : !on ? "Where to?" : S.park ? S.park.name : S.spot?.label || "Your area";
  $("draw-hint").textContent = mode === "box" ? "Press on one corner, drag to the opposite corner and let go. Esc stops."
    : mode === "line" ? "Click each corner of the area. Double-click the last one to finish. Esc stops."
      : S.park ? S.park.say || S.park.id : S.spot ? `${S.spot.miles} miles across. Click the map again to move it.` : on ? "The area you marked." : "Click the map, or search at the top.";
}
function setRing(ring) {
  const turn = home(L.latLngBounds(ring).getCenter().lng);
  setPlace(ring.map((p) => [p.lat, p.lng + turn]), null);
  drew = Date.now();
  if (mode) { draw(mode); setTimeout(() => { if (S.ring && !polling && !mode) landCard(outline.getBounds().getCenter()); }, 60); } else landSay();
  plan();
}
let drew = 0;                                              // when a drawing was finished: letting go of the mouse is no click
$("draw-box").onclick = () => draw("box");
$("draw-line").onclick = () => draw("line");
const square = (a, b) => [L.latLng(a.lat, a.lng), L.latLng(a.lat, b.lng), L.latLng(b.lat, b.lng), L.latLng(b.lat, a.lng)];
const box = map.getContainer();
box.addEventListener("pointerdown", (e) => {
  if (mode !== "box" || e.button || e.target.closest(".leaflet-control")) return;
  e.preventDefault();
  from = map.mouseEventToLatLng(e);
  box.setPointerCapture(e.pointerId);
});
box.addEventListener("pointermove", (e) => { if (mode === "box" && from) outline.setLatLngs(square(from, map.mouseEventToLatLng(e))); });
box.addEventListener("pointerup", (e) => {
  if (mode !== "box" || !from) return;
  const to = map.mouseEventToLatLng(e), a = map.latLngToContainerPoint(from), b = map.latLngToContainerPoint(to);
  if (Math.abs(a.x - b.x) < 5 || Math.abs(a.y - b.y) < 5) { from = null; outline.setLatLngs(S.ring || []); return; }
  setRing(square(from, to));
});
map.on("click", (e) => { if (mode === "line") { corners.push(e.latlng); outline.setLatLngs(corners); } });
map.on("dblclick", () => {
  if (mode !== "line") return;
  const c = corners.filter((p, i) => !i || map.latLngToContainerPoint(p).distanceTo(map.latLngToContainerPoint(corners[i - 1])) > 4);
  if (c.length >= 3) setRing(c);
});
document.addEventListener("keydown", (e) => { if (e.key === "Escape" && mode) { draw(mode); outline.setLatLngs(S.ring || []); } });

// ------------------------------------------------------------------ search: places, parks, summits and coordinates in one box
/** Pasted coordinates, not a park number such as S5-0001. */
const isCoords = (q) => /^[-+\d\s.,;:°º˚'"′″’”()−–NSEW]+$/i.test(q) && /\d.*[\s,;°NSEW].*\d/i.test(q) || /^(geo:|lat|https?:)/i.test(q);
const isNumber = (q) => /^([a-z0-9]{1,2}[- ]?\d{4,5}|[a-z0-9]{1,4}ff-\d{4}|[a-z0-9]{1,4}\/[a-z]{2}-\d{3})$/i.test(q);
let hunt = 0, hunting = null;
function hits(items, say) {
  const row = ({ name, sub, pick }) => { const li = el("li"), b = el("button", "", name); b.type = "button"; b.append(el("small", "", sub)); b.onclick = () => { noHits(); pick(); }; li.append(b); return li; };
  $("hits").hidden = false;
  $("hits").replaceChildren(...items.map(row), ...(say ? [el("li", "say", say)] : []));
}
function noHits() { hunt++; clearTimeout(hunting); $("hits").hidden = true; }
const parkHit = (p) => ({ name: p.name, sub: `${p.kind} ${p.id}${p.where ? `, ${p.where}` : ""}${p.ready ? " · ready-made map" : ""}`, pick: () => pickPark(p) });
const placeHit = (p) => ({ name: p.label.split(",")[0], sub: `Place${p.label.includes(",") ? `, ${p.label.split(",").slice(1, 4).join(",").trim()}` : ""}`, pick: () => goTo(p) });
/** Goes to a park or summit from the search. */
async function pickPark(p) {
  if (polling) { if (p.lat) map.setView([p.lat, p.lon], 12); return; }
  fresh();
  if (p.kind === "SOTA") { map.setView([p.lat, p.lon], 13); peakCard(p); return; }
  await usePark(p.id);
}
/** Shows a place, {lat, lon, label, point: true for coordinates}, with the land around it marked. */
function goTo(p) {
  if (polling) { map.setView([p.lat, p.lon], 12); return; }
  fresh();
  pickLand(L.latLng(p.lat, p.lon), p.point ? p.label : p.label.split(",")[0], true);
}
$("find").onsubmit = async (e) => {
  e.preventDefault();
  const q = $("q").value.trim();
  if (!q) return;
  clearTimeout(hunting);
  const no = ++hunt, code = isNumber(q);
  let parks = [], places = [], wrong = null, left = 2;
  const show = () => { if (no === hunt) hits([...places.slice(0, 1).map(placeHit), ...parks.map(parkHit)], left ? "Searching…" : parks.length + places.length ? "" : wrong?.message || "Nothing by that name. Try a town, a park number or GPS coordinates."); };
  show();
  await Promise.all([
    code || isCoords(q) ? 0 : api("/api/parks?q=" + encodeURIComponent(q)).then((r) => { parks = r; }, () => { /* the places are still worth showing */ }).then(() => { left--; show(); }),
    code ? api("/api/parks?q=" + encodeURIComponent(q)).then((r) => { parks = r; }, (x) => { wrong = x; }) : api("/api/find?q=" + encodeURIComponent(q)).then((r) => { places = [r]; }, (x) => { wrong = /^Address lookup failed/.test(x.message) ? new Error("Towns and addresses can't be looked up right now. A park, a summit or GPS coordinates still work.") : x; }).then(() => { left--; show(); }),
  ]);
  left = 0;
  if (no !== hunt) return;
  if (parks.length + places.length === 1) { noHits(); parks[0] ? parkHit(parks[0]).pick() : placeHit(places[0]).pick(); } else show();
};
$("q").oninput = () => {                                   // parks and summits are on this computer, so they can be listed while typing
  noHits();
  const q = $("q").value.trim(), no = hunt;
  if (q.length < 3 || isCoords(q)) return;
  hunting = setTimeout(async () => { try { const r = await api("/api/parks?q=" + encodeURIComponent(q)); if (no === hunt && r.length) hits(r.map(parkHit), "Press Enter to look for towns and addresses too."); } catch { /* Enter says what is wrong */ } }, 250);
};
$("find").addEventListener("keydown", (e) => {
  if (e.key === "Escape") { noHits(); return; }
  if (e.key !== "ArrowDown" && e.key !== "ArrowUp" || $("hits").hidden) return;
  const all = [$("q"), ...$("hits").querySelectorAll("button")], i = all.indexOf(document.activeElement) + (e.key === "ArrowDown" ? 1 : -1);
  if (all[i]) { e.preventDefault(); all[i].focus(); }
});
document.addEventListener("pointerdown", (e) => { if (!e.target.closest("#find")) noHits(); });

// ------------------------------------------------------------------ picking land on the map, and the popups that offer what to make of it
const inLand = (lat, lon) => { const R = typeof S.ring?.[0]?.[0] === "number" ? [S.ring] : S.ring || []; return R.reduce((odd, q) => q.reduce((o, [a, b], i) => { const [c, d] = q[(i || q.length) - 1]; return (a > lat) !== (c > lat) && lon < (d - b) * (lat - a) / (c - a) + b ? !o : o; }, odd), false); };
/** A square of land around a place. */
const around = (at, miles) => { const y = miles * 1.609344 / 2 / 111.32, x = y / Math.cos(at.lat * Math.PI / 180); return square(L.latLng(at.lat - y, at.lng - x), L.latLng(at.lat + y, at.lng + x)).map((p) => [p.lat, p.lng]); };
const card = (at, e, more = {}) => L.popup({ minWidth: 270, maxWidth: 300, className: "pick-pop", autoPanPadding: [30, 30], ...more }).setLatLng(at).setContent(e).openOn(map);
/** A big button for a popup: what it does, and under it how long that takes. */
function doIt(text, sub, go, main) { const b = el("button", "btn wide go" + (main ? " primary" : "")); b.append(el("span", "", text), el("small", "", sub)); b.onclick = go; return b; }
/** Starts making a map of the picked land. Anything wrong shows in `e`, the popup. */
async function start(make, e) {
  const say = (t) => { if (!e) return fail(t ? new Error(t) : null); let p = e.querySelector(".error"); if (!p) e.append(p = el("p", "error")); p.textContent = t; };
  if (S.make !== make) { S.make = make; showMake(); }
  keep(); say("");
  e?.querySelectorAll("button").forEach((b) => { b.disabled = true; });
  $("go").disabled = true;
  try { const { id } = await api("/api/area", request()); map.closePopup(); clear(); plain(make === "map"); follow(id); } catch (x) {
    say(x instanceof TypeError ? "The app isn't answering. Is it still running?" : x.message);
    e?.querySelectorAll("button").forEach((b) => { b.disabled = false; }); $("go").disabled = false;
  }
}
/** "20m, 30 ft", and how closely it looks if that isn't the usual. */
const short = () => `${S.band}, ${S.h}\u00a0ft${S.detail === "normal" ? "" : `, ${{ quick: "Quick", fine: "Fine", ultra: "Ultra fine" }[S.detail]}`}`;
/** A row of sizes, `on` the chosen one. pick(its value) */
function sizeRow(all, on, pick) {
  const row = el("div", "part-sizes");
  row.style.gridTemplateColumns = `repeat(${all.length}, 1fr)`;
  for (const [v, text, title] of all) { const b = el("button", "btn small" + (v === on ? " on" : ""), text); b.title = title; b.setAttribute("aria-pressed", v === on); b.onclick = () => pick(v); row.append(b); }
  return row;
}
const MILES = [2, 5, 10].map((m) => [m, `${m} miles`, `${m} miles across`]);
/** Marks the land around a place that was clicked or searched for. */
function pickLand(at, label, move) {
  setPlace(around(at, S.miles), null);
  S.spot = { lat: at.lat, lng: at.lng, miles: S.miles, label };
  landSay(); plan();
  if (move || map.getZoom() < 9) map.fitBounds(outline.getBounds(), { padding: [90, 90], maxZoom: 12, animate: false });
  landCard(at);
}
/** The popup for the picked land. */
function landCard(at) {
  const e = el("div", "hud pick"), spot = S.spot;
  e.append(el("h3", "", S.park?.name || spot?.label || (spot ? "This land" : "Your area")));
  if (spot) {
    if (!/^[-\d., ]+$/.test(spot.label || "")) e.append(el("div", "hud-at", `${spot.lat.toFixed(5)}, ${spot.lng.toFixed(5)}`));
    e.append(sizeRow(MILES, spot.miles, (m) => { S.miles = m; keep(); map.closePopup(); pickLand(L.latLng(spot.lat, spot.lng), spot.label, !map.getBounds().contains(L.latLngBounds(around(spot, m)))); }));
  } else if (S.park) e.append(el("div", "hud-at", S.park.id));
  const best = doIt("Find the best radio spots", "…", () => start("full", e), true);
  e.append(best, doIt("Just the 3D map", "Ready in seconds", () => start("map", e)));
  const foot = el("div", "spot-links"), set = el("button", "", "Settings");
  set.onclick = () => { map.closePopup(); settings(); };
  if (spot) { const one = el("a", "", "Check this one spot"); one.href = "/#" + new URLSearchParams({ lat: spot.lat.toFixed(5), lon: spot.lng.toFixed(5) }); one.target = "one-spot"; foot.append(one); }
  foot.append(set); e.append(foot);
  const p = card(at, e), sub = best.querySelector("small");
  if (S.regions.length) api("/api/area/check", { ...request("full") }).then((q) => { sub.textContent = `${rangeText(q.seconds)} · ${short()}`; }, (x) => { best.disabled = true; sub.textContent = x instanceof TypeError ? "The app isn't answering." : x.message; }).then(() => p.isOpen() && p.update());
  else { best.disabled = true; sub.textContent = "Pick a part of the world in the settings."; }
  if (spot && $("dots").checked && dots?.length) api(`/api/ready/at?lat=${at.lat}&lon=${at.lng}`).then(({ id }) => {      // inside a park that has a map already: say so
    const d = id && p.isOpen() && dots.find((q) => q[0] === id);
    if (d) { best.before(doIt(`Open ${d[3]}`, "This is in a park with a ready-made map", () => { map.closePopup(); readyCard(d); })); p.update(); }
  }, () => { /* the land itself still works */ });
}
/** The popup for a summit: p as /api/summits lists it. Its activation zone alone, or the land around it like anywhere else. */
function peakCard(p) {
  const e = el("div", "hud pick"), at = { lat: p.lat, lng: p.lon }, wide = S.peakMiles, sub = "Working out how long…";
  const mark = () => { if (wide) { setPlace(around(at, wide), null); S.spot = { ...at, miles: wide, label: p.name }; } else setPlace([], { id: p.id, name: p.name }); };
  const run = (make) => () => { mark(); if (!wide && rings) outline.setLatLngs(rings); start(make, e); };
  let rings = null;                                        // its activation zone, once that is worked out
  mark(); landSay(); if (wide) plan();
  if (wide && !map.getBounds().contains(outline.getBounds())) map.fitBounds(outline.getBounds(), { padding: [90, 90], maxZoom: 13, animate: false });
  const zone = el("div", "zone-wait"), best = doIt(wide ? "Find the best radio spots" : "Find the best spot on top", sub, run(wide ? "full" : "sota"), true), time = best.querySelector("small");
  e.append(el("h3", "", p.name), el("div", "hud-at", `${p.id} · ${Math.round(p.high_m * 3.28084).toLocaleString()} ft${p.stats ? ` · ${p.stats.points} ${p.stats.points === 1 ? "point" : "points"}` : ""}`),
    sizeRow([[0, "Zone", "Only its activation zone is scored"], ...MILES.map(([m, , title]) => [m, `${m} mi`, title])], wide, (m) => { S.peakMiles = m; keep(); map.closePopup(); peakCard(p); }),
    zone, best, doIt("Just the 3D map", "Ready in seconds", run("map")), sotaPart(p));
  const set = el("button", "", "Settings");
  set.onclick = async () => { map.closePopup(); S.make = wide ? "full" : "sota"; showMake(); if (wide) { mark(); landSay(); plan(); } else await usePark(p.id, true); settings(); };
  e.querySelector(".sota-links").append(set);
  const pop = card([p.lat, p.lon], e);
  let shut = false;
  pop.on("remove", () => { shut = true; if (!wide && S.park?.id === p.id && !S.ring && !polling) { S.park = null; outline.setLatLngs([]); } });
  const ask = wide ? request("full") : { ...request("sota"), park: p.id };
  /** The outline of its activation zone, on the map as soon as it's known. */
  const find = async () => {
    zone.replaceChildren(el("div", "bar", ""), el("small", "", "Getting the elevation for its activation zone…")); zone.firstChild.append(el("i", "busy"));
    try {
      const z = await api("/api/park/" + encodeURIComponent(p.id));
      if (shut) return;
      rings = z.rings; outline.setLatLngs(rings);
      const b = outline.getBounds();
      if (map.getZoom() < 13 || !map.getBounds().contains(b)) map.fitBounds(b, { paddingTopLeft: [60, Math.min(500, map.getSize().y * .58)], paddingBottomRight: [60, 40], maxZoom: 15, animate: false });      // the card goes above it
      zone.replaceChildren(el("small", "", `The outline is its activation zone, about ${z.km2 ? sizeText(z.km2) : "25 m (82 ft) down from the top"}. It's an estimate.`));
      return true;
    } catch (x) {
      if (shut) return;
      const b = el("button", "btn small", "Try again"); b.onclick = (ev) => { ev.stopPropagation(); find().then((ok) => ok && check()); pop.update(); };      // it is gone from the card before the click reaches the map
      zone.replaceChildren(el("p", "error", x instanceof TypeError ? "The app isn't answering. Is it still running?" : x.message), b);
      best.disabled = true; time.textContent = "Needs the elevation first";
    } finally { if (!shut) pop.update(); }
  };
  const check = () => {
    best.disabled = false; time.textContent = sub;
    if (S.regions.length) api("/api/area/check", ask).then((q) => { time.textContent = `${wide ? "" : "In its activation zone · "}${rangeText(q.seconds)} · ${short()}`; }, (x) => { best.disabled = true; time.textContent = x instanceof TypeError ? "The app isn't answering." : x.message; }).then(() => pop.isOpen() && pop.update());
    else { best.disabled = true; time.textContent = "Pick a part of the world in the settings."; }
  };
  if (wide) check(); else find().then((ok) => ok && check());
}
let turning = null;                                        // the small 3D map in the open popup
/** The popup for a park with a ready-made map, with a small 3D map of it that turns. */
async function readyCard([id, lat, lon, name]) {
  const e = el("div", "hud pick"), pic = el("button", "mini"), wait = el("span", "", "Loading the 3D map…"), open = () => openReady(id, e);
  pic.type = "button"; pic.setAttribute("aria-label", `Open ${name} in 3D`); pic.append(wait);
  pic.onclick = () => { if (!turning?.dragged()) open(); };
  const foot = el("div", "spot-links"), own = el("button", "", "Make my own, with my settings");
  own.onclick = () => { map.closePopup(); usePark(id, true).then(settings); };
  foot.append(own);
  e.append(el("h3", "", name), el("div", "hud-at", id), pic, doIt("Open 3D map", "Ready-made · 20m, dipole at 30 ft", open, true), foot);
  const p = card([lat, lon], e);
  let m = null;
  p.on("remove", () => { m?.free(); if (turning === m) turning = null; m = null; });
  try {
    const [d, q] = await Promise.all([api(`/api/ready/${id}/preview`), import("/static/mini3d.js?v=1")]);
    if (!p.isOpen()) return;
    turning = m = q.mini(pic, matchMedia("(prefers-reduced-motion: reduce)").matches);
    if (await m.show(d, color)) wait.remove();
  } catch (x) { console.error(x); if (p.isOpen()) { m?.free(); m = null; pic.classList.add("none"); wait.textContent = "No preview right now"; } }
}
async function openReady(id, e) {
  const say = (t) => { let p = e?.querySelector(".error"); if (!e) return fail(t ? new Error(t) : null); if (!p) e.append(p = el("p", "error")); p.textContent = t; };
  say("");
  e?.querySelectorAll("button").forEach((b) => { b.disabled = true; });
  try { const r = await api("/api/ready/" + id, {}); map.closePopup(); clear(); plain(false); follow(r.id); } catch (x) { say(x instanceof TypeError ? "The app isn't answering. Is it still running?" : x.message); }
  e?.querySelectorAll("button").forEach((b) => { b.disabled = false; });
}
let clicking = null;
/** The park's dot or summit's triangle that a click just missed, as what opens it, or null. */
function nearly(at) {
  const c = map.latLngToContainerPoint(at); let best = null, far = map.getZoom() < 10 ? 12 : 28;      // zoomed out they are close together
  const look = (lat, lon, open) => { const d = map.latLngToContainerPoint([lat, lon]).distanceTo(c); if (d < far) { far = d; best = open; } };
  for (const d of dotsShown) look(d[1], d[2], () => readyCard(d));
  for (const p of peaksShown) look(p.lat, p.lon, () => peakCard(p));
  return best;
}
map.on("click", (e) => {
  if ($("setup").hidden || mode || polling || Date.now() - drew < 400) return;
  clearTimeout(clicking);
  clicking = setTimeout(() => { if (mode || $("setup").hidden) return; const hit = nearly(e.latlng); if (hit) hit(); else if (S.ring && !S.spot && inLand(e.latlng.lat, e.latlng.lng)) landCard(e.latlng); else pickLand(e.latlng); }, 230);      // a double click zooms in
});
map.on("dblclick", () => clearTimeout(clicking));
let peak = null;                                           // the marker on a summit
/** Marks a park by its outline or a rough circle, or a summit by its activation zone. */
async function usePark(id, quiet) {
  fail(); $("draw-hint").textContent = "Looking it up…";
  try {
    const p = await api("/api/park/" + encodeURIComponent(id));
    if (mode) draw(mode);
    const say = { zone: S.make !== "full" ? `${p.id}, with the land around it.` : `${p.id}. The outline is the activation zone: up to 25 m (82 ft) below the top. It's an estimate${p.bare ? "" : " that may count trees"}, so check your height there.`,
      rough: `${p.id}. There's no outline for it, so this is 1 mile around its listed place. Draw your own if you know better.` }[p.shape];
    setPlace(p.around && S.make !== "full" ? p.around : p.rings, { id: p.id, name: p.name, say, wide: S.make !== "full" });
    if (p.top) peak = L.marker(p.top, { icon: L.divIcon({ className: "", html: '<div class="peak">▲</div>', iconSize: [22, 22] }), title: `${p.name}, ${Math.round(p.high_m * 3.28084).toLocaleString()} ft`, interactive: false }).addTo(map);
    const b = outline.getBounds();
    map.fitBounds(b, { padding: [30, 30], maxZoom: 17, animate: false });
    landSay(); plan();
    $("ready").hidden = !p.ready;
    if (quiet) return;
    const dot = p.ready && dots?.find((d) => d[0] === p.id);
    if (dot) readyCard(dot); else landCard(b.getCenter());
  } catch (e) { landSay(); fail(e); }
}
// ------------------------------------------------------------------ parks with a ready-made map (terrain_lab/ready.py), as dots to click
let dotsShown = [], peaksShown = [];                       // the single parks and the summits on the map now
let dots = null, dotted = null;                            // all of them, and the layer with those in view
const PARKS = 9;                                           // the zoom level where they appear: farther out there are thousands
function showDots() {
  dotted ??= L.layerGroup().addTo(map);
  dotted.clearLayers(); dotsShown = [];
  const z = map.getZoom(), on = $("dots").checked;
  $("dots-say").textContent = dots?.length && on && z < PARKS ? "Zoom in to see the parks." : "";
  $("on-map").hidden = $("setup").hidden || !!mode; $("map-dots").hidden = !dots?.length;
  $("map-dots").setAttribute("aria-pressed", on); $("map-peaks").setAttribute("aria-pressed", $("peaks").checked);
  if (!dots || !on || z < PARKS || $("setup").hidden || mode) return;
  const b = map.getBounds().pad(.1);
  for (const d of dots) if (b.contains([d[1], d[2]])) {
    dotsShown.push(d);
    L.circleMarker([d[1], d[2]], { renderer: dotsOn, radius: z < 10 ? 4 : 7, color: "#0b1219", weight: z < 10 ? 1 : 1.5, fillColor: "#5ec8d8", fillOpacity: .95, bubblingMouseEvents: false }).on("click", () => readyCard(d)).bindTooltip(d[3]).addTo(dotted);
  }
}
/** The two buttons on the map itself, which stay when the sidebar is folded away. They work the sidebar's boxes. */
const onMap = L.control({ position: "topleft" });
onMap.onAdd = () => {
  const e = el("div", "on-map"); e.id = "on-map";
  for (const [id, sign, name, what] of [["dots", "●", "Parks", "parks with a ready-made map"], ["peaks", "▲", "SOTA", "SOTA summits"]]) {
    const b = el("button", id); b.id = "map-" + id; b.type = "button"; b.title = `Show or hide ${what}`; b.append(el("i", "", sign), name);
    b.onclick = () => $(id).click(); e.append(b);
  }
  L.DomEvent.disableClickPropagation(e); return e;
};
onMap.addTo(map);
// ------------------------------------------------------------------ SOTA summits on the map before there is an area, to see where to draw
const FROM = 9, NAMED = 12;                                // zoom levels: where the summits appear, and where their names do
map.createPane("peaks").style.zIndex = 620;
let peaks = null, peakNo = 0;
async function showPeaks() {
  const no = ++peakNo, z = map.getZoom(), say = (t) => { $("peaks-say").textContent = t; };
  if ($("setup").hidden || !$("peaks").checked || z < FROM) { peaks?.clearLayers(); peaksShown = []; say($("peaks").checked && z < FROM ? "Zoom in to see the summits." : ""); return; }
  const b = map.getBounds().pad(.1), slow = setTimeout(() => { if (no === peakNo) say("Getting SOTA's list. The first time takes longer…"); }, 600);
  try {
    const r = await api("/api/summits?" + new URLSearchParams({ w: Math.max(-180, b.getWest()), s: Math.max(-90, b.getSouth()), e: Math.min(180, b.getEast()), n: Math.min(90, b.getNorth()) }));
    if (no !== peakNo) return;
    (peaks ??= L.layerGroup().addTo(map)).clearLayers();
    const put = () => {
      peaks.clearLayers();
      const shy = $("no-private").checked;
      $("land-key").hidden = !r.summits.some((p) => p.land);
      peaksShown = r.summits.filter((p) => !(shy && p.land?.access === "private"));
      for (const p of peaksShown) {
        const m = L.marker([p.lat, p.lon], { pane: "peaks", icon: L.divIcon({ className: "", html: `<div class="peak small ${p.land?.access || ""}">▲</div>`, iconSize: [20, 20] }) }).on("click", () => peakCard(p)).addTo(peaks);
        m.bindTooltip(`${p.name}, ${Math.round(p.high_m * 3.28084).toLocaleString()} ft${p.stats ? `, ${p.stats.points} ${p.stats.points === 1 ? "point" : "points"}` : ""}${p.land ? `, ${LAND[p.land.access].toLowerCase()}` : ""}`, { pane: "peaks", direction: "bottom", offset: [0, 8], permanent: z >= NAMED && peaksShown.length <= 40, className: "peak-name" });
      }
    };
    put();
    const ask = r.summits.filter((p) => !p.land && /^(W\d|K[HLP]\d)/.test(p.id));
    if (ask.length) landOf(ask).then(() => { if (no === peakNo) put(); });
    say(r.count > r.summits.length ? `The ${r.summits.length} highest of ${r.count.toLocaleString()} here. Zoom in for the rest.` : r.count ? "" : "None in view.");
  } catch (e) { if (no === peakNo) say(e instanceof TypeError ? "" : e.message); }
  clearTimeout(slow);
}
// Who owns the land a summit is on, from the USGS map of public land (terrain_lab/land.py). Only in the US.
const LAND = { public: "Public land", limited: "Limited access", private: "Probably private" };
/** Fills in .land of these summits, where it can be found out. */
const landOf = (list) => api(`/api/land?ids=${encodeURIComponent(list.map((p) => p.id).join())}`).then((r) => { for (const p of list) p.land = r.land[p.id] || p.land; }, (e) => console.error(e));
/** One line about it for a summit's card. */
function landLine(p) {
  const e = el("div", "land-line"); e.hidden = true;
  e.title = "From the USGS map of public land (PAD-US). It has gaps, and you may have to cross private land to get there.";
  const say = () => {
    if (!p.land) return;
    const { access, name } = p.land; e.hidden = false; e.className = "land-line " + access;
    e.replaceChildren(el("b", "", LAND[access]), document.createTextNode(access === "private" ? ". Ask the owner first." : `: ${name}${access === "limited" ? ". Check the rules first." : ""}`));
    if (access === "private" && p.within?.length) e.append(` But public land reaches into its activation zone: ${p.within.slice(0, 2).join(", ")}.`);
  };
  const more = () => { say(); if (p.land?.access === "private" && !p.within) api(`/api/land?zone=true&ids=${encodeURIComponent(p.id)}`).then((r) => { p.within = r.within; say(); }, () => { /* the line stands without it */ }); };
  if (p.land) more(); else if (/^(W\d|K[HLP]\d)/.test(p.id)) landOf([p]).then(more);
  return e;
}
$("no-private").checked = !!store.get("no-private");
$("no-private").onchange = () => { store.set("no-private", $("no-private").checked); showPeaks(); };
$("peaks").checked = store.get("peaks") !== false;
$("peaks").onchange = () => { store.set("peaks", $("peaks").checked); showPeaks(); showDots(); };
map.on("moveend", showPeaks);
const dotsOn = L.canvas({ tolerance: 4 });
$("dots").checked = store.get("dots") !== false;
$("dots").onchange = () => { store.set("dots", $("dots").checked); showDots(); };
map.on("moveend", showDots);
api("/api/ready").then((r) => { dots = r; $("dots-row").hidden = !r.length; showDots(); }).catch(() => {});
$("open-ready").onclick = () => openReady(S.park.id);
/** The area to analyze: rings, with the park or summit they belong to, or null for a drawn one. */
function setPlace(rings, park) {
  S.ring = rings.length ? rings : null; S.park = park; S.spot = null;
  $("ready").hidden = true;
  if (peak) { map.removeLayer(peak); peak = null; }
  outline.setLatLngs(rings);
}
const alertLine = (t) => { $("res-sub").textContent = t; };

const marked = (d) => { S.ring = d.ring; S.spot = null; S.park = d.park ? { id: d.park, name: d.name.replace(d.park, "").trim() || d.park } : null; landSay(); };

// ------------------------------------------------------------------ settings
const request = (make = S.make) => (make === "map" ? { ...(S.park ? { park: S.park.id } : { ring: S.ring }), mode: "map" } : { ...(S.park ? { park: S.park.id } : { ring: S.ring }), mode: make, band: S.band, height_ft: S.h, regions: S.regions, detail: S.detail });
const keep = () => store.set("setup", { band: S.band, h: S.h, regions: S.regions, detail: S.detail, make: S.make, miles: S.miles, peakMiles: S.peakMiles });
/** The settings in one line, and the sidebar's choice and button. */
function showMake() {
  const world = ["EU", "JA", "SA", "AF", "OC", "AS"], R = S.regions, where = world.every((k) => R.includes(k)) ? "the whole world" : R.length > 2 ? `${R.length} parts of the world` : R.map((k) => NAMES[k]).join(" and ") || "nowhere yet";
  $("set-say").textContent = `${S.band}, dipole at ${S.h} ft, toward ${where}, ${$("detail").querySelector(".on")?.firstChild.textContent.toLowerCase() || S.detail} detail`;
  $("modes").querySelectorAll("input").forEach((i) => { i.checked = i.value === S.make; });
  $("scoring").hidden = S.make === "map";
  $("go").firstChild.textContent = MODES.find((x) => x.id === S.make).go;
}
/** Opens the settings in the sidebar. */
function settings() {
  if (document.querySelector(".area-body").classList.contains("folded")) $("fold").onclick();
  if (S.make === "map") setMake("full");
  $("scoring").open = true; $("scoring").scrollIntoView({ block: "nearest" });
}
function setMake(id) {
  S.make = id;
  showMake();
  if (S.park && /\//.test(S.park.id) && S.park.wide !== (id !== "full")) { usePark(S.park.id, true); return; }      // a summit is its zone alone, or the land around it
  plan();
}
$("modes").replaceChildren(...MODES.map((m) => {
  const l = el("label"), i = el("input"), t = el("span");
  Object.assign(i, { type: "radio", name: "make", value: m.id });
  i.onchange = () => setMake(m.id);
  t.append(el("b", "", m.name), el("small", "", m.text));
  l.append(i, t); return l;
}));
let planning = null, planNo = 0;
function plan() {
  keep(); showMake();
  clearTimeout(planning);
  const no = ++planNo;
  $("go").disabled = true;
  if (!S.ring) { times(null); $("plan").textContent = ""; return; }
  if (S.make === "sota") $("plan").textContent = "Looking up the summits. The first time takes longer, to get the list…";
  planning = setTimeout(async () => {
    try {
      if (S.make !== "map" && !S.regions.length) throw new Error("Pick at least one part of the world.");
      if (S.make !== "map" && !(S.h >= 6 && S.h <= 200)) throw new Error("The height has to be between 6 and 200 ft.");
      const p = await api("/api/area/check", request());
      if (no !== planNo) return;
      if (p.mode === "map") { times(null); $("plan").textContent = `${sizeText(p.km2)}.`; $("go").lastChild.textContent = "Ready in seconds"; fail(); $("go").disabled = false; return; }
      times(p);
      if (p.mode === "sota") $("plan").textContent = `${sizeText(p.km2)}, ${p.summits === 1 ? "1 summit" : `${p.summits} summits`}` + (p.summits > p.scored ? `. It scores the ${p.scored} highest.` : "");
      else $("plan").textContent = `${sizeText(p.km2)}, ${p.points.toLocaleString()} spots` + (p.finer === false ? ". There is no finer land map here, so Fine may be enough." : "");
      $("regions").querySelectorAll("button").forEach((x) => { const no = p.skip.includes(x.dataset.v); x.classList.toggle("none", no); x.title = no ? x.dataset.v === "POP" ? "Only on 20 m, from North America" : "No signal data toward here from this area, so it's left out" : ""; });
      fail();
      $("go").disabled = false;
    } catch (e) { if (no === planNo) { fail(e); times(null); $("plan").textContent = ""; } }
  }, 200);
}
/** The time under each choice, and a warning when the picked one is long. */
function times(p) {
  $("detail").querySelectorAll("button").forEach((b) => {
    b.querySelector("small")?.remove();
    if (p) b.append(el("small", "", rangeText(p.times[b.dataset.v].seconds)));
  });
  $("go").lastChild.textContent = p ? `About ${rangeText(p.seconds)}` : "";
  const long = p && p.seconds[1] >= 900;
  $("long").hidden = !long;
  if (long) $("long").textContent = `Up to ${timeText(p.seconds[1])}. Keep the app open and the computer awake.`;
}
function chooser(id, get, set) {
  const show = () => $(id).querySelectorAll("button").forEach((b) => b.classList.toggle("on", b.dataset.v === get()));
  $(id).onclick = (e) => { const b = e.target.closest("button"); if (b) { set(b.dataset.v); show(); plan(); } };
  show();
}
chooser("detail", () => S.detail, (v) => { S.detail = v; });
for (const [k, n] of REGIONS) {
  const b = el("button", "", n);
  b.type = "button"; b.dataset.v = k;
  if (k === "POP") b.title = "54 US metro areas, each counted by its people. 20 m only. Takes longer.";
  const show = () => { b.classList.toggle("on", S.regions.includes(k)); b.setAttribute("aria-pressed", S.regions.includes(k)); };
  b.onclick = () => { S.regions = S.regions.includes(k) ? S.regions.filter((r) => r !== k) : [...S.regions, k]; show(); plan(); };
  show();
  $("regions").append(b);
}
$("height").value = S.h;
$("height").oninput = () => { S.h = Number($("height").value); plan(); };
setMake(S.make);
$("band").onchange = () => { S.band = $("band").value; plan(); };

// ------------------------------------------------------------------ colors
// the same colors as POTA Terrain (mix in its index.html): change both together
const RAMP = [[-12, 194, 47, 78], [-6, 138, 90, 120], [0, 92, 116, 136], [2, 94, 200, 216], [4.5, 240, 208, 96], [7, 255, 138, 58]];
function color(v) {
  const x = Math.max(-12, Math.min(7, v)), i = Math.min(4, Math.max(0, RAMP.findIndex((r) => r[0] >= x) - 1)), a = RAMP[i], b = RAMP[i + 1], t = (x - a[0]) / (b[0] - a[0]);
  return [1, 2, 3].map((k) => Math.round(a[k] + (b[k] - a[k]) * t));
}
/** The scores inside each activation zone, a small picture each. */
const patches = L.layerGroup();
let soft = null;                                           // soft.js
import("/static/soft.js?v=1").then((m) => { soft = m; if (current) paintZones(current); }, () => { /* square, then */ });
function paintZones(d) {
  patches.clearLayers();
  if (!d.zones) return;
  patches.addTo(map);
  for (const q of zoneCells(d)) {
    const { bounds: [w, s, e, n], nx, ny, cells, rings } = q;
    if (soft && rings && d.status !== "running") {
      const p = soft.zone(q, color, 215), [W, S, E, N] = p.bounds;
      L.imageOverlay(p.canvas.toDataURL(), [[S, W], [N, E]], { interactive: false, opacity: land ? 1 : 0 }).addTo(patches);
      continue;
    }
    const c = document.createElement("canvas"), g = c.getContext("2d");
    c.width = nx; c.height = ny;
    const im = g.createImageData(nx, ny);
    cells.forEach((v, i) => { if (v !== null) im.data.set([...color(v / 10), 215], i * 4); });
    g.putImageData(im, 0, 0);
    L.imageOverlay(c.toDataURL(), [[s, w], [n, e]], { interactive: false, className: d.status === "running" ? "cells" : "", opacity: land || d.status === "running" ? 1 : 0 }).addTo(patches);
  }
  $("key").hidden = false;
}
/** Every zone's grid with its scores toward the chosen target. */
const zoneCells = (d) => d.zones.filter((z) => z.cells).map((z) => ({ bounds: z.bounds, nx: z.nx, ny: z.ny, rings: z.rings, cells: (to && z.each?.[to]) || z.cells }));
function paint(d) {
  paintZones(d);
  if (!d.cells) return;
  const { nx, ny, cells } = d, c = document.createElement("canvas"), over = d.status !== "running" && patch;
  c.width = nx; c.height = ny;
  const g = c.getContext("2d"), im = g.createImageData(nx, ny), running = d.status === "running";
  for (let i = 0; i < cells.length; i++) {
    let v = cells[i], a = 190;
    if (v === null && running) {                          // not reached yet: show the nearest finished point of a coarser pass
      const y = Math.floor(i / nx), x = i % nx;
      for (const s of [2, 4, 8]) { const w = cells[(y - y % s) * nx + (x - x % s)]; if (w !== null) { v = w; a = 120; break; } }
    }
    if (v === null) continue;
    const [r, gg, b] = color(v / 10);
    im.data.set([r, gg, b, a], i * 4);
  }
  g.putImageData(im, 0, 0);
  const [w, s, e, n] = d.bounds, at = [[s, w], [n, e]];
  let out = c;
  if (over) {                                              // cut out what the finer scores lie over, in a bigger picture so that the cut is clean
    const k = Math.max(1, Math.min(8, Math.floor(4096 / Math.max(nx, ny)))), q = document.createElement("canvas").getContext("2d");
    out = q.canvas; out.width = nx * k; out.height = ny * k;
    q.drawImage(c, 0, 0, out.width, out.height);
    const [a, b, a1, b1] = [(over.bounds[0] - w) / (e - w) * out.width, (n - over.bounds[3]) / (n - s) * out.height, (over.bounds[2] - w) / (e - w) * out.width, (n - over.bounds[1]) / (n - s) * out.height].map(Math.round);
    q.clearRect(a + 1, b + 1, a1 - a - 2, b1 - b - 2);       // a hair smaller, so that no gap shows
  }
  if (colors) colors.setUrl(out.toDataURL()); else colors = L.imageOverlay(out.toDataURL(), at, { interactive: false }).addTo(map);
  colors.getElement()?.classList.toggle("cells", running);
  colors.setOpacity(land || running ? 1 : 0);              // the progress always shows
  $("key").hidden = false;
}
function clear() {
  if (colors) { map.removeLayer(colors); colors = null; }
  sharpenOff();
  spots.clearLayers(); patches.clearLayers();
  $("key").hidden = true;
}

// ------------------------------------------------------------------ finer scores where you zoom in (sharp.js)
let sharp = null, patch = null, finest = null, sharpNo = 0;      // sharp.js at work on this area, the finer scores in view, and their layer on the flat map
function sharpenOff() {
  sharpNo++; sharp?.rest(); sharp = patch = null;
  if (finest) { map.removeLayer(finest); finest = null; }
  $("sharp-row").hidden = $("sharp-say").hidden = true;
}
const feet = (m) => `${Math.round(m * .328084) * 10} ft`;
function sharpSay(q) {
  $("sharp-say").hidden = false;
  $("sharp-say").textContent = !q ? "Zoom in to sharpen the colors." : q.error ? q.error : q.share < 1 ? `${q.first ? "Quick pass first" : "Sharpening"}, every ${feet(q.step)}: ${Math.floor(q.share * 100)}%` : `Sharp here: a score every ${feet(q.step)}.`;
}
/** Another look at what is in view, on the 3D map if that is open. */
function sharpLook() {
  if (!sharp) return;
  if (view3d) { view3d.looked(); return; }
  if (!$("view3d").hidden) return;
  const b = map.getBounds(), c = map.getCenter();
  sharp.look([b.getWest(), b.getSouth(), b.getEast(), b.getNorth()], [c.lng, c.lat]);
}
async function sharpenOn(d) {
  sharpenOff();
  const no = sharpNo, m = await import("/static/sharp.js?v=5");
  if (no !== sharpNo || d !== current || !m.possible(d)) return;
  $("sharp-row").hidden = false;
  if (!$("sharpen").checked) return;
  sharp = m.sharpen(d, {
    ask: (level, tiles, soon = false) => api(`/api/area/${d.id}/sharpen`, { level, tiles, soon }), cells: () => shown || d.cells, say: (q) => { if (no === sharpNo) sharpSay(q); },
    target: () => (to ? d.targets.findIndex((t) => t.id === to) : -1),
    show(p) {
      if (no !== sharpNo) return;
      patch = p;
      if (view3d) { view3d.finer(p); return; }             // the flat map follows when it's back in view
      const c = document.createElement("canvas"), g = c.getContext("2d");
      c.width = p.nx; c.height = p.ny;
      const im = g.createImageData(p.nx, p.ny);
      p.cells.forEach((v, i) => { if (v !== null && v !== undefined) im.data.set([...color(v / 10), 190], i * 4); });
      g.putImageData(im, 0, 0);
      const [w, s, e, n] = p.bounds, old = finest;
      finest = L.imageOverlay(c.toDataURL(), [[s, w], [n, e]], { interactive: false, opacity: land ? 1 : 0 }).addTo(map);
      if (old) map.removeLayer(old);
      paint({ ...d, cells: shown || d.cells });
    },
  });
  sharp.soon();
  sharpLook();
}
map.on("moveend", sharpLook);
$("sharpen").checked = store.get("sharpen") !== false;
$("sharpen").onchange = () => {
  store.set("sharpen", $("sharpen").checked);
  const d = current; if (!d) return;
  if (sharp) api(`/api/area/${d.id}/sharpen`, { level: 2, tiles: [] }).catch(() => {});
  sharpenOff(); view3d?.finer(null); paint({ ...d, cells: shown || d.cells }); sharpenOn(d);
};

// ------------------------------------------------------------------ running
function show(part) { for (const k of ["setup", "run", "result"]) $(k).hidden = k !== part; showDots(); showPeaks(); }
/** Hides what a map without scores has no use for. */
const plain = (on) => { document.body.classList.toggle("plain", on); document.body.classList.remove("tops"); };
$("go").onclick = () => start(S.make);
$("stop").onclick = () => { if (polling) { $("stop").disabled = true; $("run-msg").textContent = "Stopping…"; api(`/api/area/${polling}/stop`, null, "POST").catch(() => {}); } };
const clock = (s) => { s = Math.floor(s); const h = Math.floor(s / 3600), m = Math.floor(s / 60) % 60, two = (v) => String(v).padStart(2, "0"); return (h ? `${h}:${two(m)}` : m) + ":" + two(s % 60); };
const many = (n) => (n >= 1e9 ? `${(n / 1e9).toFixed(1)} billion` : n >= 1e6 ? `${(n / 1e6).toFixed(n < 1e7 ? 1 : 0)} million` : n.toLocaleString());
let began = 0;
setInterval(() => { if (polling && began) $("clock").textContent = clock((Date.now() - began) / 1000); }, 250);
/** The numbers behind a finished area. */
function used(d) {
  $("res-time").textContent = clock(d.seconds);
  $("res-calcs").textContent = many(d.work.strengths);
  const ft = (m) => `${Math.round(m * 3.2808)} ft`, rows = [["Spots scored", d.points.toLocaleString()]];
  if (tops1(d)) rows.push(["Activation zones", d.zones.filter((z) => z.points).length]); else rows.push(["Distance between spots", ft(d.spacing_m)]);
  rows.push(["Directions from each spot", Math.round(d.work.paths / d.points)], ["Land profiles followed", many(d.work.paths)], ["Length of each profile", "2.7 miles"], ["Land heights read", many(d.work.heights)],
    ["Angles in each direction", Math.round(d.work.strengths / d.work.paths)], ["Signal strengths worked out", many(d.work.strengths)]);
  if (d.checked) rows.push(["Best and worst spots checked twice", d.checked]);
  rows.push(["Land map", d.sources.map((s) => s.name).join(", ")]);
  // the 90 m world map is spread over closer points, so only their number is said there
  if (d.ground) {
    rows.push(["Points in the land map", many(d.ground.points)]);
    if (d.sharp !== 0 && !d.sources.some((s) => s.id === "cop90")) rows.push(["Distance between those points", ft(d.ground.apart_m)]);
  }
  rows.push(["Computer cores used", d.cores], ["Calculations a second", many(Math.round(d.work.strengths / d.seconds))]);
  $("used").replaceChildren(...rows.flatMap(([k, v]) => [el("dt", "", k), el("dd", "", v)]));
}
async function follow(id) {
  polling = id; began = 0;
  $("clock").textContent = "0:00"; $("calcs").textContent = "0";
  $("stop").disabled = false;
  show("run");
  let misses = 0, wait = 600;
  while (polling === id) {
    let d;
    try { d = await api("/api/area/" + id); misses = 0; } catch (e) {
      if (++misses > 5) { polling = null; show("setup"); fail(new TypeError()); plan(); return; }
      await new Promise((r) => setTimeout(r, 1500)); continue;
    }
    outline.setLatLngs(d.ring);
    plain(bare(d));
    const step = !d.done && / (\d+) of (\d+)$/.exec(d.message || "");      // parts of the elevation, before the first spot
    $("bar").classList.toggle("busy", !d.done && !step);   // it can't tell how far along it is
    paint(d);
    if (d.status === "running") {
      const part = step ? step[1] / step[2] : d.done / Math.max(1, d.points);
      began = Date.now() - d.seconds * 1000;
      $("calcs").textContent = many(d.work.strengths);
      $("bar").style.width = `${Math.round(part * 100)}%`;
      const left = !step && part > .05 && part < 1 ? ` About ${timeText(d.seconds / part - d.seconds)} left.` : "";
      if (!$("stop").disabled) $("run-msg").textContent = `${d.message}.` + (d.done ? ` ${d.done.toLocaleString()} of ${d.points.toLocaleString()} spots.` : "") + left;
      await new Promise((r) => setTimeout(r, wait));
      wait = d.points > 100000 ? 6000 : d.points > 20000 ? 2500 : 1000;
      continue;
    }
    polling = null;
    if (d.status === "done") { result(d); list(); return; }
    show("setup");
    marked(d);
    fail(d.status === "failed" ? new Error(d.error) : null, d.ready ? () => openReady(d.park) : () => start(S.make));
    plan();
  }
}

// ------------------------------------------------------------------ results
function labLink(d, s, t) {
  const p = new URLSearchParams({ lat: s.lat, lon: s.lon, brg: t.deg, ant: "dipole", band: d.band, h: d.height_ft, region: t.id === "POP" ? "US" : t.id });
  return "/#" + p;
}
/** Comparing two spots: press Compare on one (A, purple), then click another (B, blue), and the bar says right there which is better.
    That one click ends it: the next spots clicked are plain spots again. Try another spot keeps A. The full charts open in HF Terrain Lab, in the same colors. */
let pair = null;                                           // {a, b: {lat, lon, d: its map, s: the spot} or null}
const samePair = (p, q) => !!p && !!q && p.lat === q.lat && p.lon === q.lon, pairPins = L.layerGroup().addTo(map);
const spotUrl = ({ d, s, lat, lon }) => { const t = d.targets?.find((q) => q.id === to) || d.targets?.[0]; return s.each && t ? labLink(d, { lat, lon }, t) : "/#" + new URLSearchParams({ lat, lon }); };
const spotDb = ({ s }) => (s.each && Number.isFinite(score(s)) ? `${sign(score(s))} dB` : "");
const pairUrl = () => `${spotUrl(pair.b)}&a=${pair.a.lat},${pair.a.lon}`;
const pairBadge = (n) => el("b", `ab-pin ab-${n.toLowerCase()}`, n);
/** {diff: how many dB B is ahead of A, toward: where to, or "" for the average, same: the parts of the world both have scores for}. Null if their scores can't be set side by side. */
function pairSays() {
  const { a, b } = pair, ids = (q) => (q.s.each ? q.d.targets.map((t) => t.id).filter((k) => Number.isFinite(q.s.each[k])) : []), A = ids(a), B = ids(b);
  if (!Number.isFinite(a.s.each && score(a.s)) || !Number.isFinite(b.s.each && score(b.s)) || a.d.band !== b.d.band || a.d.height_ft !== b.d.height_ft || !to && A.slice().sort().join() !== B.slice().sort().join()) return null;
  return { diff: score(b.s) - score(a.s), toward: to ? NAMES[to] : "", same: A.filter((k) => B.includes(k)) };
}
/** Who wins, in words. */
function pairWins(v, card) {
  const e = el("span", "pair-wins"), n = Math.abs(v.diff);
  if (n < 1) e.append("About the same", ...(card ? [" as", pairBadge("A")] : [])); else e.append(pairBadge(v.diff > 0 ? "B" : "A"), ` is better by ${n.toFixed(1)} dB`);
  return e;
}
/** Both spots toward each part of the world, the better one lit where it matters. */
function pairTable(same) {
  const t = el("table", "pair-ways"), row = (first, cells) => { const r = el("tr"); r.append(first, ...cells); return r; }, { a, b } = pair;
  t.append(row(el("td"), same.map((k) => el("th", "", SHORT[k] || NAMES[k]))));
  for (const [n, q, other] of [["A", a, b], ["B", b, a]]) { const h = el("th"); h.append(pairBadge(n)); t.append(row(h, same.map((k) => el("td", q.s.each[k] - other.s.each[k] >= 1 ? `win ab-${n.toLowerCase()}` : "", sign(q.s.each[k]))))); }
  return t;
}
function pairDraw() {
  const bar = $("pair"), spots = pair ? [["A", pair.a], ["B", pair.b]].filter((q) => q[1]) : [];
  bar.hidden = !pair; pairPins.clearLayers();
  for (const [n, q] of spots) L.marker([q.lat, q.lon], { interactive: false, zIndexOffset: 1200, icon: L.divIcon({ className: "", html: pairBadge(n).outerHTML, iconSize: [24, 24] }) }).addTo(pairPins);
  const [w, south, e, n3] = current?.bounds || [0, 0, 0, 0];         // the other spot can be on another map
  view3d?.pair(spots.filter(([, q]) => q.lat >= south && q.lat <= n3 && q.lon >= w && q.lon <= e).map(([n, q]) => ({ lat: q.lat, lon: q.lon, kind: `ab ab-${n.toLowerCase()}`, text: `${n}  ${spotDb(q)}`.trim() })));
  document.querySelectorAll(".open-spot").forEach((e) => e.redo?.());
  document.querySelector(".area-map-wrap").classList.toggle("picking", !!pair && !pair.b);
  if (!pair) return;
  const x = el("button", "pair-x", "×"), v = pair.b && pairSays(), out = []; x.type = "button"; x.title = "Stop comparing (Esc)"; x.setAttribute("aria-label", "Stop comparing"); x.onclick = pairStop;
  if (!pair.b) { const e = el("span", "pair-spot"); e.append(pairBadge("A"), el("span", "", spotDb(pair.a) || `${pair.a.lat}, ${pair.a.lon}`)); out.push(e, el("b", "", "Now click the spot to compare it with")); }
  else {
    const way = pair.b.d.targets?.find((t) => t.id === to) || pair.b.d.targets?.[0], row = el("div", "pair-do"), again = el("button", "pair-again", "Try another spot"), full = el("a", "btn small" + (v ? "" : " primary"), v ? `Charts toward ${way.id === "POP" ? "the US" : SHORT[way.id] || way.name}` : "See which is better");
    if (v) {
      row.append(pairWins(v)); out.push(row, el("span", "pair-say", `${v.toward ? `Toward ${v.toward}` : "On average, all directions"}. ${Math.abs(v.diff) < 1 ? "Less than 1 dB is too small to notice." : `Like running ${Math.round(100 * 10 ** (Math.abs(v.diff) / 10)).toLocaleString()} watts instead of 100.`}`));
      if (v.same.length > 1) out.push(pairTable(v.same));
    } else out.push(el("span", "pair-say", "Both spots are picked. HF Terrain Lab works out which is better."), row);
    again.type = "button"; again.title = "Keep A and pick another spot to compare it with"; again.onclick = () => { pair.b = null; pairDraw(); };
    full.href = pairUrl(); full.target = "_blank"; full.title = "Opens both spots in HF Terrain Lab";
    row.append(full, again);
  }
  bar.classList.toggle("done", !!pair.b);
  bar.replaceChildren(...out, x);
}
function pairStop() { pair = null; pairDraw(); }
/** A card is on show: its spot is B, if a second spot is being picked. */
function pairSeen(card) {
  const q = card?.querySelector?.(".open-spot")?.spot;
  if (!q || !pair || pair.b || samePair(q, pair.a)) return;
  pair.b = q; view3d?.unmark(); pairDraw();
}
map.on("popupopen", (e) => pairSeen(e.popup.getElement()));
/** Copy GPS and Google Maps for a place. */
function gpsLinks(s) {
  const to3 = el("div", "spot-links"), maps = el("a", "", "Google Maps"), copy = el("button", "", "Copy GPS"), gps = `${(+s.lat).toFixed(5)}, ${(+s.lon).toFixed(5)}`;
  maps.href = "https://www.google.com/maps/search/?api=1&query=" + encodeURIComponent(gps.replace(" ", "")); maps.target = "_blank"; maps.rel = "noopener";
  copy.type = "button"; copy.title = gps;
  copy.onclick = async () => { try { await navigator.clipboard.writeText(gps); copy.textContent = "Copied"; } catch { copy.textContent = gps; } setTimeout(() => { copy.textContent = "Copy GPS"; }, 2500); };
  to3.append(copy, maps); return to3;
}
function openSpot(d, s) {
  const e = el("div", "open-spot");
  e.append(gpsLinks(s));
  const here = { d, s, lat: +(+s.lat).toFixed(5), lon: +(+s.lon).toFixed(5) };
  e.spot = here;
  const row = el("div", "open-row"); e.append(row);
  e.redo = () => {
    const a = pair && samePair(here, pair.a), b = pair && samePair(here, pair.b), open = el("a", "btn small primary", "Open in HF Terrain Lab"), v = b && pairSays();
    open.href = spotUrl(here); open.target = "_blank";
    const add = el("button", "btn small", "Compare with another spot"); add.type = "button";
    add.onclick = () => { pair = { a: here, b: null }; view3d?.unmark(); pairDraw(); };
    row.replaceChildren(...(a ? [pairBadge("A"), el("span", "", pair.b ? "This is spot A." : "This is spot A. Now click another spot.")] : b ? [...(v ? [] : [pairBadge("B")]), v ? pairWins(v, true) : el("span", "", "This is spot B.")] : [open, add]));
  };
  e.redo();
  return e;
}
const off = (s) => (s.off_db ? ` ±${s.off_db}` : "");
/** What salt water close to a spot does for a vertical, asked once for each spot. */
const salts = new Map();
function saltAt(d, s) {
  const k = `/api/area/${d.id}/salt?lat=${s.lat}&lon=${s.lon}`;
  if (!salts.has(k)) { const p = api(k); p.catch(() => salts.delete(k)); salts.set(k, p); }
  return salts.get(k);
}
/** Headings where the water adds at least 3 dB at 5 degrees, in words. */
function saltWay(gain) {
  const on = gain.map((v) => v >= 3), W = ["north", "northeast", "east", "southeast", "south", "southwest", "west", "northwest"], w = (i) => W[Math.round(i * 10 / 45) % 8], out = [];
  if (on.every(Boolean)) return "every direction";
  on.forEach((v, i) => { if (v && !on[(i + 35) % 36]) { let j = i; while (on[(j + 1) % 36]) j++; out.push(w(i) === w(j) && j - i < 9 ? w(i) : `${w(i)}${j - i > 18 ? " clockwise" : ""} to ${w(j)}`); } });
  return out.join(", and ");
}
function saltNote(box, d, q) {
  if (!q) return;
  box.hidden = false;
  if (q.high) { box.append(el("b", "", "Salt water is close"), el("div", "", "This spot is too high above it to estimate what it does for a vertical.")); return; }
  box.append(el("b", "", q.ft ? `Salt water about ${q.ft} ft away` : "At the edge of salt water"), el("div", "", `It helps a vertical's low angles toward: ${saltWay(q.gain)}.`));
  const T = d.targets.filter((t) => q.each[t.id]?.[0] >= 1), g = el("div", "salt-dirs");
  if (T.length) {
    g.append(el("i", "", "A vertical here"), el("i", "", "from water"), el("i", "", `vs dipole at ${d.height_ft} ft`));
    for (const t of T) { const [up, lead] = q.each[t.id]; g.append(el("span", "", NAMES[t.id] || t.name), el("span", "", `${sign(up)} dB`), el("span", lead >= 1 ? "good" : "", `${sign(lead)} dB`)); }
    box.append(g);
  } else box.append(el("div", "", "It does little toward the parts of the world you picked."));
  box.append(el("small", "", `Estimate for a quarter-wave vertical on ${d.band} over flat, average soil, not checked on the air. It isn't part of the score.`));
}
// ------------------------------------------------------------------ scoring just the land around a spot of a 3D map
let parting = null;                                        // {id: the map's, miles, done, points}: the part being scored now
const mileText = (m) => (m === .5 ? "½ mile" : m === 1 ? "1 mile" : `${m} miles`);
/** The west, south, east and north ends of a summit's activation zone, worked out now if it wasn't yet. */
async function zoneEnds(p) {
  if (!p.rings) { const z = await api("/api/park/" + encodeURIComponent(p.id)); Object.assign(p, { rings: z.rings, top: z.top }); }
  const la = p.rings[0].map((q) => q[0]), lo = p.rings[0].map((q) => q[1]);
  return [Math.min(...lo), Math.min(...la), Math.max(...lo), Math.max(...la)];
}
/** In the card of a clicked spot, or of the summit p: score the land around it, on this same map. */
function partBox(d, lat, lon, p) {
  const e = el("div", "part"), say = el("p", "caption"), sizes = el("div", "part-sizes"), wrong = (x) => { say.className = "error"; say.textContent = x instanceof TypeError ? "The app isn't answering. Is it still running?" : x.message; };
  if (parting) { e.append(el("b", "", "Scoring…")); const bar = el("div", "bar"), stop = el("button", "btn small", "Stop"); bar.append(el("i")); say.textContent = "Starting…"; stop.onclick = () => { stop.disabled = true; api(`/api/area/${parting.id}/stop`, null, "POST").catch(() => {}); }; e.append(bar, say, stop); e.dataset.running = "1"; partTell(e); return e; }
  const ask = () => ({ lat, lon, band: S.band, height_ft: S.h, regions: S.regions.length ? S.regions : REGIONS.map((r) => r[0]), ...(zone && { zone }) });
  let zone = null, no = 0;
  e.append(el("b", "", p ? "Score this summit" : "Score around here"));
  if (d.parts) e.append(el("p", "caption", `${d.band}, dipole at ${d.height_ft} ft, like the rest of this map.`));
  else {
    const row = el("div", "part-set"), band = $("band").cloneNode(true), h = el("input");
    band.removeAttribute("id"); band.value = S.band; band.setAttribute("aria-label", "Band");
    Object.assign(h, { type: "number", min: 6, max: 200, step: 1, value: S.h }); h.setAttribute("aria-label", "Height of the dipole in feet");
    band.onchange = () => { S.band = $("band").value = band.value; plan(); times2(); };
    h.onchange = () => { S.h = Number($("height").value = h.value); plan(); times2(); };
    row.append(band, el("span", "", "dipole at"), h, el("span", "", "ft")); e.append(row);
  }
  e.append(sizes, say);
  const times2 = async () => {
    const mine = ++no;
    say.className = "caption"; say.textContent = p ? `Its activation zone${zone ? "" : " (being worked out)"}, or this far each way from the top.` : "This far each way from the spot.";
    try {
      const { sizes: Q } = await api(`/api/area/${d.id}/part`, ask());
      if (mine !== no) return;
      sizes.replaceChildren(...Q.sort((a, b) => (b.miles === "zone") - (a.miles === "zone")).map((q) => {
        const b = el("button", "btn small" + (q.miles === "zone" ? " primary whole-zone" : ""), q.miles === "zone" ? "Activation zone" : mileText(q.miles)); b.append(el("small", "", q.points ? rangeText(q.seconds) : "done")); b.disabled = !q.points;
        b.onclick = () => scorePart(d, { ...ask(), miles: q.miles }, e, wrong, p); return b;
      }));
    } catch (x) { if (mine === no) { sizes.replaceChildren(); wrong(x); } }
  };
  times2();
  if (p) zoneEnds(p).then((z) => { zone = z; times2(); }, () => { ++no; times2().then(() => { if (!zone && say.className === "caption") say.textContent = "Its activation zone couldn't be worked out just now. This far each way from the top."; }); });
  return e;
}
/** The progress, in the card that is open now, if any. */
function partTell(e = document.querySelector(".part[data-running]")) {
  if (!e || !parting) return;
  const { done, points, message } = parting, part = points ? done / points : 0;
  e.querySelector(".bar i").style.width = `${Math.round(part * 100)}%`;
  e.querySelector("p").textContent = done ? `${mileText(parting.miles)} each way: ${Math.round(part * 100)}%` : `${message}…`;
}
async function scorePart(d, ask, e, wrong, p) {
  if (parting) return;
  e.querySelectorAll("button").forEach((b) => { b.disabled = true; });
  try { await api(`/api/area/${d.id}/part`, ask); } catch (x) { wrong(x); e.querySelectorAll("button").forEach((b) => { b.disabled = false; }); return; }
  sharpenOff();                                            // every core for this; it starts again with the new scores
  parting = { id: d.id, miles: ask.miles, done: 0, points: 0, message: "Getting the elevation" };
  e.replaceWith(partBox(d, ask.lat, ask.lon, p));
  let q, misses = 0;
  for (;;) {
    await new Promise((r) => setTimeout(r, 500));
    try { q = await api(`/api/area/${d.id}/part`); misses = 0; } catch (x) { if (++misses < 6) continue; q = { status: "failed", error: "The app isn't answering. Is it still running?" }; }
    Object.assign(parting, q); partTell();
    if (q.status !== "running") break;
  }
  parting = null;
  const open = document.querySelector(".part[data-running]");
  if (q.status !== "done") {
    if (current === d) sharpenOn(d);
    if (open && current === d) { const again = partBox(d, ask.lat, ask.lon, p); open.replaceWith(again); if (q.error) again.append(el("p", "error", q.error)); }
    return;
  }
  list();
  if (current !== d) return;
  const now = await api("/api/area/" + d.id), eye = view3d?.eye();
  if (current !== d) return;
  map.closePopup(); again3 = eye || "flat"; if (eye && ask.miles === "zone") { const [w, so, ea, n] = ask.zone; eye.look = [ask.lat, ask.lon, Math.max(n - so, (ea - w) * Math.cos(ask.lat * Math.PI / 180)) * 111320]; }      // a zone can be too small to see from afar
  paint(now); result(now);      // the same view, now with the scores
}
let again3 = null;                                         // where to look from when the 3D view opens again, or "flat" to stay on the map
/** The card for a place on a map without scores. */
function heightCard(d, lat, lon, m) {
  const e = el("div", "hud"), big = el("div", "hud-big");
  big.append(el("b", "", Math.round(m * 3.28084).toLocaleString()), document.createTextNode(" ft above sea level"));
  const way = el("div", "near"); way.dataset.at = `${lat},${lon}`; nearby(way);
  e.append(el("h3", "", "This spot"), big, way, el("div", "hud-at", `${lat.toFixed(5)}, ${lon.toFixed(5)}`), partBox(d, lat, lon), openSpot(d, { lat, lon }));
  return e;
}
const inParts = (d, s) => d.parts.some(([w, a, e, n]) => s.lon >= w && s.lon <= e && s.lat >= a && s.lat <= n);
/** Scoring more land, folded away on a card that has a score already. */
function more(d, s) { const e = el("details", "more-part"); e.append(el("summary", "", s.summit ? "Color this summit's land too" : "Color the land around here too")); e.ontoggle = () => { if (e.open && e.children.length < 2) e.append(s.summit ? partBox(d, ...topOf(s.summit), s.summit) : partBox(d, s.lat, s.lon)); }; if (parting) e.open = true; return e; }
/** The card for one spot: its score toward each part of the world, as meters that fill left (hurts) or right (helps) of the middle. */
function popup(d, s, title) {
  const e = el("div", "hud"), big = el("div", "hud-big"), g = el("ul", "ways");
  big.append(el("b", "", sign(score(s))), document.createTextNode(to ? ` dB toward ${NAMES[to]}` : " dB vs flat ground"));
  e.append(el("h3", "", title), big);
  if (s.note) e.append(el("div", "", s.note));
  if (s.off_db) e.append(el("div", "", `Could be off by about ${s.off_db} dB, because of the elevation map.`));
  d.targets.forEach((t, i) => {
    const v = s.each[t.id], li = el("li", v < 0 ? "neg" : ""), a = el("a"), n = el("span", "", NAMES[t.id] || t.name);
    li.style.setProperty("--i", i); li.style.setProperty("--w", Math.min(1, Math.abs(v) / 10).toFixed(3));
    n.append(" ", el("small", "", `${t.deg}°`));
    a.href = labLink(d, s, t); a.target = "_blank"; a.title = "Open this spot and direction in HF Terrain Lab";
    a.append(n, el("i"), el("b", "", sign(v)));
    li.append(a); g.append(li);
  });
  const water = el("div", "salt"), way = el("div", "near");
  water.hidden = true;
  saltAt(d, s).then((q) => saltNote(water, d, q), () => { /* the scores stand without it */ });
  way.dataset.at = `${s.lat},${s.lon}`; nearby(way);
  e.append(g, water, ...(s.summit && d.parts && !inParts(d, s) ? [more(d, s)] : []), ...(s.summit ? [sotaPart(s.summit)] : []), way, el("div", "hud-at", `${s.lat.toFixed(5)}, ${s.lon.toFixed(5)} · ${s.ground_ft.toLocaleString()} ft`), openSpot(d, s), el("small", "", "Or click a direction to see its full charts."), ...(!s.summit && d.parts && !inParts(d, s) ? [more(d, s)] : []));
  return e;
}

// ------------------------------------------------------------------ trails, camps and peaks
const TRAILS = "/static/trails.js?v=1";
map.createPane("trails").style.zIndex = 450;               // over the colors, under the numbered spots
const paths = L.layerGroup().addTo(map), ink = L.canvas({ pane: "trails", padding: .3 });
let trails = null, trailNo = 0;                            // {id: the area's, m: trails.js, data}
function nearby(e) { e.textContent = trails ? trails.m.near(trails.data, ...e.dataset.at.split(",").map(Number)) : ""; }
function drawTrails() {
  paths.clearLayers();
  if (trails) {
    const { m, data } = trails;
    if (!colored) for (const under of [true, false]) for (const t of data.trails) {
      const p = L.polyline(t.line, { renderer: ink, interactive: !under && !!t.name, color: under ? "#0a1218" : t.track ? "#e3c08f" : "#ffe45c", weight: (t.track ? 1 : 1.5) + (under ? 1.6 : 0), opacity: under ? .6 : 1 }).addTo(paths);
      if (!under && t.name) p.bindTooltip(t.name, { sticky: true });
    }
    for (const p of m.signs(data, 80)) {
      if (p.kind === "trail") continue;                     // on the flat map a trail says its name when you point at it
      L.marker([p.lat, p.lon], { icon: L.divIcon({ className: "", html: m.sign(p), iconSize: [0, 0] }), title: m.title(p), interactive: false, zIndexOffset: -500 }).addTo(paths);
    }
  }
  if (rated && !colored) for (const [road, color] of ROADS) L.polyline(rated.lines.filter((q) => !!q.road === road).map((q) => q.line), { renderer: ink, interactive: false, color, weight: road ? 1.3 : 1, opacity: .85 }).addTo(paths);
  if (rated?.r && colored) for (const [width, dark] of [[4, true], [2.2, false]]) for (const [v, list] of rated.r.bands) L.polyline(list, { renderer: ink, interactive: false, color: dark ? "#0a1218" : css(v), weight: width, opacity: 1 }).addTo(paths);
  view3d?.trails(trails?.m, trails?.data, bands3());
  document.querySelectorAll(".hud .near").forEach(nearby);
}
async function showTrails(on) {
  const d = current, no = ++trailNo, say = (t) => { $("trail-note").textContent = t; if (view3d && t) $("note3d").textContent = t; };
  $("trails").checked = $("trails3d").checked = on;
  if (!on || !d) { trails = null; say(""); drawTrails(); return; }
  if (trails?.id === d.id) { drawTrails(); return; }
  trails = null; drawTrails(); say("Getting trails and camps…");
  try {
    const m = await import(TRAILS), data = await m.load(d.bounds);
    if (no !== trailNo || current !== d) return;
    trails = { id: d.id, m, data };
    say(data.trails.length || data.places.length ? `${m.CREDIT}. Check rules, permits and closures before you go.` : "No trails or camps are mapped here.");
    drawTrails();
  } catch (e) {
    console.error(e);
    if (no !== trailNo) return;
    $("trails").checked = $("trails3d").checked = false; say(e.message);
  }
}
for (const id of ["trails", "trails3d"]) $(id).onchange = () => { store.set("trails", $(id).checked); showTrails($(id).checked); };
/** Buildings in the 3D view, and so in what is printed from it. */
let houses = null, houseNo = 0;
const tallTo = (k) => { view3d.height(k); $("tall3d").value = k; followStretch?.(); };
async function showHouses(on) {
  const d = current, no = ++houseNo, say = (t) => { if (view3d) $("note3d").textContent = t; };
  $("houses3d").checked = on;
  if (!on || !d) { if (view3d) { view3d.buildings(null); tallTo(view3d.auto); say(moves()); } return; }
  if (houses?.id !== d.id) {
    say("Getting buildings…");
    try {
      const m = await import("/static/buildings.js?v=1"), list = await m.load(d.bounds, (k) => { if (no === houseNo) say(`Getting buildings… ${k}`); });
      if (no !== houseNo || current !== d) return;
      houses = { id: d.id, list, credit: m.CREDIT };
    } catch (e) { console.error(e); if (no === houseNo) { $("houses3d").checked = false; say(e.message); } return; }
  }
  if (!view3d) return;
  if (houses.list.length) tallTo(1); view3d.buildings(houses.list);      // hills stretched 4 times would make towers of the houses
  if (houses.list.length && houses.scan === undefined) {                 // the real roofs come after the plain blocks, where the US has been scanned
    const { ground } = view3d.land(), h = houses;
    try {
      const m = await import("/static/scan.js?v=1"), s = m.fits(d.bounds) ? await m.load(d.bounds, ground, (k) => { if (no === houseNo) say(`Getting real roof shapes… ${Math.round(k * 100)}%`); }) : null;
      if (no !== houseNo || current !== d || houses !== h) return;
      h.scan = !!s; if (s) { h.list = m.raise(h.list, s, ground).list; h.credit = `${m.CREDIT} (${s.year}). ${h.credit}`; view3d?.buildings(h.list); }
    } catch (e) { console.error(e); if (no !== houseNo) return; }        // the blocks do without
  }
  say(houses.list.length ? `${houses.list.length.toLocaleString()} buildings. ${houses.credit}.` : "No buildings are mapped here.");
}
$("houses3d").onchange = () => showHouses($("houses3d").checked);
// ------------------------------------------------------------------ roads and trails colored by score
const css = (v) => `rgb(${color(v)})`, ROADS = [[false, "#9fe3ee"], [true, "#ffd9a0"]];
/** What the 3D view draws: {bands} by score, {thin} plain lines, or nothing yet. */
const bands3 = () => rated && (colored && rated.r ? { bands: [...rated.r.bands].map(([v, list]) => [css(v), list]) } : { thin: ROADS.map(([road, color]) => [color, rated.lines.filter((q) => !!q.road === road).map((q) => q.line)]) });
let rated = null, rateNo = 0, colored = false;             // {id: the area's, m: roads.js, lines, r: what rate() gave, best: {road, trail, avoid, sea}}
const AUTO_KM2 = 2600;                                     // a bigger map gets its roads only when they're asked for, except a park, which brings its own
/** Turns the coloring by score on or off. The lines themselves are there from the start, thin. */
async function showRated(on) {
  const d = current, say = (t) => { $("rated-note").textContent = t; if (view3d && t) $("note3d").textContent = t; };
  $("rated").checked = $("rated3d").checked = colored = on;
  if (!d) { rateNo++; rated = null; say(""); return; }
  if (rated?.id === d.id) { say(on ? rated.credit : ""); drawTrails(); return; }
  if (!on) { say(""); drawTrails(); return; }
  loadRoads(d, say);
}
/** Gets the roads and trails, draws them, and finds the best places on them. */
async function loadRoads(d, say = () => {}) {
  const no = ++rateNo;
  say("Getting roads and trails…");
  try {
    const m = await import("/static/roads.js?v=1");
    let lines = d.park && (await api("/api/park/" + d.park)).lines;
    if (!lines) {
      const t = await import(TRAILS), roads = await m.load(d.bounds), foot = await t.load(d.bounds);
      lines = [...roads, ...foot.trails.map((x) => ({ road: x.track, line: x.line }))];
    }
    if (no !== rateNo || current !== d) return;
    rated = { id: d.id, m, lines };
    if (!lines.length) { say("No roads or trails are mapped here."); rate(d); return; }
    rate(d);
    say(rated.credit = (d.park ? "Roads and trails © OpenStreetMap contributors, Overture Maps." : "Roads and trails © OpenStreetMap contributors.") + " Some are rough. Check that you may stop there.");
  } catch (e) {
    console.error(e);
    if (no === rateNo && colored) { showRated(false); say(e.message); }
  }
}
let land = store.get("land") !== false;                    // the whole area colored by score, on both maps
function landColors(on) {
  land = on;
  $("land").checked = $("scores3d").checked = on;
  colors?.setOpacity(on ? 1 : 0); finest?.setOpacity(on ? 1 : 0); patches.eachLayer((l) => l.setOpacity(on ? 1 : 0)); view3d?.scores(on);
}
for (const id of ["land", "scores3d"]) $(id).onchange = () => { store.set("land", $(id).checked); landColors($(id).checked); };
$("land").checked = $("scores3d").checked = land;
/** Colors the lines for the chosen target and has the best places on them scored like any clicked spot. */
function rate(d) {
  if (bare(d) || tops1(d)) { drawTrails(); return; }       // nothing to score them with
  const r = rated.m.rate(d, shown, rated.lines), mine = rated, no = ++mine.no || (mine.no = 1);
  Object.assign(mine, { r, best: { road: [], trail: [], avoid: [] }, busy: { road: !!r.road.length, trail: !!r.trail.length } });
  drawTrails(); lists(d); pins3(d);
  (async () => {
    for (const k of ["road", "trail"]) {
      const at = mine.m.best(r[k], 12, Math.max(250, 1.5 * d.spacing_m)).map((p) => [p.lat, p.lon]);
      const got = at.length ? await api(`/api/area/${d.id}/spots`, { places: at }).catch((e) => { console.error(e); return []; }) : [];
      if (rated !== mine || mine.no !== no) return;
      mine.best[k] = got.sort((a, b) => score(b) - score(a)).slice(0, 3); mine.busy[k] = false;
      lists(d); pins3(d);
    }
    const low = mine.m.best((r.road.length ? r.road : r.trail).map((p) => ({ ...p, v: -p.v })), 2, 250).map((p) => [p.lat, p.lon]);
    const bad = low.length ? await api(`/api/area/${d.id}/spots`, { places: low }).catch((e) => { console.error(e); return []; }) : [];
    if (rated !== mine || mine.no !== no) return;
    mine.best.avoid = bad.sort((a, b) => score(a) - score(b)).slice(0, 1);
    pins3(d); lists(d);
    if (mine.sea) return;                                  // it has every target already
    const some = (list) => { const k = Math.ceil(list.length / 6000); return list.filter((_, i) => i % k === 0).map((p) => [p.lat, p.lon]); }, land = [];
    if (!r.road.length && !r.trail.length) { const [w, s, e, n] = d.bounds; shown?.forEach((v, i) => { if (v !== null) land.push({ lat: n - (Math.floor(i / d.nx) + .5) / d.ny * (n - s), lon: w + (i % d.nx + .5) / d.nx * (e - w) }); }); }
    for (const [how, list] of [["by car", some(r.road)], ["on a trail", some(r.trail)], ["", some(land)]]) {
      const got = list.length ? await api(`/api/area/${d.id}/shore`, { places: list }).catch((e) => { console.error(e); return {}; }) : {};
      if (rated !== mine) return;
      if (Object.keys(got).length) { mine.sea = { how, at: got }; pins3(d); lists(d); return; }
    }
    mine.sea = { at: {} };
  })();
}
/** The best place for a vertical beside salt water, toward the chosen target: {lat, lon, up, how}, or nothing. */
const seaSpot = () => { const s = rated?.sea, q = s?.at[to]; return q && { lat: q[0], lon: q[1], up: q[2], how: s.how }; };
/** Its card: the spot's own score, with the note about the water. */
const seaCard = (d, q, show) => askSpot(d, q.lat, q.lon, show, `Best salt water spot${q.how ? `, ${q.how}` : ""}`);
for (const id of ["rated", "rated3d"]) $(id).onchange = () => showRated($(id).checked);

// ------------------------------------------------------------------ SOTA summits in the area
map.createPane("zones").style.zIndex = 440;                // over the colors, under the trails and spots
const zones = L.layerGroup().addTo(map), SOTA = getComputedStyle(document.body).getPropertyValue("--sota").trim();
let tops = null, topNo = 0;                                // {id: the area's, list: [{id, name, high_m, lat, lon, rings, got: scored places in its zone}]}
/** Up to nine places spread over an activation zone, its top first. */
function placesIn(p) {
  const ring = p.rings[0], la = ring.map((q) => q[0]), lo = ring.map((q) => q[1]), [s, n, w, e] = [Math.min(...la), Math.max(...la), Math.min(...lo), Math.max(...lo)];
  const within = (y, x) => p.rings.reduce((odd, r) => r.reduce((o, [a, b], i) => { const [c, d] = r[(i || r.length) - 1]; return (a > y) !== (c > y) && x < (d - b) * (y - a) / (c - a) + b ? !o : o; }, odd), false);
  const all = [];
  for (let j = 0; j < 9; j++) for (let i = 0; i < 9; i++) { const y = s + (n - s) * (j + .5) / 9, x = w + (e - w) * (i + .5) / 9; if (within(y, x)) all.push([y, x]); }
  return [p.top, ...Array.from({ length: Math.min(8, all.length) }, (_, i) => all[Math.floor((i + .5) * all.length / Math.min(8, all.length))])];
}
/** The best scored place of a summit toward the chosen target, or null while it's being worked out. */
function topSpot(p) {
  if (!p.got?.length) return null;
  const s = p.got.reduce((a, b) => (score(b) > score(a) ? b : a)), k = Math.cos(p.top[0] * Math.PI / 180), y = (s.lat - p.top[0]) * 365223, x = (s.lon - p.top[1]) * 365223 * k, ft = Math.hypot(x, y);
  const way = ["north", "northeast", "east", "southeast", "south", "southwest", "west", "northwest"][Math.round((Math.atan2(x, y) * 180 / Math.PI + 360) / 45) % 8];
  return { ...s, summit: p, note: `The best of ${p.points || p.got.length} places tried in the activation zone${ft < 30 ? ", at the top" : `, about ${Math.round(ft / 10) * 10} ft ${way} of the top`}.` };
}
/** What a summit is worth and who was there, in a drop-down, and where to read more. */
function sotaPart(p) {
  const e = el("div", "sota-part"), to = el("div", "sota-links"), q = p.stats;
  e.append(landLine(p));
  if (q) {
    const box = el("details"), g = el("dl"), row = (k, v) => g.append(el("dt", "", k), el("dd", "", v));
    row("Points", q.points + (q.bonus ? `, plus ${q.bonus} seasonal bonus` : ""));
    row("Activations", q.count ? q.count.toLocaleString() : "None yet");
    if (q.last) row("Last one", new Date(q.last + "T12:00").toLocaleDateString([], { dateStyle: "medium" }) + (q.by ? `, ${q.by}` : ""));
    box.open = store.get("stats") !== false;
    box.ontoggle = () => store.set("stats", box.open);
    box.append(el("summary", "", "SOTA stats"), g, el("small", "", "From SOTA's own list, up to a week old."));
    e.append(box);
  }
  for (const [name, at, title] of [["SOTLAS", "https://sotl.as/summits/", "Map, photos, routes and spots"], ["SOTA page", "https://www.sotadata.org.uk/en/summit/", "The official page, with its activations"]]) {
    const a = el("a", "", name); Object.assign(a, { href: at + p.id, target: "_blank", rel: "noopener", title }); to.append(a);
  }
  e.append(to); return e;
}
/** The card for a summit, with its best spot s once there is one. */
function summitCard(d, p, s) {
  if (s) return popup(d, s, topTitle(p));
  const e = el("div", "hud");
  e.append(el("h3", "", topTitle(p)), el("div", "", p.failed ? "Its activation zone couldn't be worked out." : bare(d) && p.rings ? "The outline is its activation zone. It's an estimate, so check your height there." : "Working out its activation zone…"), ...(bare(d) || d.parts && !inParts(d, { lat: topOf(p)[0], lon: topOf(p)[1] }) ? [partBox(d, ...topOf(p), p)] : []), sotaPart(p), openSpot(d, { lat: topOf(p)[0], lon: topOf(p)[1] }));
  return e;
}
const topOf = (p) => p.top || [p.lat, p.lon];
const topTitle = (p) => `${p.name}, ${p.id}`;
/** The summits, the best scoring first, then the ones still to be scored. */
const ranked = () => (tops?.list || []).map((p) => ({ p, s: topSpot(p) })).sort((a, b) => (b.s ? score(b.s) : -99) - (a.s ? score(a.s) : -99));
function summits(d) {
  zones.clearLayers();
  const R = ranked();
  $("by-summit").hidden = !R.length;
  answer(d);
  $("summits").replaceChildren(...R.map(({ p, s }) => {
    const card = () => summitCard(d, p, s);
    const m = L.marker(p.top || [p.lat, p.lon], { icon: L.divIcon({ className: "", html: '<div class="pin sota">▲</div>', iconSize: [22, 22] }), title: topTitle(p), zIndexOffset: 700 }).addTo(zones).bindPopup(card, { minWidth: 230 });
    if (s && tops1(d)) L.marker([s.lat, s.lon], { icon: L.divIcon({ className: "", html: '<div class="pin best1"></div>', iconSize: [14, 14] }), title: `Best spot on ${p.name}`, zIndexOffset: 800 }).addTo(zones).bindPopup(card, { minWidth: 230 });
    const zone = p.rings && L.polygon(p.rings, { pane: "zones", color: SOTA, weight: 2.5, fillOpacity: tops1(d) ? 0 : .12, bubblingMouseEvents: false }).addTo(zones).bindPopup(card, { minWidth: 230 });
    const li = el("li"), b = el("button"), t = el("span");
    t.append(p.name, el("small", "", `${p.id}, ${Math.round(p.high_m * 3.28084).toLocaleString()} ft`));
    b.append(el("span", "pin sota", "▲"), t, el("span", "db", s ? `${sign(score(s))}${off(s)} dB` : p.failed ? "–" : bare(d) && p.rings ? "" : "…"));
    b.onclick = () => {
      const at = p.top || [p.lat, p.lon];
      if (view3d) { asking++; view3d.look(...at, tops1(d) && p.bounds ? Math.max((p.bounds[3] - p.bounds[1]), (p.bounds[2] - p.bounds[0]) * Math.cos(at[0] * Math.PI / 180)) * 111320 : 0); info3d(card()); last3d = s && { s, title: topTitle(p) }; return; }
      if (!zone) { map.setView(at, 15); m.openPopup(); return; }
      const all = zone.getBounds();
      map.fitBounds(all, { maxZoom: 17, padding: [60, 60], animate: false }); zone.openPopup([all.getNorth(), all.getCenter().lng]);      // the card above the zone, not on it
    };
    li.append(b); return li;
  }));
}
async function showSummits(on, asked = false) {
  const d = current, no = ++topNo, say = (t) => { $("sota-note").textContent = t; };
  $("sota").checked = $("sota3d").checked = on;
  const draw = () => { summits(d); pins3(d); view3d?.zones(tops ? tops.list.filter((p) => p.rings).map((p) => p.rings) : []); };
  if (!on || !d) { tops = null; say(""); if (d) draw(); else { zones.clearLayers(); $("by-summit").hidden = true; } return; }
  if (tops1(d)) {                                          // all of it came with the area
    tops = { id: d.id, list: d.zones }; draw();
    api(`/api/area/${d.id}/summits`).then((j) => { for (const z of d.zones) z.stats = j.summits.find((p) => p.id === z.id)?.stats; }, () => { /* the scores and links stand without them */ });
    say(`${d.count > d.zones.length ? `The ${d.zones.length} highest of ${d.count} summits. ` : ""}The score is the best place in each activation zone. Zones are estimates, so check your height there.`);
    return;
  }
  const had = tops?.id === d.id ? tops.list : [];          // the same map with new scores: its zones are known already
  tops = null; draw(); say("Looking for summits…");
  try {
    const j = await api(`/api/area/${d.id}/summits`), mine = { id: d.id, list: j.summits.filter((p) => bare(d) || d.parts || p.id !== d.park) };      // where a summit's zone is the whole map, the map's own outline shows it
    for (const p of mine.list) { const q = had.find((x) => x.id === p.id); if (q?.rings) Object.assign(p, { rings: q.rings, top: q.top }); }
    if (no !== topNo || current !== d) return;
    tops = mine; draw();
    if (!mine.list.length) { say(j.count || !asked ? "" : "No SOTA summits in this area."); return; }
    const less = j.count > j.summits.length ? `The ${j.summits.length} highest of ${j.count} summits. ` : "", todo = [...mine.list];
    let done = 0;
    const tell = () => say(done < mine.list.length ? `${less}Working out activation zones: ${done} of ${mine.list.length}…` : `${less}${bare(d) ? "" : "The score is the best place found in each activation zone. "}Zones are estimates, so check your height there.`);
    tell();
    await Promise.all([0, 1, 2].map(async () => {
      for (let p; (p = todo.shift());) {
        try {
          if (!p.rings) {
            const z = await api("/api/park/" + encodeURIComponent(p.id));
            if (no !== topNo) return;
            Object.assign(p, { rings: z.rings, top: z.top });
          }
          if (!bare(d)) p.got = await api(`/api/area/${d.id}/spots`, { places: placesIn(p) });
        } catch (e) { console.error(e); }
        if (no !== topNo) return;
        p.failed = bare(d) ? !p.rings : !p.got?.length;
        done++; tell(); draw();
      }
    }));
    const lost = mine.list.filter((p) => p.failed);
    if (lost.length) {
      const b = el("button", "btn small", "Try again"), text = `${lost.length === 1 ? `The outline of ${lost[0].name}` : `The outlines of ${lost.length} summits`} couldn't be worked out, because the elevation isn't answering.`;
      b.onclick = () => showSummits(true);
      $("sota-note").replaceChildren(text + " ", b);
      if (view3d) { const c = b.cloneNode(true); c.onclick = b.onclick; $("note3d").replaceChildren(text + " ", c); }
    } else if (view3d && $("note3d").querySelector("button")) $("note3d").textContent = moves();
  } catch (e) { console.error(e); if (no === topNo) say(e instanceof TypeError ? "The app isn't answering. Is it still running?" : e.message); }
}
for (const id of ["sota", "sota3d"]) $(id).onchange = () => { store.set("sota", $(id).checked); showSummits($(id).checked, true); };

// ------------------------------------------------------------------ one target or all of them
let to = "", scoredBy = null, picking = 0;                 // the target the scores are for, "" for all; the scores toward each one
const score = (s) => (to ? s.each[to] : s.db);
/** The best and worst spots toward the chosen target. An area from an older version has only the ones for all, put in the right order. */
function leaders(d) {
  if (!d.best || tops1(d)) return { best: [], worst: [] };
  if (!to) return d;
  return d.by?.[to] || { best: [...d.best].sort((a, b) => score(b) - score(a)), worst: [...d.worst].sort((a, b) => score(a) - score(b)) };
}
/** Tenths of a dB for every point toward the chosen target, or on average. */
async function cellsFor(d, k) {
  if (!k || !d.cells) return d.cells;
  if (!scoredBy) {
    const r = await fetch(`/api/area/${d.id}/toward`);
    if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || "The scores couldn't be read.");
    scoredBy = new Int8Array(await r.arrayBuffer());
  }
  const n = d.nx * d.ny, i = d.targets.findIndex((t) => t.id === k);
  return Array.from(scoredBy.subarray(i * n, (i + 1) * n), (v) => (v === -128 ? null : v));
}
/** What the 3D view needs to show the chosen target. */
function look3(d, cells) {
  const L0 = leaders(d), on = d.targets.filter((t) => !to || t.id === to), many = on.length === 1 && on[0].ways;
  const R = ranked(), sea = seaSpot(), few = keySpots(d);
  const most = topList ? [...(rated?.best?.road || []).map((s, i) => [s, `By car ${i + 1}`, `Best by car ${i + 1}`, "road"]), ...(rated?.best?.trail || []).map((s, i) => [s, `Trail ${i + 1}`, `Best on a trail ${i + 1}`, "trail"]),
    ...L0.best.map((s, i) => [s, `Best ${i + 1}`, `Best spot ${i + 1}`, ""]), ...L0.worst.map((s, i) => [s, `Avoid ${i + 1}`, `Avoid ${i + 1}`, "bad"])].filter(([s]) => !few.some((q) => q[0] === s)) : [];
  const high = R.map(({ p, s }) => ({ mini: true, lat: (p.top || [p.lat])[0], lon: p.top ? p.top[1] : p.lon, kind: "sota " + (p.land?.access || ""), summit: p, text: "▲", tip: `${p.name}${s ? `, ${sign(score(s))} dB` : ""}`, spot: s, title: topTitle(p) }));
  if (tops1(d)) for (const { p, s } of R.slice(0, topList ? 10 : 3)) if (s) few.push([s, R.length > 1 ? p.name : "Best spot", topTitle(p), ""]);
  const rest = [...few, ...most].map(([s, n, title, kind], i) => ({ lat: s.lat, lon: s.lon, kind, text: `${n}: ${sign(score(s))} dB`, spot: s, title, shy: i >= few.length }));
  if (sea) rest.splice(few.length, 0, { lat: sea.lat, lon: sea.lon, kind: "sea", sea, text: `Salt water${sea.how ? `, ${sea.how}` : ""}${sea.up >= 1 ? `: +${Math.round(sea.up)} dB over a dipole` : ""}` });
  return { cells, patches: d.zones && zoneCells(d), pins: [...rest, ...high],
  // the US population lies many ways: the ones that count for a tenth or more
  aims: many ? many.filter((q) => q.share >= .1).map((q) => ({ deg: q.deg, text: `US ${q.deg}° (${Math.round(q.share * 100)}%)` })) : on.length === 1 ? on.map((t) => ({ deg: t.deg, line: true, text: `${SHORT[t.id] || t.name} ${t.deg}°` })) : [] };
}
let topList = !!store.get("top-spots");                    // the numbered list on the maps, or only the few that matter
for (const id of ["top-spots", "top-spots3d"]) { $(id).checked = topList; $(id).onchange = () => { topList = $(id).checked; store.set("top-spots", topList); $("top-spots").checked = $("top-spots3d").checked = topList; if (current) { lists(current); pins3(current); } }; }
/** The few places that matter, as [spot, label, title, kind]: like POTA Terrain's. */
function keySpots(d) {
  if (tops1(d) || bare(d)) return [];
  const { best, worst } = leaders(d), b = rated?.best, near = (p, q) => Math.hypot(p.lat - q.lat, (p.lon - q.lon) * Math.cos(p.lat * Math.PI / 180)) * 111320 < 100, out = [];
  const add = (s, ...as) => { if (s && !out.some(([q]) => near(q, s))) out.push([s, ...as]); }, car = b?.road[0], walk = b?.trail[0];
  if (car && walk && near(car, walk)) add(car, "Best by car or trail", "Best by car or trail", "road"); else { add(car, "Best by car", "Best by car", "road"); add(walk, "Best on a trail", "Best on a trail", "trail"); }
  const top = best[0];
  if (top && !(car && score(car) >= score(top)) && !(walk && score(walk) >= score(top))) add(top, "Best anywhere", "Best anywhere", "");
  const bad = b?.avoid[0], good = car || walk;
  if (bad && good && score(good) - score(bad) >= 1) add(bad, "Avoid", "Avoid", "bad");
  if (worst[0] && top && score(top) - score(worst[0]) >= 1) add(worst[0], "Worst", "Worst spot", "low");      // on flat land there is nothing to avoid
  return out;
}
const pins3 = (d) => { if (view3d) view3d.target(look3(d, shown)); };
async function choose(k) {
  const d = current, no = ++picking, v = view3d;
  let cells = d.cells, note = "";
  try { cells = await cellsFor(d, k); } catch (e) { note = e.message; }
  if (no !== picking || d !== current) return;
  to = k; $("to").value = $("to3d").value = k; if (pair) pairDraw();
  $("to-note").hidden = !note; $("to-note").textContent = note;
  shown = cells; if (sharp) sharp.draw(); if (!patch) paint({ ...d, cells });
  if (rated) rate(d); else lists(d);
  if (tops) summits(d);
  if (!view3d || v !== view3d) return;
  view3d.target(look3(d, cells)); globe(d);
  if (note) $("note3d").textContent = note;
  const l = last3d;
  if (l) { info3d(popup(d, l.s, l.title)); last3d = l; if (l.free) view3d.say(`This spot: ${sign(score(l.s))} dB`); }
}
let shown = null, last3d = null;                           // the scores on the map now; the spot whose card is open in 3D
for (const id of ["to", "to3d"]) $(id).onchange = () => { store.set("to", $(id).value); choose($(id).value); };
/** The answer first: the best spot of this map, in the sidebar. */
function answer(d) {
  const box = $("answer"), first = leaders(d).best[0], R = bare(d) ? [] : ranked().filter((q) => q.s), high = R.find((q) => q.p.id === d.park) || R[0];      // a map made for one summit answers for that one
  const top = high && (!first || score(high.s) > score(first)) ? high : null, s = top ? top.s : bare(d) ? null : first;
  box.hidden = !s;
  if (!s) return;
  const b = Object.entries(s.each).sort((x, y) => y[1] - x[1])[0], see = el("button", "btn small", "Show me");
  see.onclick = () => (top ? $("summits").querySelectorAll("button")[ranked().findIndex((q) => q.p === top.p)] : $("best").querySelector("button"))?.click();
  const links = gpsLinks(s), big = el("div", "answer-big"); links.prepend(see);
  big.append(el("b", "", `${sign(score(s))} dB`), el("span", "", to ? `toward ${NAMES[to]}` : "vs the same antenna over flat ground"));
  box.replaceChildren(el("h3", "", (tops?.list.some((p) => !p.got && !p.failed) ? "Best spot so far" : top ? "Best spot" : "Your best spot") + (top ? `: ${top.p.name}` : "")), big, el("p", "caption", (to || d.targets.length < 2 ? "" : `Strongest to ${NAMES[b[0]]}, ${sign(b[1])} dB. `) + "Check that you may be there: it can be private or have no road."), links);
}
function lists(d) {
  answer(d);
  const L1 = leaders(d);
  spots.clearLayers();
  const few = keySpots(d).map((q) => q[0]), sea = seaSpot();
  if (sea) L.marker([sea.lat, sea.lon], { icon: L.divIcon({ className: "", html: '<div class="pin sea">≈</div>', iconSize: [22, 22] }), title: "Best salt water spot", zIndexOffset: 850 }).addTo(spots).on("click", () => { const p = L.popup({ minWidth: 230 }).setLatLng([sea.lat, sea.lon]).openOn(map); seaCard(d, sea, (c) => p.setContent(c)); });
  $("by-road").hidden = !rated?.best;
  for (const k of ["road", "trail"]) $("best-" + k).dataset.none = rated?.busy?.[k] ? "Working…" : "None here";
  for (const [id, L0, cls, name] of [["best", L1.best, "", "Best spot"], ["worst", L1.worst, " bad", "Avoid"], ["best-road", rated?.best?.road || [], " road", "Best by car"], ["best-trail", rated?.best?.trail || [], " trail", "Best on a trail"]]) {
    $(id).replaceChildren(...L0.map((s, i) => {
      const title = `${name} ${i + 1}`;
      const m = L.marker([s.lat, s.lon], { icon: L.divIcon({ className: "", html: `<div class="pin${cls}">${i + 1}</div>`, iconSize: [22, 22] }), title, zIndexOffset: id === "worst" ? 0 : id === "best" ? 500 - i : 900 - i });
      if (topList || few.includes(s)) m.addTo(spots);
      m.bindPopup(() => popup(d, s, title), { minWidth: 230 });
      const li = el("li"), b = el("button"), t = el("span");
      const top = Object.entries(s.each).sort((a, b) => (id === "worst" ? a[1] - b[1] : b[1] - a[1]))[0];
      t.append(`${s.lat.toFixed(4)}, ${s.lon.toFixed(4)}`, el("small", "", to ? `${sign(s.db)} dB averaged over all` : d.targets.length > 1 ? `${id === "worst" ? "Weakest" : "Strongest"} to ${NAMES[top[0]]}, ${sign(top[1])} dB` : `${s.ground_ft.toLocaleString()} ft above sea level`));
      b.append(el("span", "pin" + cls, i + 1), t, el("span", "db", `${sign(score(s))}${off(s)} dB`));
      b.onclick = () => {
        if (view3d) { asking++; view3d.look(s.lat, s.lon); info3d(popup(d, s, title)); last3d = { s, title }; return; }
        map.setView([s.lat, s.lon], Math.max(map.getZoom(), 14)); m.addTo(spots).openPopup();
      };
      li.append(b);
      return li;
    }));
  }
}

// ------------------------------------------------------------------ the round world map beside the 3D view
const SHORT = { EU: "Europe", JA: "Japan", SA: "S America", AF: "S Africa", OC: "Australia", AS: "S Asia", US: "USA", POP: "US" };
const CENTER = { EU: [50, 12], JA: [36, 138], SA: [-18, -58], AS: [20, 80], AF: [-27, 25], OC: [-33, 150], US: [39, -96], POP: [39, -90] };      // as in aoa.py
let tags = [], faced = null, drawn = "";
/** Marks the targets on the world map, the chosen ones in orange. */
async function globe(d) {
  const [w, s, e, n] = d.bounds, mid = [(s + n) / 2, (w + e) / 2], on = d.targets.filter((t) => !to || t.id === to);
  const m = await import("/static/azimap.js?v=1");
  if (d !== current) return;
  const xy = (deg, r) => [r * Math.sin(deg * Math.PI / 180), -r * Math.cos(deg * Math.PI / 180)], L0 = d.targets.map((t) => ({ t, on: on.includes(t), r: m.toward(mid, CENTER[t.id]).mi / 12437 * 130 }));
  let h = "";
  tags = [];
  $("globe").querySelectorAll("b").forEach((x) => x.remove());
  const tag = (deg, r, down, text, size, color) => { const x = el("b", "", text); x.style.cssText = `color:${color};font-size:calc(var(--d)*${size / 260})`; tags.push({ deg, r, down, x }); $("globe").append(x); };
  for (const q of L0) if (q.on && on.length === 1 && q.t.ways) for (const y of q.t.ways) { const [a, b] = xy(y.deg, 130); h += `<path d="M0 0 ${a} ${b}" stroke="#f0a63a" stroke-width="${(1 + 6 * y.share).toFixed(1)}"/>`; } else if (q.on) { const [x, y] = xy(q.t.deg, 130); h += `<path d="M0 0 ${x} ${y}" stroke="#f0a63a" stroke-width="2.5"/>`; }
  for (const q of L0.sort((a, b) => a.on - b.on)) {
    const [x, y] = xy(q.t.deg, q.r);
    h += `<circle cx="${x}" cy="${y}" r="${q.on ? 5 : 3.5}" fill="${q.on ? "#f0a63a" : "#c6d3dd"}" stroke="#0b1219" stroke-width="1.5"/>`;
    tag(q.t.deg, q.r, q.on ? 17 : 14, SHORT[q.t.id], q.on ? 14 : 11.5, q.on ? "#ffc46b" : "#dbe5ec");
  }
  $("ways3d").innerHTML = h + `<circle r="4" fill="#7dff9b" stroke="#0b1219" stroke-width="1.5"/>`;
  for (const [t, g] of [["N", 0], ["E", 90], ["S", 180], ["W", 270]]) tag(g, 130, 0, t, 17, t === "N" ? "#f0a63a" : "#fff");
  $("face-to").hidden = on.length !== 1;
  if (on.length === 1) { $("face-to").textContent = SHORT[on[0].id]; $("face-to").onclick = () => view3d?.face(on[0].deg); }
  const a = faced ?? 0; faced = null; turned(a);
  if (drawn !== d.id) { drawn = d.id; m.draw($("world"), mid, false).catch((x) => { drawn = ""; console.error(x); }); }
}
/** Up on the round map is the way you're looking. Only moved here, never redrawn: that made browsers skip frames. */
function turned(a) {
  if (faced !== null && Math.abs(a - faced) < .005) return;
  faced = a;
  $("world").style.transform = $("ways3d").style.transform = `rotate(${-a}deg)`;
  for (const q of tags) { const k = (q.deg - a) * Math.PI / 180; q.x.style.transform = `translate(calc(var(--d)*${(q.r * Math.sin(k) / 260).toFixed(4)}),calc(var(--d)*${((q.down - q.r * Math.cos(k)) / 260).toFixed(4)})) translate(-50%,-50%)`; }
  const t = `Facing ${["N", "NE", "E", "SE", "S", "SW", "W", "NW"][Math.round(a / 45) % 8]} ${Math.round(a) % 360}°`;
  if ($("facing").textContent !== t) $("facing").textContent = t;
}
$("face-north").onclick = () => view3d?.face(0);

function result(d) {
  close3d();
  current = d;
  show("result");
  const at = outline.getBounds(), px = at.isValid() && map.latLngToContainerPoint(at.getNorthWest()).distanceTo(map.latLngToContainerPoint(at.getSouthEast()));
  if (px && (px < 160 || !map.getBounds().intersects(at))) map.fitBounds(at, { padding: [40, 40], animate: false });
  $("res-title").textContent = titleOf(d);
  plain(bare(d)); document.body.classList.toggle("tops", tops1(d)); document.body.classList.toggle("premade", !!d.ready);
  $("land-text").textContent = d.parts ? "Color the scored land" : tops1(d) ? "Color the activation zones by score" : "Color the whole area by score";
  if (tops1(d)) { $("res-sub").textContent = `${d.band}, dipole at ${d.height_ft} ft. ${d.zones.length === 1 ? "1 summit" : `${d.zones.length} summits`}, scored only inside ${d.zones.length === 1 ? "its activation zone" : "their activation zones"}.`; used(d); }
  else if (bare(d)) $("res-sub").textContent = `${sizeText(d.km2)}, from ${d.ground_ft.low.toLocaleString()} to ${d.ground_ft.high.toLocaleString()} ft above sea level.`;
  else { $("res-sub").textContent = `${d.ready ? "Ready-made by POTA Terrain. " : ""}${d.parts ? `${d.parts.length === 1 ? "One part is" : `${d.parts.length} parts are`} scored. Click other land to add more. ` : ""}${d.band}, dipole at ${d.height_ft} ft. The middle spot scores ${sign(d.spread.middle)} dB; most fall between ${sign(d.spread.low)} and ${sign(d.spread.high)}.`;
  used(d); }
  const w = d.warning, skipped = Object.keys(d.skipped || {}), box = $("warning");
  box.hidden = !w;
  box.replaceChildren();
  if (w) {
    const some = w.share < .95 ? `For ${Math.max(1, Math.round(w.share * 100))}% of this area, the` : "The";
    box.append(el("b", "", `Scores here could be off by about ${w.off_db} dB`),
      document.createTextNode((w.kind === "surface" ? `${some} only elevation we could get counts treetops and roofs as ground. `
        : `${some} elevation is a worldwide estimate, with trees and buildings removed by a computer model. `)
        + (w.trees === null ? "We couldn't check how much of it is woods or buildings, so this is the figure for wooded land. " : `About ${Math.round(w.trees * 100)}% of the land around these spots is trees or buildings. `)
        + `In our tests in the US, 9 in 10 spots were within this much. In woods and towns the order of the best spots can change too.`
        + (skipped.length ? ` Better maps couldn't be reached this time (${skipped.join(", ")}), so running it again later may help.` : "")));
  }
  scoredBy = null;
  const many = d.targets.length > 1;
  to = many && d.targets.some((t) => t.id === store.get("to")) ? store.get("to") : "";
  $("to-row").hidden = $("to3d").hidden = !many;
  for (const id of ["to", "to3d"]) $(id).replaceChildren(...[["", "All, averaged"], ...d.targets.map((t) => [t.id, NAMES[t.id] || t.name])].map(([k, n]) => { const e = el("option", "", n); e.value = k; return e; }));
  lists(d); choose(to).then(() => { if (again3 === "flat") { again3 = null; return; } if (current === d && !view3d) $("open3d").onclick(); });      // the 3D view is what people came for
  showTrails(!!store.get("trails")); rated = null; showRated(false); showSummits(tops1(d) || store.get("sota") !== false);
  if (d.park && !d.park.includes("/") || d.km2 <= AUTO_KM2) loadRoads(d);
  thin(d);
  $("credit").textContent = (bare(d) ? "" : "Scored with OpenHFTA. ") + d.sources.map((s) => `${s.credit}.`).join(" ") + (bare(d) && d.sources.some((s) => s.kind === "surface") ? " It counts treetops and roofs as ground." : "") + (d.sharp ? ` The finer elevation map covers ${d.sharp > .995 ? "all" : `${Math.max(1, Math.round(d.sharp * 100))}%`} of this area.` : "") + (d.cover ? " Land cover: © ESA WorldCover project 2021, contains modified Copernicus Sentinel data, CC BY 4.0." : "");
  sharpenOn(d);
}
/** A park as big as a state has few scored spots: says so, and offers a part of it. */
function thin(d) {
  const box = $("few"), few = d.ready && d.points < 200 && d.km2 > 500;
  box.hidden = !few;
  if (!few) return;
  const b = el("button", "btn small", "Score a smaller piece"), s = leaders(d).best[0];
  b.onclick = () => { fresh(); pickLand(L.latLng(s ? s.lat : (d.bounds[1] + d.bounds[3]) / 2, s ? s.lon : (d.bounds[0] + d.bounds[2]) / 2), "", true); };
  box.replaceChildren(el("b", "", `Only ${d.points} spots are scored here`), document.createTextNode(`, on ${sizeText(d.km2)}. That's a rough idea at best. `), b);
}
// ------------------------------------------------------------------ 3D
const moves = () => `Drag to turn, scroll to zoom, hold the wheel to slide. Click any spot to ${current && bare(current) ? "see how high it is or score the land around it" : "score it in every direction"}.`;
let view3d = null, opening = 0, asking = 0;
function info3d(e) {
  last3d = null; if (e) print3d(false);
  const x = el("button", "shut", "×"); x.type = "button"; x.title = "Close (Esc)"; x.setAttribute("aria-label", "Close"); x.onclick = shut3d;
  $("info3d").hidden = !e; $("info3d").replaceChildren(...(e ? [x, e] : []));
  if (e) pairSeen(e);
}
/** Closes the card in the 3D view, and takes the green marker of the clicked spot away. */
function shut3d() { asking++; info3d(); view3d?.unmark(); }
function close3d() {
  opening++; asking++;
  if (view3d) view3d.free();
  view3d = null;
  $("view3d").hidden = true;
  $("open3d").disabled = false;
  $("open-stl").disabled = $("open-puzzle").disabled = true;
  print3d(false);
  if ($("puzzle").open) $("puzzle").close();
  info3d();
  if (patch) sharp?.draw();
  sharpLook();                                             // what the flat map shows is in view again
}
/** The panel that makes an STL file of the land for a 3D printer. */
let followStretch = null;                                  // moves the panel's slider along with the view's
async function print3d(on) {
  followStretch = null;
  const v = view3d, d = current;
  if (on && v) {
    try {
      const m = await import("/static/stl.js?v=3");
      if (v !== view3d) return;
      asking++; info3d();
      const name = titleOf(d);
      $("stl").hidden = false;
      $("open-stl").setAttribute("aria-expanded", true);
      const go = await m.panel($("stl").querySelector("div"), { ...v.land(), most: 5, stretched: (k) => { v.height(k); $("tall3d").value = k; }, name, credit: "K5OHY HF Terrain Lab", file: `${name.normalize("NFD").replace(/[^\w]+/g, "-").toLowerCase()}` });
      if (v === view3d && !$("stl").hidden) followStretch = go;
      return;
    } catch (e) { console.error(e); on = false; }
  } else on = false;
  $("stl").hidden = !on;
  $("open-stl").setAttribute("aria-expanded", on);
}
$("open-stl").onclick = () => ($("houses3d").checked ? puzzle3d("one") : print3d($("stl").hidden));      // only the puzzle maker can print buildings
$("get-stl").onclick = async () => { if (!view3d) await $("open3d").onclick(); if ($("houses3d").checked) puzzle3d("one"); else print3d(true); };
/** The puzzle maker, over the whole page. */
let puzzle = null;
async function puzzle3d(type) {
  const v = view3d, d = current, box = $("puzzle");
  if (!v || box.open) return;
  print3d(false); asking++; info3d();
  box.replaceChildren(el("p", "", "Opening…")); box.showModal();
  try {
    const m = await import("/static/puzzle.js?v=3"), town = $("houses3d").checked && houses?.id === d.id ? houses : null, name = titleOf(d);
    if (v !== view3d || !box.open) return;
    puzzle = m.open(box, { ...v.land(), name, houses: town?.list, credit: "K5OHY HF Terrain Lab" + (town ? `. ${town.credit}` : ""), file: name.normalize("NFD").replace(/[^\w]+/g, "-").toLowerCase() }, { get: () => store.get("puzzle"), set: (x) => store.set("puzzle", x) }, () => box.close(), type);
  } catch (e) { console.error(e); if (box.open) box.close(); alertLine("The puzzle maker couldn't be opened."); }
}
$("puzzle").onclose = () => { puzzle?.free(); puzzle = null; };
$("open-puzzle").onclick = () => puzzle3d();
$("get-puzzle").onclick = async () => { if (!view3d) await $("open3d").onclick(); puzzle3d(); };
/** Score a place someone clicked and hand its details to show(element, spot), first a note that it's being worked out. */
async function askSpot(d, lat, lon, show, title = "This spot") {
  const no = ++asking, wait = el("div");
  wait.className = "hud";
  wait.append(el("h3", "", "Working out this spot…"), el("div", "hud-at", `${lat.toFixed(5)}, ${lon.toFixed(5)}`));
  show(wait);
  let e, s = null;
  try { s = await api(`/api/area/${d.id}/spot?lat=${lat}&lon=${lon}`); e = popup(d, s, title); } catch (err) {
    e = el("div", "hud"); e.append(el("h3", "", "No score here"), el("div", "", err instanceof TypeError ? "The app isn't answering. Is it still running?" : err.message));
  }
  if (no === asking && current === d) show(e, s);
}
const ask3d = (d, q) => bare(d) ? (asking++, info3d(heightCard(d, q.lat, q.lon, q.m))) : askSpot(d, q.lat, q.lon, (e, s) => { info3d(e); if (view3d && e.childNodes[0].textContent !== "Working out this spot…") { view3d.say(s ? `This spot: ${sign(score(s))} dB` : "No score"); last3d = s && { s, title: "This spot", free: true }; } });
map.on("click", (e) => {                                   // the same on the flat map, once an area is finished
  const d = current;
  if (!d || mode || !outline.getBounds().contains(e.latlng)) return;
  const p = L.popup({ minWidth: 230 }).setLatLng(e.latlng).openOn(map);
  const { lat, lng } = e.latlng;
  if (bare(d)) { p.setContent("Reading the height…"); api(`/api/elevation?lat=${lat}&lon=${lng}`).then((q) => { const c = heightCard(d, lat, lng, q.m); p.setContent(c); pairSeen(c); }, (x) => p.setContent(x.message)); return; }
  askSpot(d, lat, lng, (c) => { p.setContent(c); pairSeen(c); });
});
$("open3d").onclick = async () => {
  const d = current, no = ++opening;
  $("open3d").disabled = true;
  $("view3d").hidden = false;
  $("note3d").textContent = "Building the 3D view…";
  $("scores3d").checked = land; $("sat3d").checked = false;
  try {
    const m = await import("/static/area3d.js?v=20");
    const v = await m.open($("view3d"), d, { color, sota: SOTA, looked: (...seen) => sharp?.look(...seen), ...look3(d, shown), keep: $("comp"), turn: turned, label: (q) => (bare(d) ? `${Math.round(q.m * 3.28084).toLocaleString()} ft` : q.db === null ? "Working…" : `About ${sign(q.db)} dB`), pick: (q) => { if (q.spot) { asking++; info3d(popup(d, q.spot, q.title)); last3d = { s: q.spot, title: q.title }; } else if (q.summit) { asking++; info3d(summitCard(d, q.summit, null)); } else if (q.sea) seaCard(d, q.sea, (e, s) => { info3d(e); last3d = s && { s, title: e.firstChild.textContent }; }); else { last3d = null; ask3d(d, q); } } });
    if (no !== opening) { v.free(); return; }
    view3d = v;
    if (pair) pairDraw();
    if (patch) v.finer(patch);
    globe(d);
    $("open-stl").disabled = $("open-puzzle").disabled = false;
    $("tall3d").value = v.auto;
    if (again3) { $("tall3d").value = again3.tall; v.height(again3.tall); v.eye(again3); if (again3.look) v.look(...again3.look); again3 = null; }
    if (!land) v.scores(false);
    if (tops) v.zones(tops.list.filter((p) => p.rings).map((p) => p.rings));
    if (trails || rated) v.trails(trails?.m, trails?.data, bands3());
    $("note3d").textContent = moves();
    if (houses?.id === d.id && $("houses3d").checked) { v.height(1); $("tall3d").value = 1; v.buildings(houses.list); } else $("houses3d").checked = false;
    if (store.get("photo") ?? (d.mode !== "full" || !!d.parts)) { $("sat3d").checked = true; photo3d(); }
  } catch (e) {
    if (no !== opening) return;
    close3d();
    alertLine(`The 3D view couldn't be opened. ${e.message}`);
  }
};
$("close3d").onclick = close3d;
$("add-scores").onclick = () => {
  const e = el("div", "hud pick");
  asking++;
  e.append(el("h3", "", "Add radio scores"), el("p", "", "Click the land where you'd like to know the best spots. Then pick how far around it to score."), doIt("Score the whole map", "Shows the time and settings first", () => $("score-it").onclick()));
  info3d(e);
};
$("north3d").onclick = () => { asking++; info3d(); view3d?.north(); };
$("tall3d").oninput = () => { view3d?.height(Number($("tall3d").value)); followStretch?.(); };
$("sat3d").onchange = () => { store.set("photo", $("sat3d").checked); photo3d(); };
async function photo3d() {
  if (!view3d) return;
  $("note3d").textContent = "Getting the photo…";
  try { await view3d.satellite($("sat3d").checked); $("note3d").textContent = $("sat3d").checked ? "Imagery © Esri, Maxar, Earthstar Geographics" : moves(); }
  catch { $("sat3d").checked = false; $("note3d").textContent = "The satellite photo couldn't be loaded."; }
}
document.addEventListener("keydown", (e) => { if (e.key === "Escape" && pair && !mode && !document.querySelector("dialog[open]")) pairStop(); else if (e.key === "Escape" && !$("view3d").hidden && !document.querySelector("dialog[open]")) { if ($("info3d").hidden) close3d(); else shut3d(); } });

/** Back to picking land, with nothing picked. */
function fresh() { close3d(); map.closePopup(); current = null; showTrails(false); showRated(false); showSummits(false); clear(); setPlace([], null); fail(); show("setup"); if (mode) draw(mode); else landSay(); times(null); $("plan").textContent = ""; $("go").disabled = true; }
$("new").onclick = $("unpick").onclick = fresh;
$("score-it").onclick = () => {                            // the same land again, this time with scores
  const d = current;
  close3d(); current = null; showTrails(false); showSummits(false); marked(d);
  if (S.park?.id.includes("/")) S.park = null;             // the land that was mapped, not only the summit's zone
  show("setup"); landSay(); setMake("full");
};

function save(name, type, text) {
  const a = el("a");
  a.href = URL.createObjectURL(new Blob([text], { type }));
  a.download = name; a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 5000);
}
const all = (d) => [...leaders(d).best.map((s, i) => [`Best ${i + 1}`, s]), ...leaders(d).worst.map((s, i) => [`Avoid ${i + 1}`, s]),
  ...(rated?.best?.road || []).map((s, i) => [`By car ${i + 1}`, s]), ...(rated?.best?.trail || []).map((s, i) => [`On foot ${i + 1}`, s]), ...ranked().filter((q) => q.s).map((q) => [`SOTA ${q.p.id}`, q.s])];
$("csv").onclick = () => {
  const d = current, T = d.targets;
  const rows = [["Spot", "Latitude", "Longitude", "Average dB vs flat", "Could be off by dB", ...T.map((t) => `${NAMES[t.id]} dB`), "Ground ft", "Elevation source"],
    ...all(d).map(([n, s]) => [n, s.lat, s.lon, s.db, s.off_db ?? "", ...T.map((t) => s.each[t.id]), s.ground_ft, d.sources.find((x) => x.id === s.source)?.name ?? ""])];
  save(`terrain-spots-${d.id}.csv`, "text/csv", rows.map((r) => r.join(",")).join("\n") + "\n");
};
$("gpx").onclick = () => {
  const d = current;
  save(`terrain-spots-${d.id}.gpx`, "application/gpx+xml", `<?xml version="1.0" encoding="UTF-8"?>\n<gpx version="1.1" creator="HF Terrain Lab" xmlns="http://www.topografix.com/GPX/1/1">\n`
    + all(d).map(([n, s]) => `<wpt lat="${s.lat}" lon="${s.lon}"><name>${n} (${sign(score(s))} dB)</name></wpt>`).join("\n") + "\n</gpx>\n");
};

const titles = new Map();                                  // what the saved maps are called, by id
const titleOf = (d) => titles.get(d.id) || d.name || sizeText(d.km2);
let asked = 0;                                             // how often the list was read again for names still being looked up
async function list() {
  const j = await api("/api/area");
  titles.clear(); for (const a of j.saved) titles.set(a.id, a.title);
  if (current) $("res-title").textContent = titleOf(current);
  clearTimeout(list.again);
  if (!j.saved.some((a) => a.naming)) asked = 0;
  else if (asked++ < 20) list.again = setTimeout(() => ($("saved").querySelector("input") ? 0 : list().catch(() => {})), 2500);      // not while a name is being typed
  $("saved-card").hidden = !j.saved.length;
  maps = j.saved; savedRows();
  return j;
}
let maps = [];                                             // the saved maps, as the server lists them
/** The saved maps that fit the search, in the chosen order. */
function savedRows() {
  const q = $("saved-find").value.trim().toLowerCase(), by = { made: (a, b) => b.made - a.made, old: (a, b) => a.made - b.made, name: (a, b) => (a.title || "~").localeCompare(b.title || "~", undefined, { numeric: true }), size: (a, b) => b.km2 - a.km2, best: (a, b) => (b.best ?? -999) - (a.best ?? -999) }[$("saved-sort").value];
  $("saved-count").textContent = `(${maps.length})`;
  $("saved-tools").hidden = maps.length < 4;
  const found = maps.filter((a) => !q || `${a.title} ${a.band}`.toLowerCase().includes(q)).sort(by);
  $("saved").dataset.none = maps.length ? "No saved map by that name." : "";
  $("saved").replaceChildren(...found.map((a) => {
    const li = el("li"), b = el("button", "open"), x = el("button", "btn small", "Delete"), r = el("button", "btn small", "Rename");
    b.append(el("b", "", a.title || sizeText(a.km2)), el("small", "", `${a.title ? `${sizeText(a.km2)} · ` : ""}${new Date(a.made * 1000).toLocaleString([], { dateStyle: "medium", timeStyle: "short" })} · ${a.best === null ? "3D map" : `${a.mode === "sota" ? "SOTA, " : ""}${a.band}, ${a.height_ft} ft · best ${sign(a.best)} dB`}`));
    b.onclick = async () => {
      if (polling) return;
      const d = await api("/api/area/" + a.id);
      map.closePopup(); if (mode) draw(mode); clear(); outline.setLatLngs(d.ring); marked(d);
      const [w, s, e, n] = d.bounds;
      map.fitBounds([[s, w], [n, e]], { padding: [30, 30] });
      paint(d); result(d);
    };
    x.onclick = async () => {                              // a second press deletes, so one slip doesn't
      if (x.textContent === "Delete") { x.textContent = "Sure?"; setTimeout(() => { x.textContent = "Delete"; }, 4000); return; }
      await api("/api/area/" + a.id, null, "DELETE"); list();
    };
    r.onclick = () => {
      const f = el("form", "rename"), i = el("input"), ok = el("button", "btn small primary", "Save"), no = el("button", "btn small", "Cancel");
      i.value = a.title; i.maxLength = 80; i.placeholder = "A name for this map"; i.setAttribute("aria-label", "Name of this map"); no.type = "button";
      no.onclick = () => list();
      i.onkeydown = (e) => { if (e.key === "Escape") { e.stopPropagation(); list(); } };
      f.onsubmit = async (e) => { e.preventDefault(); try { await api(`/api/area/${a.id}/name`, { name: i.value }); list(); } catch (x2) { i.setCustomValidity(x2.message); i.reportValidity(); i.oninput = () => i.setCustomValidity(""); } };
      f.append(i, ok, no); li.replaceChildren(f); i.focus(); i.select();
    };
    li.append(b, r, x);
    return li;
  }));
}
$("saved-find").oninput = savedRows;
$("saved-sort").value = store.get("sort") || "made"; if (!$("saved-sort").value) $("saved-sort").value = "made";
$("saved-sort").onchange = () => { store.set("sort", $("saved-sort").value); savedRows(); };
for (const id of ["saved-card", "layers-box", "more-spots", "more"]) { $(id).open = store.get("open." + id) === true; $(id).ontoggle = () => store.set("open." + id, $(id).open); }

// ------------------------------------------------------------------ the start window and the guide
document.querySelectorAll("dialog").forEach((d) => {
  d.querySelectorAll("[data-close]").forEach((b) => { b.onclick = () => d.close(); });
  d.addEventListener("click", (e) => { if (e.target === d) d.close(); });      // beside the window
});
$("guide-open").onclick = () => $("guide").showModal();
$("tour-open").onclick = () => { if (!polling) fresh(); tour(); };
$("hello-guide").onclick = () => { $("hello").close(); $("guide").showModal(); };
$("hello-off").onchange = () => store.set("hello", !$("hello-off").checked);
/** Shows the Grand Canyon, so there's something to turn around without picking anything. */
async function example() {
  fresh();
  setRing(square(L.latLng(36.05, -112.2), L.latLng(36.2, -112.02)));
  map.fitBounds(outline.getBounds(), { padding: [30, 30] });
  await start("map");
}
{
  const add = (title, text, go) => { const b = el(go ? "button" : "a"); b.append(el("b", "", title), el("small", "", text)); if (go) b.onclick = () => { $("hello").close(); go(); }; else b.href = "/"; return b; };
  $("starts").append(add("Show me an example", "The Grand Canyon, in a few seconds.", example), add("Pick my own land", "Three quick tips, then you're off.", tour), add("Check one spot", "Full charts for one antenna at one place."));
  $("starts").firstChild.autofocus = true;                 // else the browser picks the Close button
}

// ------------------------------------------------------------------ short tips: on the first visit, and beside what you point at
function tour() {
  const steps = [["#map", "Click anywhere on the map", "A little window offers what to make there. Blue dots are parks with a ready-made 3D map."], ["#find", "Or search", "A park, a summit, a town, or GPS coordinates you copied."], ["#tour-open", "That's it", "Your finished maps collect here in the sidebar. This link shows the tips again."]];
  document.querySelector(".tour")?.remove();
  const box = el("div", "tour"), n = el("small"), h = el("b"), p = el("p"), row = el("div", "row-inline"), next = el("button", "btn small primary"), skip = el("button", "btn small", "Skip");
  box.setAttribute("role", "dialog"); box.setAttribute("aria-label", "Tips");
  let i = 0;
  const place = () => {
    const [at, title, text] = steps[i], r = document.querySelector(at).getBoundingClientRect(), wide = 290;
    h.textContent = title; p.textContent = text; n.textContent = `${i + 1} of ${steps.length}`; next.textContent = i < steps.length - 1 ? "Next" : "Got it"; skip.hidden = i === steps.length - 1;
    const mid = at === "#map", up = !mid && r.top > innerHeight / 2;
    box.className = "tour" + (mid ? "" : up ? " up" : " down");
    box.style.left = `${Math.max(12, Math.min(innerWidth - wide - 12, mid ? r.left + r.width / 2 - wide / 2 : r.left))}px`;
    box.style.top = up ? "" : `${mid ? r.top + Math.min(r.height * .3, 220) : r.bottom + 14}px`; box.style.bottom = up ? `${innerHeight - r.top + 14}px` : "";
    next.focus();
  };
  const done = () => { box.remove(); removeEventListener("resize", place); };
  next.onclick = () => { if (++i < steps.length) place(); else done(); };
  skip.onclick = done; box.onkeydown = (e) => { if (e.key === "Escape") { e.stopPropagation(); done(); } };
  row.append(next, skip, n); box.append(h, p, row); document.body.append(box);
  addEventListener("resize", place); place();
}
{
  const tip = el("div", "tip"); let soon = null;
  tip.hidden = true; tip.id = "tip"; tip.setAttribute("role", "tooltip"); document.body.append(tip);
  const hide = () => { clearTimeout(soon); tip.hidden = true; };
  document.addEventListener("pointerover", (e) => {
    const t = e.target.closest?.("[data-tip]"); hide();
    if (!t || e.pointerType === "touch") return;
    soon = setTimeout(() => {
      const r = t.getBoundingClientRect(); tip.textContent = t.dataset.tip; tip.hidden = false;
      tip.style.left = `${Math.max(8, Math.min(innerWidth - tip.offsetWidth - 8, r.left))}px`; tip.style.top = `${r.bottom + 6 + tip.offsetHeight > innerHeight ? r.top - tip.offsetHeight - 6 : r.bottom + 6}px`;
    }, 450);
  });
  document.addEventListener("pointerdown", hide, true);
}

(async () => {
  try {
    const o = await api("/api/options");
    if (!o.area) {
      polling = "none";                                    // nothing to click or search for here
      $("setup").replaceChildren(el("h2", "", "Not available here"), el("p", "caption", "Analyzing a whole area only works in the copy of HF Terrain Lab that runs on your own computer. If this is that copy, run setup.sh again."));
      return;
    }
    if (o.version) $("version").textContent = `Version ${o.version}`;
    $("band").replaceChildren(...o.bands.map((b) => new Option(b, b)));
    $("band").value = S.band; landSay();
    const j = await list();
    if (j.running) follow(j.running); else if (store.get("hello") !== false) $("hello").showModal();
  } catch (e) { fail(e); }
})();

/** The settings beside the map can be folded away, for a bigger map. */
function side(on) {
  document.querySelector(".area-body").classList.toggle("folded", !on);
  const text = on ? "Hide the sidebar" : "Show the sidebar";
  $("fold").title = text; $("fold").setAttribute("aria-label", text); $("fold").setAttribute("aria-expanded", on);
  map.invalidateSize({ pan: false });
}
$("fold").onclick = () => { const on = document.querySelector(".area-body").classList.contains("folded"); store.set("side", on); side(on); };
if (store.get("side") === false) side(false);
