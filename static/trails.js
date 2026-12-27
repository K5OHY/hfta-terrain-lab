// Trails, camping areas, peaks and water for a map or 3D view, asked live from OpenStreetMap's Overpass servers.
// The same file is in POTA Terrain (trails.js) and HF Terrain Lab (static/trails.js): change both together.

const SERVERS = ['https://overpass-api.de/api/interpreter', 'https://overpass.private.coffee/api/interpreter'];
const KEEP = 30 * 864e5, SHELF = 'trails-1';     // an answer is good for a month, kept by the browser so that looking again doesn't ask again
export const CREDIT = 'Trails, camps and peaks © OpenStreetMap contributors';

// Hiking routes by their members' ids, then the paths themselves, then the places. "!~" also lets through what has no such tag.
const QUERY = `[out:json][timeout:40][bbox:{box}];
relation[route~"^(hiking|foot)$"];out body qt;
(way[highway~"^(path|footway|bridleway|steps)$"][footway!~"^(sidewalk|crossing|traffic_island)$"][access!~"^(private|no)$"];
way[highway=track][access!~"^(private|no)$"];);out tags geom qt;
(nwr[tourism~"^(camp_site|camp_pitch|caravan_site|wilderness_hut|alpine_hut|viewpoint)$"][access!~"^(private|no)$"];
node[natural=peak];node[natural=spring][name];nwr[highway=trailhead];
nwr[amenity~"^(shelter|drinking_water)$"][shelter_type!~"^(public_transport|picnic_shelter)$"][access!~"^(private|no)$"];);out tags center qt;`;

const KIND = {
  camp: {say: 'Camping', color: '#7ee08a', icon: 'M8 2 15 14H9.8L8 10.6 6.2 14H1Z'},
  hut: {say: 'Shelter', color: '#7ee08a', icon: 'M8 2 15 8H13V14H9.6V10H6.4V14H3V8H1Z'},
  peak: {say: 'Peak', color: '#ffffff', icon: 'M8 2 15 14H1Z'},
  trailhead: {say: 'Trailhead', color: '#ffe45c', icon: 'M7 1H9V3H13L15 5.5 13 8H9V15H7V8H2V3H7Z'},
  water: {say: 'Water', color: '#74c7ff', icon: 'M8 1C11 5.5 13 7.8 13 10.2A5 5 0 0 1 3 10.2C3 7.8 5 5.5 8 1Z'},
  view: {say: 'Viewpoint', color: '#e6c7ff', icon: 'M8 3C12 3 15 8 15 8S12 13 8 13 1 8 1 8 4 3 8 3ZM8 5.5A2.5 2.5 0 1 0 8 10.5 2.5 2.5 0 0 0 8 5.5Z'},
  trail: {say: 'Trail', color: '#ffe45c', icon: ''},
};

const kindOf = t => ({camp_site: 'camp', camp_pitch: 'camp', caravan_site: 'camp', wilderness_hut: 'hut', alpine_hut: 'hut', viewpoint: 'view'})[t.tourism]
  || (t.natural === 'peak' ? 'peak' : t.natural === 'spring' || t.amenity === 'drinking_water' ? 'water' : t.highway === 'trailhead' ? 'trailhead' : t.amenity === 'shelter' ? 'hut' : null);

const M = 111320, apart = (a, b, c, d) => Math.hypot((a - c) * M, (b - d) * M * Math.cos(a * Math.PI / 180));
const long = l => l.reduce((s, p, i) => i ? s + apart(...l[i - 1], ...p) : 0, 0);

