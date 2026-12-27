// Ground constants at a spot in the US, estimated from the USDA soil survey.
// The calculation is the one from K5OHY's Ground Constants page (https://k5ohy.github.io/Ground_Constants/, MIT license).
// Keep the two in step: same query, same soil model, same weighting. That page explains each step and has more options.
// Estimates from soil data, not measurements. tools/soilcheck compares this file with that page.
const SDA = "https://sdmdataaccess.sc.egov.usda.gov/Tabular/post.rest";
const EPS0 = 8.854e-12, MU0 = 4e-7 * Math.PI;
const WATER = { fresh: { sig: 5, eps: 80 }, salt: { sig: 5000, eps: 81 } };
// texture defaults: sand %, clay %, bulk density, water held at field capacity and at wilting point, CEC
const TEXTURE = { "Sand": [92, 3, 1.60, .08, .03, 3], "Loamy sand": [82, 6, 1.58, .12, .05, 5], "Clay loam": [32, 34, 1.40, .34, .20, 24] };
export const MOISTURE = [["bone", "Bone dry"], ["dry", "Dry"], ["moist", "Moist"], ["wet", "Wet"], ["sat", "Saturated"]];

const clamp = (x, a, b) => Math.max(a, Math.min(b, x));
const num = (v) => { const n = parseFloat(v); return isFinite(n) ? n : null; };

// ---- layers
function soilLayer(h) {
  const clay = h.clay ?? 20, sand = h.sand ?? 40;
  const db = h.db ?? clamp(1.62 - 0.005 * clay, 1.2, 1.75);
  const phi = clamp(1 - db / 2.65, 0.25, 0.65);
  let fc = h.fc ?? clamp(0.05 + 0.0065 * clay + 0.0025 * (100 - sand - clay), 0.05, 0.5);
  let wp = h.wp ?? clamp(0.015 + 0.0045 * clay, 0.01, 0.35);
  fc = Math.min(fc, phi * 0.85); wp = Math.min(wp, fc * 0.9);
  return { top: h.top, bot: h.bot, clay, phi, fc, wp, ece: h.ece ?? 0, cec: h.cec ?? (clay * 0.5 + (h.om ?? 1) * 2) };
}
function organicLayer(h) {
  const phi = 0.8, fc = h.fc ?? 0.55, wp = Math.min(h.wp ?? 0.25, fc * 0.9);
  return { top: h.top, bot: h.bot, clay: 10, phi, fc: Math.min(fc, phi * 0.85), wp, ece: h.ece ?? 0, cec: h.cec ?? 120 };
}
function textureLayer(tex, ece) {
  const [sand, clay, db, fc, wp, cec] = TEXTURE[tex];
  return soilLayer({ top: 0, bot: 200, sand, clay, db, fc, wp, ece, cec });
}
// Parts of a map unit that come without layers but whose name says what they are. Town, pits and the like stay unknown.
function layersFromName(name) {
  const n = (name || "").toLowerCase();
  if (/rock outcrop|bedrock/.test(n)) return [{ top: 0, bot: 200, rock: true }];
  if (/^water|, water|water,/.test(n)) return [{ top: 0, bot: 200, water: /ocean|sea|salt|estuar|tidal|bay/.test(n) ? "salt" : "fresh" }];
  if (/dune|sand/.test(n)) return [textureLayer("Sand", 0)];
  if (/playa|saline|salt/.test(n)) return [textureLayer("Clay loam", 16)];
  if (/badland/.test(n)) return [textureLayer("Clay loam", 0)];
  if (/gravel/.test(n)) return [textureLayer("Loamy sand", 0)];
  return null;
}

