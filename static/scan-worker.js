// Reads laser scan tiles beside the page. In: {box: [x0, y0, x1, y1] in web map meters, nx, ny, urls}; out: {done: 1} for each tile, then {top, low}: the highest point and the lowest ground point in each cell, or {error}.
importScripts("vendor/laz-perf/laz-perf.js");
const LOW = 7, ready = createLazPerf({ locateFile: (f) => new URL(`vendor/laz-perf/${f}`, self.location.href).href });
const get = async (url) => { const r = await fetch(url, { signal: AbortSignal.timeout(40000) }); if (!r.ok) throw new Error(`${url} ${r.status}`); return new Uint8Array(await r.arrayBuffer()); };
onmessage = async ({ data: { box, nx, ny, urls } }) => {
  try {
    const L = await ready, top = new Float32Array(nx * ny).fill(-1e9), low = new Float32Array(nx * ny).fill(1e9), kx = nx / (box[2] - box[0]), ky = ny / (box[3] - box[1]);
    const read = (b) => {
      const d = new DataView(b.buffer), at = L._malloc(b.length), z = new L.LASZip(); L.HEAPU8.set(b, at); z.open(at, b.length);
      const n = z.getCount(), kind = z.getPointFormat() & 63, spot = L._malloc(z.getPointLength()), [sx, sy, sz, ox, oy, oz] = [0, 1, 2, 3, 4, 5].map((i) => d.getFloat64(131 + 8 * i, true)), cl = spot + (kind < 6 ? 15 : 16), mask = kind < 6 ? 31 : 255;
      for (let i = 0; i < n; i++) {
        z.getPoint(spot); const H = L.HEAP32, p = spot >> 2, a = Math.floor((H[p] * sx + ox - box[0]) * kx), c = Math.floor((box[3] - H[p + 1] * sy - oy) * ky);
        if (a < 0 || c < 0 || a >= nx || c >= ny) continue;
        const k = L.HEAPU8[cl] & mask; if (k === LOW) continue;                                                              // "high noise" stays: the roofs of towers are often marked so, and scan.js takes single birds out
        const h = H[p + 2] * sz + oz, q = c * nx + a; if (h > top[q]) top[q] = h; if (k === 2 && h < low[q]) low[q] = h;
      }
      z.delete(); L._free(spot); L._free(at);
    };
    let i = 0;
    await Promise.all(Array.from({ length: 5 }, async () => { while (i < urls.length) { const u = urls[i++]; read(await get(u).catch(() => get(u))); postMessage({ done: 1 }); } }));
    postMessage({ top, low }, [top.buffer, low.buffer]);
  } catch (e) { console.error(e); postMessage({ error: String(e.message || e) }); }
};
