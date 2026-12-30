// Cuts puzzles beside the page, so that it stays quick. In: {no, kind, land, o, tray, bed}; out: {no, all} for each piece, then {no, pieces} or {no, error}.
import Manifold from "./vendor/manifold/manifold.js";
import { cutJigsaw, cutLayers, tray } from "./puzzle-cut.js?v=2";

const ready = Manifold().then((m) => (m.setup(), m));
onmessage = async ({ data: { no, kind, land, o, tray: base } }) => {
  try {
    const M = await ready, pieces = [];
    (kind === "layers" ? cutLayers : cutJigsaw)(M, land, o, (p, _, all) => { pieces.push(p); postMessage({ no, all }); });
    if (base && kind === "jigsaw" && !o.share?.[0]) pieces.push(tray(M, land.size, o, base === "lines"));
    postMessage({ no, pieces }, pieces.flatMap((p) => p.parts.flatMap((q) => [q.v.buffer, q.f.buffer])));
  } catch (e) { console.error(e); postMessage({ no, error: String(e.message || e) }); }
};