// ---- physics
// Water content of a layer in each ground condition, from bone dry to saturated.
function waterContent(L, k) {
  return { bone: Math.max(0.004, 0.4 * L.wp), dry: L.wp, moist: (L.wp + L.fc) / 2, wet: L.fc, sat: Math.max(0.92 * L.phi, L.fc) }[k];
}
function layerConstants(L, k) {
  if (L.water) return WATER[L.water];
  if (L.rock) return { sig: 1.5 * { bone: .5, dry: .7, moist: 1, wet: 1.5, sat: 2 }[k], eps: { bone: 6, dry: 6.5, moist: 7, wet: 8, sat: 9 }[k] };
  const th = waterContent(L, k), phi = L.phi;
  const root = (1 - phi) * Math.sqrt(4.7) + th * Math.sqrt(80) + (phi - th);                      // CRIM mix of grains, water and air
  const pore = Math.max(L.ece, 0.25) * clamp(2 * L.fc / th, 0.8, 4);                             // pore water, dS/m
  const bulk = pore * Math.pow(phi, 1.5 + 0.5 * Math.min(L.clay / 40, 1) - 2) * th * th;         // Archie
  const surface = 0.0033 * L.cec * Math.min(1, th / L.fc);                                       // clay
  return { sig: (bulk + surface) * 100, eps: root * root };
}
function fading(sig, eps, mhz) {     // 1/m
  const w = 2 * Math.PI * mhz * 1e6, e = eps * EPS0, p = sig / 1000 / (w * e);
  return w * Math.sqrt(MU0 * e / 2) * Math.sqrt(Math.sqrt(1 + p * p) - 1);
}
// One soil's layers, weighted by how much of the radio wave reaches each on this frequency. The deepest goes on to 40 m.
function throughLayers(layers, k, mhz) {
  const segs = layers.map((L, i) => ({ top: L.top / 100, bot: i === layers.length - 1 ? 40 : L.bot / 100, p: layerConstants(L, k) }));
  let delta = 3, sig = 0, eps = 0;
  for (let it = 0; it < 6; it++) {
    let ws = 0, s = 0, e = 0;
    for (const g of segs) {
      const w = (delta / 2) * (Math.exp(-2 * g.top / delta) - Math.exp(-2 * g.bot / delta));
      ws += w; s += w * g.p.sig; e += w * g.p.eps;
    }
    sig = s / ws; eps = e / ws;
    delta = clamp(1 / fading(sig, eps, mhz), 0.2, 60);
  }
  return { sig, eps };
}
function unitConstants(parts, k, mhz) {
  let w = 0, s = 0, e = 0;
  for (const c of parts) {
    if (!c.layers) continue;
    const p = throughLayers(c.layers, k, mhz), share = c.pct || 1;
    w += share; s += share * p.sig; e += share * p.eps;
  }
  return w ? { sig: s / w, eps: e / w } : null;
}
// {sig in mS/m, eps} for what soilAt() found. Nearby spots count by 1/distance², with conductivity averaged on a log scale.
export function groundConstants(found, moisture, mhz) {
  let w = 0, ls = 0, e = 0;
  for (const s of found.samples) {
    const u = unitConstants(s.parts, moisture, mhz), wt = 1 / Math.pow(Math.max(s.km, 0.3), 2);
    w += wt; ls += wt * Math.log(u.sig); e += wt * u.eps;
  }
  return { sig: Math.exp(ls / w), eps: e / w };
}