/** {trails: [{name, track, route, line: [[lat, lon]]}], places: [{kind, name, lat, lon, ft, sota}]} from the servers' answer. */
export function read(elements) {
  const routes = new Map(), trails = [], all = [];
  for (const e of elements) if (e.type === 'relation' && e.members && e.tags?.route) for (const m of e.members) if (m.type === 'way' && !routes.has(m.ref)) routes.set(m.ref, e.tags.name || e.tags.ref || '');
  for (const e of elements) {
    const t = e.tags || {};
    if (e.type === 'way' && e.geometry) { trails.push({name: t.name || routes.get(e.id) || '', track: t.highway === 'track', route: routes.has(e.id), line: e.geometry.map(p => [p.lat, p.lon])}); continue; }
    const kind = kindOf(t), at = e.center || e; if (!kind || at.lat === undefined || e.members && t.route) continue;
    const m = parseFloat(String(t.ele ?? '').replace(',', '.'));
    all.push({kind, name: t.name || '', lat: at.lat, lon: at.lon, ft: kind === 'peak' && m > 0 ? Math.round(m * 3.28084) : null, sota: kind === 'peak' && t['communication:amateur_radio:sota'] || ''});
  }
  // A campground is often mapped as its outline, its loops and every pitch: one sign each is enough.
  all.sort((a, b) => !!b.name - !!a.name);
  const places = [];
  for (const p of all) if (!places.some(q => q.kind === p.kind && apart(p.lat, p.lon, q.lat, q.lon) < (p.name ? p.name === q.name ? 500 : 0 : p.kind === 'camp' ? 400 : 60))) places.push(p);
  return {trails, places};
}

/** What is inside [west, south, east, north]. Fails with an error to show when no server answers. */
export async function load([w, s, e, n]) {
  const box = [s, w, n, e].map(v => v.toFixed(4)).join(','), body = 'data=' + encodeURIComponent(QUERY.replace('{box}', box));
  const shelf = await globalThis.caches?.open(SHELF).catch(() => null), key = `https://trails.invalid/${box}`, old = await shelf?.match(key);
  if (old && Date.now() - old.headers.get('X-Made') < KEEP) return read(await old.json());
  for (const url of SERVERS) {
    try {
      const r = await fetch(url, {method: 'POST', headers: {'Content-Type': 'application/x-www-form-urlencoded'}, body, signal: AbortSignal.timeout(45000)});
      if (!r.ok) throw new Error(`${url} ${r.status}`);
      const j = await r.json(); if (/error/.test(j.remark || '')) throw new Error(j.remark);      // out of time or memory: only a part came
      shelf?.put(key, new Response(JSON.stringify(j.elements), {headers: {'X-Made': Date.now()}})).catch(() => {});
      return read(j.elements);
    } catch (x) { console.error(x); }
  }
  if (old) return read(await old.json());
  throw new Error('The trail map is busy or can\'t be reached. Try again in a minute.');
}

/** Draw the trails on a canvas. xy(lat, lon): its point there. size: line width. */
export function draw(g, {trails}, xy, size) {
  const path = l => { g.beginPath(); for (const [a, o] of l) g.lineTo(...xy(a, o)); };
  g.save(); g.lineJoin = g.lineCap = 'round';
  for (const [track, width, color] of [[true, 1.9, '#0a1218b0'], [false, 2.4, '#0a1218d0'], [true, .8, '#e3c08f'], [false, 1.15, '#ffe45c']]) {
    g.strokeStyle = color;
    for (const t of trails) if (t.track === track) { g.lineWidth = size * width * (t.route ? 1.35 : 1); path(t.line); g.stroke(); }
  }
  g.restore();
}

