// Plain-language help. Every info icon on the page looks up its text here by data-help,
// so the wording can be changed in one place. Write for someone new to antennas.
"use strict";

const HELP = {
  // setup strip
  location: ["Location", "Where the antenna stands. The tool looks up the real shape of the land from this spot outward. It matters: moving a few hundred feet can change the answer."],
  band: ["Band", "The part of the radio spectrum you'll use, named by its wavelength in meters. 20M is a good all-round choice for long distance. The same hill affects each band differently, so check every band you care about."],
  antenna: ["Antenna", "These are horizontal antennas: wires strung level, and beams with level elements. Pick the closest match to what you have or want. A dipole is a simple wire. The delta loop is fed at the center of the bottom wire; fed at a corner it acts mostly like a vertical, which this page can't check. A Yagi is a beam: more elements focus more signal one way. A vertical depends heavily on the soil and radials under it, so there's only an experimental one, which you can unlock at the end of the list."],
  pba: ["Pseudo-Brewster angle (PBA)", "Part of a vertical's signal bounces off the ground. At this angle the bounce is weakest, because the ground soaks up the most. Above it, the bounce mostly helps. Below it, the bounce cancels more and more of your signal, which is why a vertical over ordinary soil is weak near the horizon. A lower PBA is better for distant stations. Better soil lowers it, and salt water brings it down to about 1° or less. More radials don't change it, because the bounce happens out past them. The line is for flat ground. The blue curve is the one that includes your hills."],
  vertical: ["Base, radials and soil", "Radials are the wires that spread out from the bottom of a vertical. Lying on the ground, more is better, because the soil soaks up power. Raised a few feet, 2 to 4 do nearly as well as 32 on the ground. These are the setups we have antenna models for. The whip is a quarter wave long for the band. Soil matters most of all. Average suits much of the country, very poor means rock, dry sand or city, and very good means rich, damp farmland. In the US you can estimate it from the USDA soil survey instead, and pick how wet the ground is. The results also give the pseudo-Brewster angle (PBA): below it, the bounce off the ground increasingly cancels a vertical's signal. Better soil lowers it, and more radials don't."],
  tower: ["Height above ground", "How high the antenna is above the dirt right below it. It doesn't have to be a tower: a mast, a roof or a tree counts. 2, 3 or 4 means that many identical antennas stacked one above another and fed in phase (together and in step). For a delta loop it's a point about a third of the way up the triangle, and the line under the box says where the wires end up."],
  aim: ["Aim at", "The compass direction to study: 0° is north, 90° east, 180° south, 270° west. A beam points this way. A dipole or delta loop sends most of its signal broadside, meaning at right angles to the wire, so aim it that way here."],
  longpath: ["Long path", "Radio signals can also reach a place by going the other way around the world. This turns the antenna half a circle and scores your land with the angles signals use on that longer trip. It's usually open only around sunrise or sunset, most often on 40, 30 and 20 meters. The score says how your land helps, not whether the path is open, and its angles are a rougher estimate than for the short path. Every direction and Plan my station use the short path."],
  globe: ["World map", "The world as seen from your location. Every straight line from the middle is a true great-circle path, so the orange line shows where your beam heading goes. The far side of the globe is the rim. Dots are the Quick aim places. Click or drag on the map to aim; click a dot to aim at that place."],
  quickaim: ["Quick aim", "The direction from your location to each part of the world, along the shortest path. Click one to aim there, and the score answers for that place. S. Africa means the southern end of the continent."],

  level: ["Simple or Advanced", "Both use exactly the same calculations. Simple explains the result in plain words. Advanced opens the technical numbers and notes and leaves out the beginner explanations. Your choice is remembered."],

  // summary
  answer: ["How to read this", "Your land compared with perfectly flat ground, using the same antenna at the same height. Plus means your land helps, minus means it hurts. Under 1 dB is too small to notice, 3 dB is like doubling your power, and 10 dB is like ten times the power."],
  peak: ["Strongest point", "The angle where your signal is strongest, and how strong, over your land. It covers angles up to 34.5°, the range the main engine handles. A higher peak from our simpler model above that is marked ≈ and hasn't been checked against measurements. dBi compares the antenna with an imaginary one that radiates equally in all directions."],
  lowangle: ["Low angles vs flat ground", "Low angles are the ones that usually travel farthest. Mean difference: your land minus flat ground, averaged over those angles with each angle counted equally. Average-power ratio: the same angles compared by total power, so weak spots count for little. Neither says how often signals really use each angle; the site score does. You can change the range under Location, More settings."],
  flatpeak: ["Flat ground peak", "The same antenna at the same height, if the land were perfectly flat. Everything on this page is compared with it."],
  ground: ["Ground in front", "The average slope of the land over the first part of the path. Land that falls away usually sends the signal out lower, which is good for distance. Rising land pushes it up."],
  compare: ["Compare setups", "Save this result, then change the height, antenna or location. You'll see how many dB stronger or weaker the current setup is than the saved one, and both are drawn on the charts. If you move or turn, both pieces of land are drawn too, so you can see why."],

  // charts
  pattern: ["Where your signal goes", "A side view of your signal. You're at the bottom-left corner. The horizon is along the bottom and straight up is at the top. The farther a curve reaches along an angle, the stronger the signal at that angle. Each ring is a step weaker, in dB, than the strongest point. Point at the chart to compare with flat ground at one angle, on this chart and the site score together. Click to keep an angle, and click again to let it go. Where flat ground has a weak spot, a big plus says little about your own signal. Dotted parts, above 34.5°, are rougher estimates."],
  score: ["Site score", "One number for how much your land helps toward this part of the world. It gives more weight to the angles signals really use on that path, averaged over years of changing conditions. Hams who know HFTA will recognize it as the Figure of Merit. It's a long-term average, not a forecast for today."],
  terrain: ["The land in front of you", "A slice through the ground, seen from the side, going outward in the direction you're aimed. Height is stretched so hills are easy to see. Save a setup, then move or turn, and the saved land is drawn too, as a dotted line. Both lines start at the ground under their own antenna. Close up shows the first part, which usually matters most, and Whole slice shows all of it."],

  // other tabs
  plan: ["Plan my station", "Use this when one antenna has to serve several bands and directions. Each box shows how far that height falls short of the best height for that one path. The average counts every path equally. Differences under about 1 dB are too small to matter; the method itself is only good to about 3 dB."],
  around: ["Every direction", "Checks all the way around the compass and shows which directions your land favors. Bars pointing outward mean the land helps, inward means it hurts."],
  heights: ["Best height", "Tries about 25 heights for this one antenna, band and direction. Higher isn't always better: a different height can put more signal at the angles that matter."],
  solid: ["Can I trust this result?", "Maps are never perfect, so we run it again with small changes: aimed 1° to either side, the tower moved 15 m, the antenna 1 ft higher or lower, and fewer land points. If the numbers barely move, you can trust the result. If they move a lot, treat them as a rough range and check your pin."],
  lobes: ["Strong angles", "A lobe is an angle where the signal is strong. Listed low to high: each one within 10 dB of the strongest, separated by a dip of at least 3 dB."],
  gaindiff: ["Difference", "Your land minus flat ground at that angle. Green means your land helps, red means it hurts."],

  // location drawer
  src: ["Where the land comes from", "Most people want Map location. The .PRO option is for people who already have a terrain file made for the original HFTA program."],
  mhz: ["Exact frequency", "Leave this blank and we use a typical frequency for the band. It rarely changes the answer much."],
  soil: ["Ground type", "What the soil is like near the antenna. For horizontal antennas it makes very little difference, so Average is fine if you're not sure."],
  dist: ["Terrain distance", "How far out to look at the land. The default suits most places. Go farther if there's a big hill or mountain beyond it, but the detail gets coarser."],
  low: ["Low angles", "The range of angles counted as low in the results and shaded green on the chart. Low angles usually carry the farthest."],
  high: ["Higher angles", "A second range to compare, for medium and shorter distances."],
  custom: ["Custom heights", "For stacks with unusual spacing. Type each antenna's height. A * after a height means that antenna is fed in opposite phase."],
  move: ["Move tower back", "What if the tower stood farther back from a drop-off? This moves it away from the direction you're aimed, onto flat ground at the same level."],
  diff: ["Include diffraction", "Radio signals bend a little over ridges. Leave this on for realistic results."],
};