// ---- the survey
function query(lat, lon) {
  return `SELECT mu.mukey, mu.muname, l.areaname, c.cokey, c.compname, c.comppct_r, c.majcompflag,
 h.hzname, h.hzdept_r, h.hzdepb_r, h.sandtotal_r, h.silttotal_r, h.claytotal_r, h.om_r, h.dbthirdbar_r,
 h.wthirdbar_r, h.wfifteenbar_r, h.ec_r, h.cec7_r,
 (SELECT TOP 1 tg.texdesc FROM chtexturegrp tg WHERE tg.chkey = h.chkey AND tg.rvindicator = 'Yes') AS texdesc
FROM mapunit mu
INNER JOIN legend l ON l.lkey = mu.lkey
INNER JOIN component c ON c.mukey = mu.mukey
LEFT JOIN chorizon h ON h.cokey = c.cokey
WHERE mu.mukey IN (SELECT * FROM SDA_Get_Mukey_from_intersection_with_WktWgs84('point(${lon.toFixed(6)} ${lat.toFixed(6)})'))
ORDER BY c.comppct_r DESC, c.cokey, h.hzdept_r`;
}
async function ask(lat, lon) {
  let err;
  for (let go = 0; go < 2; go++) {
    if (go) await new Promise((ok) => setTimeout(ok, 1200));
    try {
      const r = await fetch(SDA, { method: "POST", body: new URLSearchParams({ query: query(lat, lon), format: "JSON+COLUMNNAME" }), signal: AbortSignal.timeout(20000) });
      const text = await r.text();
      if (!r.ok) throw new Error(`HTTP ${r.status}`);
      const [cols, ...rows] = (text.trim() && JSON.parse(text).Table) || [[]];
      return rows.map((row) => Object.fromEntries(cols.map((c, i) => [c, row[i]])));
    } catch (e) { err = e; }
  }
  throw err;
}
// The soils that make up a map unit, with their layers; null if none of it is land with known soil.
export function readUnit(rows) {
  const by = new Map();
  for (const r of rows) {
    if (!by.has(r.cokey)) by.set(r.cokey, { name: r.compname, pct: num(r.comppct_r) || 0, layers: [] });
    if (r.hzdept_r == null) continue;
    const top = num(r.hzdept_r), part = (v) => (num(v) != null ? num(v) / 100 : null), hz = (r.hzname || "").trim(), desc = r.texdesc || "";
    const h = { top, bot: num(r.hzdepb_r) ?? top + 30, sand: num(r.sandtotal_r), clay: num(r.claytotal_r), db: num(r.dbthirdbar_r),
      fc: part(r.wthirdbar_r), wp: part(r.wfifteenbar_r), ece: num(r.ec_r), cec: num(r.cec7_r), om: num(r.om_r) };
    const rock = /bedrock|cemented|indurated/i.test(desc) || /^\d?(R|Cr)\d*$/.test(hz) || /^\d?[BC]\w*km\d*$/.test(hz);
    const organic = /muck|peat|organic|decomposed/i.test(desc) || (/^\d?O[aei]?\d*$/.test(hz) && (h.sand == null || h.clay == null));
    by.get(r.cokey).layers.push(rock ? { top: h.top, bot: h.bot, rock: true } : organic ? organicLayer(h) : soilLayer(h));
  }
  const parts = [...by.values()].map((c) => ({ ...c, layers: c.layers.length ? c.layers : layersFromName(c.name) }));
  return parts.some((c) => c.layers && !c.layers[0].water) ? parts : null;
}

const RINGS_KM = [0.5, 1.5, 4, 10, 25, 60];
const known = new Map();
// {name, nearby, samples: [{km, parts}]} at a spot, or null where the survey has nothing. Throws if the service doesn't answer.
export async function soilAt(lat, lon) {
  const key = `${lat.toFixed(5)},${lon.toFixed(5)}`;
  if (!known.has(key)) known.set(key, find(lat, lon).catch((e) => { known.delete(key); throw e; }));
  return known.get(key);
}
async function find(lat, lon) {
  const rows = await ask(lat, lon);
  const parts = readUnit(rows), name = rows.length ? rows[0].muname : "";
  if (parts) return { name, nearby: 0, samples: [{ km: 0, parts }] };
  // town, a pit, open water or an unmapped strip such as a beach: use the nearest real soils, eight spots at a time, farther and farther out
  const samples = [];
  for (const km of rows.length ? RINGS_KM : RINGS_KM.slice(0, 3)) {     // nothing mapped farther than that: likely outside the survey
    const got = await Promise.allSettled([...Array(8).keys()].map((i) => {
      const b = i * Math.PI / 4;
      return ask(lat + km * Math.cos(b) / 111.32, lon + km * Math.sin(b) / (111.32 * Math.cos(lat * Math.PI / 180)));
    }));
    if (got.every((g) => g.status === "rejected")) throw got[0].reason;
    for (const g of got) { const p = g.value && readUnit(g.value); if (p) samples.push({ km, parts: p }); }
    if (samples.length >= 3 || (samples.length && km >= 4)) return { name, nearby: km, samples };
  }
  return samples.length ? { name, nearby: RINGS_KM.at(-1), samples } : null;
}