/** The names worth a sign, most useful first: camps and shelters, then peaks by height, the longest named trails and the rest. */
export function signs({trails, places}, most = 60) {
  const named = new Map();
  for (const t of trails) if (t.name && !t.track) { const q = named.get(t.name) || named.set(t.name, {far: 0, best: 0}).get(t.name), l = long(t.line); q.far += l; if (l > q.best) { q.best = l; q.line = t.line; } }
  const T = [...named].filter(([, q]) => q.far > 300).sort((a, b) => b[1].far - a[1].far).slice(0, 14).map(([name, q]) => { const [lat, lon] = q.line[q.line.length >> 1]; return {kind: 'trail', name, lat, lon}; });
  const of = (...k) => places.filter(p => k.includes(p.kind)), up = (a, b) => !!b.name - !!a.name || (b.ft || 0) - (a.ft || 0);
  return [...of('camp', 'hut').slice(0, 25), ...of('peak').filter(p => p.name || p.sota).sort(up).slice(0, 16), ...T, ...of('trailhead').slice(0, 10), ...of('water').slice(0, 12), ...of('view').slice(0, 8)].slice(0, most);
}
export const title = p => (p.name || KIND[p.kind].say) + (p.ft ? ` ${p.ft.toLocaleString('en-US')} ft` : '') + (p.sota ? ` (SOTA ${p.sota})` : '');

/** The sign itself: an icon, with the name beside it for all but unnamed water and viewpoints. */
export function sign(p) {
  const e = document.createElement('b'), k = KIND[p.kind]; e.className = 'sign ' + p.kind; e.style.setProperty('--k', k.color); e.title = `${k.say}: ${title(p)}`;
  if (k.icon) e.innerHTML = `<svg viewBox="0 0 16 16" width="13" height="13" aria-hidden="true"><path fill="currentColor" fill-rule="evenodd" d="${k.icon}"/></svg>`;
  if (p.name || p.sota || p.kind === 'camp') e.append(title(p)); return e;
}

/** Signs over a 3D view. place(at, taken): at(sign) gives its point {x, y} on the screen or null, taken lists boxes [x, y, half width, height] to stay off. */
export function board(box, list) {
  const all = list.map(p => { const e = sign(p); e.style.visibility = 'hidden'; box.append(e); return {p, e, half: 0, on: false}; });
  return {
    list: all,
    place(at, taken) {
      const put = [...taken];
      for (const s of all) {
        const q = at(s); s.half ||= s.e.offsetWidth / 2 + 3;
        const on = !!q && !put.some(([x, y, half, h]) => Math.abs(q.x - x) < half + s.half && q.y > y - h && q.y - 22 < y);
        if (on) { put.push([q.x, q.y, s.half, 24]); s.e.style.transform = `translate(-50%,-100%) translate(${q.x}px,${q.y}px)`; }
        if (on !== s.on) { s.on = on; s.e.style.visibility = on ? '' : 'hidden'; }
      }
    },
    free() { for (const s of all) s.e.remove(); },
  };
}

/** What is closest to a spot, in words, or '': "On Tejas Trail. Camping: Pine Top, 0.6 mi." */
export function near({trails, places}, lat, lon) {
  let t = null, far = 1610; const k = Math.cos(lat * Math.PI / 180), out = [];
  for (const q of trails) for (let i = 1; i < q.line.length; i++) {
    const [a, b] = q.line[i - 1], [c, d] = q.line[i], x = (b - lon) * k, y = a - lat, u = (d - b) * k, v = c - a, f = Math.min(1, Math.max(0, -(x * u + y * v) / (u * u + v * v || 1))), m = Math.hypot(x + f * u, y + f * v) * M;
    if (m < far) { far = m; t = q; }
  }
  const mi = m => m < 160 ? `${Math.max(10, Math.round(m * .328084) * 10)} ft` : `${(m / 1609.34).toFixed(1)} mi`;
  if (t) { const n = t.name || (t.track ? 'a dirt track' : 'a trail'); out.push(far < 25 ? `On ${n}.` : `${mi(far)} from ${n}.`); }
  const c = places.filter(p => p.kind === 'camp' || p.kind === 'hut').map(p => [apart(lat, lon, p.lat, p.lon), p]).sort((a, b) => a[0] - b[0])[0];
  if (c && c[0] < 8047) out.push(`${KIND[c[1].kind].say}${c[1].name ? `: ${c[1].name}` : ''}, ${mi(c[0])} away in a straight line.`);
  return out.join(' ');
}