// One line under the antenna menu.
const ANT_HELP = {
  dipole: "A simple wire, fed in the middle.",
  inv_v: "Wire high in the middle, legs sloping down.",
  delta: "A triangle of wire from one tall pole, fed at the bottom.",
  "2el": "A small beam you turn to aim.", "3el": "A popular beam. You turn it to aim.",
  "4el": "A larger beam with more focus.", "5el": "A long beam with strong focus.",
  "6el": "A long beam with strong focus.", "8el": "A very long beam with a narrow focus.",
  yagi7: "A long beam with strong focus.", yagi10: "A very long beam with a narrow focus.",
  moxon: "A compact 2-element beam, ends folded in.", hexbeam: "A light, compact wire beam.",
  quad2: "A beam made of two wire loops.", quad3: "A beam made of three wire loops.",
  lpda: "One beam that covers many bands.", custom: "Use your own antenna model file.",
};
const WIRE_ANTENNAS = ["dipole", "inv_v", "delta"];

// One small bubble shared by every icon. It works with a mouse, a finger and the keyboard,
// and sits on the page itself so a panel's edge can't cut it off.
function initHelp() {
  const tip = document.createElement("div");
  tip.id = "tip"; tip.setAttribute("role", "tooltip"); tip.hidden = true;
  document.body.appendChild(tip);
  let cur = null, pinned = false;
  const hide = () => { if (cur) cur.removeAttribute("aria-describedby"); cur = null; pinned = false; tip.hidden = true; };
  const show = (b) => {
    const h = HELP[b.dataset.help];
    if (!h) return;
    if (cur && cur !== b) hide();
    cur = b;
    const t = document.createElement("b"); t.textContent = h[0];
    const p = document.createElement("span"); p.textContent = h[1];
    tip.replaceChildren(t, p);
    tip.hidden = false;
    b.setAttribute("aria-describedby", "tip");
    const r = b.getBoundingClientRect(), w = tip.offsetWidth, ht = tip.offsetHeight, gap = 8;
    const left = Math.max(gap, Math.min(innerWidth - w - gap, r.left + r.width / 2 - w / 2));
    const below = r.bottom + gap, above = r.top - gap - ht;
    tip.style.left = `${left}px`;
    tip.style.top = `${below + ht <= innerHeight - gap || above < gap ? below : above}px`;
  };
  document.querySelectorAll(".info[data-help]").forEach((b) => {
    b.type = "button"; b.textContent = "i";
    b.setAttribute("aria-label", `Explain: ${(HELP[b.dataset.help] || [b.dataset.help])[0]}`);
    b.addEventListener("pointerenter", (e) => { if (e.pointerType === "mouse" && !pinned) show(b); });
    b.addEventListener("pointerleave", (e) => { if (e.pointerType === "mouse" && !pinned) hide(); });
    b.addEventListener("focus", () => { if (b.matches(":focus-visible")) show(b); });
    b.addEventListener("blur", () => { if (cur === b) hide(); });
    b.addEventListener("click", (e) => {
      e.preventDefault(); e.stopPropagation();
      if (cur === b && pinned) hide(); else { show(b); pinned = true; }
    });
  });
  document.addEventListener("click", (e) => { if (cur && !tip.contains(e.target)) hide(); });
  document.addEventListener("scroll", (e) => { if (cur && !tip.contains(e.target)) hide(); }, true);
  addEventListener("resize", hide);
  // Escape closes the bubble first, and only then whatever panel is behind it
  document.addEventListener("keydown", (e) => { if (e.key === "Escape" && cur) { hide(); e.stopPropagation(); e.preventDefault(); } }, true);
}

// The "What is this?" window: opens by itself on a first visit, and any time from the top bar.
function initIntro(autoOpen, onLocation) {
  const d = document.getElementById("intro"), later = document.getElementById("intro-close");
  const open = (first) => { later.textContent = first ? "Look around first" : "Close"; d.showModal(); d.scrollTop = 0; };
  document.getElementById("intro-open").onclick = () => open(false);
  document.getElementById("intro-x").onclick = later.onclick = () => d.close();
  document.getElementById("intro-go").onclick = () => { d.close(); onLocation(); };
  d.addEventListener("click", (e) => { if (e.target === d) d.close(); });
  if (autoOpen) open(true);
}
