// Says when a newer desktop app is out and shows how to get it. "Later" hides it for a week, or until the version after that.
(async () => {
  const KEY = "hfta.update", el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text) e.textContent = text; return e; };
  let u = null, put = {};
  try { u = await (await fetch("/api/update")).json(); } catch { return; }
  if (!u) return;
  try { put = JSON.parse(localStorage.getItem(KEY)) || {}; } catch { /* first time */ }
  if (put.version === u.new && Date.now() - put.at < 7 * 864e5) return;

  const bar = el("div", "update-bar"), show = el("button", "btn small primary", "Show me how"), later = el("button", "btn small", "Later");
  bar.setAttribute("role", "status");
  bar.append(el("span", "", `Version ${u.new} is out. You have ${u.have}.`), show, later);
  later.onclick = () => { try { localStorage.setItem(KEY, JSON.stringify({ version: u.new, at: Date.now() })); } catch { /* it just asks again */ } bar.remove(); };

  const box = el("dialog", "update-box"), x = el("button", "iconbtn", "✕"), steps = el("ol"), step = (...parts) => { const li = el("li"); li.append(...parts); steps.append(li); };
  box.setAttribute("aria-label", "How to update"); x.setAttribute("aria-label", "Close"); x.onclick = () => box.close();
  if (u.system === "Windows") {
    const a = el("a", "", `Download version ${u.new}`); a.href = u.download;
    step(a, ".");
    step("Close the black HF Terrain Lab window.");
    step("Delete the old folder: ", el("code", "", u.folder));
    step("Right-click the downloaded zip file, choose ", el("b", "", "Extract All"), ", and open the HF-Terrain-Lab folder.");
    step("Double-click ", el("b", "", "HF-Terrain-Lab"), ". If Windows says it protected your PC, click ", el("b", "", "More info"), ", then ", el("b", "", "Run anyway"), ".");
  } else {
    const line = el("pre", "", u.command), copy = el("button", "btn small", "Copy");
    copy.onclick = async () => { try { await navigator.clipboard.writeText(u.command); copy.textContent = "Copied"; } catch { getSelection().selectAllChildren(line); } };
    step("Copy this line. ", copy, line);
    step("Close the window HF Terrain Lab is running in.");
    step("Open ", el("b", "", "Terminal"), ", paste the line and press ", el("b", "", u.system === "Mac" ? "Return" : "Enter"), ". The new version starts by itself.");
  }
  box.append(x, el("h2", "", `Update to version ${u.new}`), el("p", "", "Your saved maps stay."), steps);
  show.onclick = () => box.showModal();
  document.body.append(box);
  document.querySelector(".wb-top").after(bar);
})();
