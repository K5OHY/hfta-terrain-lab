"""Read an MMANA-GAL .maa model and run it in free space with nec2c.

.maa layout: title, '*', frequency (MHz), '***Wires***', count, then one wire per
line: x1, y1, z1, x2, y2, z2, radius (m), segments (-1 = automatic), then
'***Source***' with lines like 'w64c, 0.0, 1.0' (wire 64, center).
"""
import re
import sys

import nec

_NUM = r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?"


def parse(text):
    lines = [re.sub(r"\s+", "", l) if l.strip().startswith("*") else l.strip() for l in text.splitlines()]
    title = text.splitlines()[0].strip()
    freq = float(lines[2])
    i = lines.index("***Wires***")
    n = int(lines[i + 1].split(",")[0])
    wires = []
    for l in lines[i + 2:i + 2 + n]:
        v = [float(x) for x in re.findall(_NUM, l)]
        wires.append(v[:8])
    j = lines.index("***Source***")
    srcs = []
    for l in lines[j + 2:j + 2 + int(lines[j + 1].split(",")[0])]:
        m = re.match(r"w(\d+)([cbe]),", l)
        srcs.append((int(m.group(1)), m.group(2)))
    return title, freq, wires, srcs


def to_nec(wires, srcs, freq, per_wl=40):
    wl = 299.792458 / freq
    out = []
    for x1, y1, z1, x2, y2, z2, r, segs in wires:
        length = ((x2 - x1) ** 2 + (y2 - y1) ** 2 + (z2 - z1) ** 2) ** 0.5
        n = int(segs) if segs > 0 else max(1, int(round(length / wl * per_wl)))
        if n % 2 == 0:
            n += 1
        out.append((x1, y1, z1, x2, y2, z2, r, n))
    tag, where = srcs[0]
    n = out[tag - 1][7]
    seg = {"c": n // 2 + 1, "b": 1, "e": n}[where]
    return out, (tag, seg)


FEEDER_RADIUS = 1e-4   # m; see run()


def run(text, freq):
    """Free-space summary with gains normalized to directivity.

    MMANA models often feed through wire pairs a millimeter apart with 0.5 mm
    radius (touching). NEC's input power is wrong for those, which scales every
    gain; the pattern shape is fine. So feeders get a thinner radius, and the
    gains are divided by NEC's average power gain over the whole sphere, which
    is 1 for a correct lossless model.
    """
    title, f0, wires, srcs = parse(text)
    w2 = []
    for x1, y1, z1, x2, y2, z2, r, s in wires:
        length = ((x2 - x1) ** 2 + (y2 - y1) ** 2 + (z2 - z1) ** 2) ** 0.5
        feeder = (abs(x1 - x2) < 1e-9 and abs(y1 - y2) < 1e-9) or length < 0.01
        w2.append([x1, y1, z1, x2, y2, z2, min(r, FEEDER_RADIUS) if feeder else r, s])
    w, feed = to_nec(w2, srcs, freq)
    d = nec.deck(w, feed, freq=freq, comment=title)
    d = d.replace("RP 0 1 2 1000 90 0 0 180", "RP 0 61 120 1001 0 0 3 3\nRP 0 1 2 1000 90 0 0 180")
    out = nec.run(d)
    m = re.search(r"AVERAGE POWER GAIN[:=\s]*([-+]?\d+\.\d+E[-+]\d+)", out)
    avg = float(m.group(1))
    s = nec.summary(nec.run(nec.deck(w, feed, freq=freq, comment=title)))
    corr = -10 * __import__("math").log10(avg)
    s["gain_dbi"] += corr
    s["gain"] = s["gain"] + corr
    s["avg_power_gain"] = avg
    return s


if __name__ == "__main__":
    text = open(sys.argv[1]).read()
    for f in map(float, sys.argv[2:]):
        s = run(text, f)
        print(f, round(s["gain_dbi"], 2), round(s["fb_db"], 1), s["z"])
