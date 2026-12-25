// The world around one park: an azimuthal map, where every straight line from the middle is a true (great-circle) heading.
// Shared with POTA Terrain (k5ohy.github.io/pota-terrain/azimap.js) so the two sites draw the same map.
// Country shapes in vendor/world.json are from Natural Earth (public domain), as rings of longitude, latitude in tenths of a degree.
const RAD = Math.PI / 180, W = 2048, H = 1024;

/** Heading in degrees and distance in miles from one place to another. */
export function toward([a, o], [b, p]) {
  const x = a * RAD, y = b * RAD, l = (p - o) * RAD;
  return {deg: (Math.atan2(Math.sin(l) * Math.cos(y), Math.cos(x) * Math.sin(y) - Math.sin(x) * Math.cos(y) * Math.cos(l)) / RAD + 360) % 360,
    mi: 3958.8 * Math.acos(Math.max(-1, Math.min(1, Math.sin(x) * Math.sin(y) + Math.cos(x) * Math.cos(y) * Math.cos(l))))};
}

let flat;                                       // the ordinary flat map's pixels, for the US lit up or not
async function world(us) {
  const d = await (flat ??= fetch(new URL('vendor/world.json', import.meta.url)).then(r => { if (!r.ok) throw new Error('world.json'); return r.json(); }).catch(e => { flat = null; throw e; }));
  const c = document.createElement('canvas'); c.width = W; c.height = H; const g = c.getContext('2d', {willReadFrequently: true});
  g.fillStyle = '#101d29'; g.fillRect(0, 0, W, H); g.strokeStyle = '#1b2c39'; g.lineWidth = 1.5;
  for (const [rings, color] of [[d.land, '#4b6472'], [d.us, us ? '#b07c34' : '#5d7a8a']]) {
    g.fillStyle = color; g.beginPath();
    for (const r of rings) { for (let i = 0; i < r.length; i += 2) g[i ? 'lineTo' : 'moveTo']((r[i] + 1800) / 3600 * W, (900 - r[i + 1]) / 1800 * H); g.closePath(); }
    g.fill('evenodd'); g.stroke();
  }
  return g.getImageData(0, 0, W, H).data;
}

/** Draw the world on `canvas`, north up, with [latitude, longitude] in the middle and the far side of the globe at the rim. */
export async function draw(canvas, [a, o], us) {
  const src = await world(us), n = canvas.width, R = n / 2, g = canvas.getContext('2d'), im = g.createImageData(n, n), sa = Math.sin(a * RAD), ca = Math.cos(a * RAD);
  for (let j = 0; j < n; j++) for (let i = 0; i < n; i++) {
    const x = i + .5 - R, y = R - j - .5, r = Math.hypot(x, y); if (r > R) continue;
    const c = r / R * Math.PI, sc = Math.sin(c), cc = Math.cos(c), k = r ? sc / r : 0;
    const la = Math.asin(Math.max(-1, Math.min(1, cc * sa + y * k * ca))), lo = o * RAD + Math.atan2(x * k, cc * ca - y * k * sa);
    const u = ((lo / RAD + 540) % 360) / 360 * W - .5, v = Math.min(H - 1.001, Math.max(0, (90 - la / RAD) / 180 * H - .5)), u0 = Math.floor(u), v0 = Math.floor(v), fu = u - u0, fv = v - v0;
    const p = 4 * (v0 * W + (u0 + W) % W), q = 4 * (v0 * W + (u0 + 1) % W), t = 4 * (j * n + i);
    for (let m = 0; m < 3; m++) im.data[t + m] = (src[p + m] * (1 - fu) + src[q + m] * fu) * (1 - fv) + (src[p + 4 * W + m] * (1 - fu) + src[q + 4 * W + m] * fu) * fv;
    im.data[t + 3] = 255 * Math.min(1, R - r);
  }
  g.putImageData(im, 0, 0);
}
