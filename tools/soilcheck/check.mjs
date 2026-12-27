// Does static/soil.js give the same ground constants as K5OHY's Ground Constants page? Live USDA lookups.
//   node tools/soilcheck/check.mjs path/to/Ground_Constants/index.html
import { readFileSync, writeFileSync, mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { pathToFileURL } from "node:url";

const page = readFileSync(process.argv[2], "utf8");
const from = page.indexOf("const SDA ="), to = page.indexOf("/* ---------- SoilGrids");
const site = page.slice(page.indexOf("function unitValue("), page.indexOf("/* ---------- salt water (OpenStreetMap"));
const dir = mkdtempSync(join(tmpdir(), "soil-"));
writeFileSync(join(dir, "page.mjs"), page.slice(from, to) + site + "\nexport { sdaFetch, buildQuery, buildComponents, unitValue, siteValue };\n");
writeFileSync(join(dir, "ours.mjs"), readFileSync(new URL("../../static/soil.js", import.meta.url)));
const P = await import(pathToFileURL(join(dir, "page.mjs"))), O = await import(pathToFileURL(join(dir, "ours.mjs")));

const SPOTS = { "Midland TX": [31.99, -102.08], "Big Spring TX": [32.2268, -101.4886], "Danbury CT": [41.43889, -73.40383], "Iowa farm": [42.03, -93.75],
  "Nebraska Sandhills": [42.2, -101.4], "Everglades": [25.6, -80.75], "Great Salt Lake edge": [40.75, -112.6], "Smokies": [35.6, -83.5],
  "Galveston beach": [29.2736, -94.813], "White Sands": [32.8, -106.27], "Central Park NY": [40.7829, -73.9654], "Kansas": [38.5, -98.5] };
let worst = 0;
for (const [name, [lat, lon]] of Object.entries(SPOTS)) {
  const found = await O.soilAt(lat, lon);
  if (!found) { console.log(name, "nothing in the survey"); continue; }
  if (found.nearby) { console.log(name, "nearby soils,", found.samples.length, "spots within", found.nearby, "km", O.groundConstants(found, "dry", 14.1)); continue; }
  const comps = P.buildComponents(await P.sdaFetch(P.buildQuery(lat, lon)));
  for (const [k] of O.MOISTURE) for (const f of [7.1, 14.1, 28.4]) {
    const a = O.groundConstants(found, k, f), b = P.siteValue({ samples: [{ comps, dist: 0 }] }, k, f);
    worst = Math.max(worst, Math.abs(a.sig / b.sig - 1), Math.abs(a.eps / b.eps - 1));
  }
  const d = O.groundConstants(found, "dry", 14.1), w = O.groundConstants(found, "wet", 14.1);
  console.log(`${name}: ${found.name}. 20 m dry ${d.sig.toFixed(1)} mS/m, ${d.eps.toFixed(1)}; wet ${w.sig.toFixed(1)}, ${w.eps.toFixed(1)}`);
}
console.log("largest difference from the page:", (100 * worst).toFixed(6), "%");
process.exit(worst < 1e-9 ? 0 : 1);
