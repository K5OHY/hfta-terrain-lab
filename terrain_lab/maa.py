"""Model an MMANA-GAL .maa antenna file in free space with nec2c.

MMANA files hold wire geometry, not a pattern, so the server runs the model:
free space, at the file's frequency, cut along the direction of strongest gain.
Returns elevation (-90..90°), vertical, horizontal and total gain in dBi.
"""
import math
import os
import re
import shutil
import subprocess
import tempfile

import numpy as np

_NUM = r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?"
MAX_WIRES = 400
MAX_SEGMENTS = 3000
FEEDER_RADIUS = 1e-4     # m; touching MMANA feeder pairs break NEC's input power (see below)


class MaaError(ValueError):
    pass


def available():
    return shutil.which("nec2c") is not None


def looks_like_maa(text):
    return "***Wires***" in text.replace(" ", "")


def parse(text):
    """(title, freq MHz, wires [x1,y1,z1,x2,y2,z2,r,segs], sources [(wire, 'b'|'c'|'e')])."""
    raw = text.splitlines()
    lines = [re.sub(r"\s+", "", l) if l.strip().startswith("*") else l.strip() for l in raw]
    try:
        i = lines.index("***Wires***")
        freq = next(float(re.findall(_NUM, l)[0]) for l in lines[1:i] if re.fullmatch(_NUM, l.strip().rstrip(",")))
        n = int(re.findall(_NUM, lines[i + 1])[0])
        wires = []
        for l in lines[i + 2:i + 2 + n]:
            v = [float(x) for x in re.findall(_NUM, l)]
            if len(v) < 7:
                raise MaaError(f"A wire line in the .maa file has too few numbers: {l[:60]}")
            wires.append((v + [-1])[:8])
        j = lines.index("***Source***")
        m = int(re.findall(_NUM, lines[j + 1])[0])
        srcs = []
        for l in lines[j + 2:j + 2 + m]:
            s = re.match(r"w(\d+)([cbe])", l.replace(" ", ""), re.I)
            if s:
                srcs.append((int(s.group(1)), s.group(2).lower()))
    except (ValueError, IndexError, StopIteration) as e:
        if isinstance(e, MaaError):
            raise
        raise MaaError("This looks like an MMANA file, but its wires, frequency or source couldn't be read.")
    if not wires or not srcs:
        raise MaaError("The MMANA file needs at least one wire and one source.")
    if len(wires) > MAX_WIRES:
        raise MaaError(f"The model has {len(wires)} wires; the limit here is {MAX_WIRES}.")
    if not 1.0 <= freq <= 60.0:
        raise MaaError(f"The model's frequency is {freq:g} MHz; HF models only (1–60 MHz).")
    if any(w - 1 >= len(wires) or w < 1 for w, _ in srcs):
        raise MaaError("The source in the MMANA file points at a wire that doesn't exist.")
    return raw[0].strip() if raw else "", freq, wires, srcs


def _deck(wires, srcs, freq, rp, per_wl=40):
    wl = 299.792458 / freq
    out, total = ["CM maa", "CE"], 0
    segs = []
    for k, (x1, y1, z1, x2, y2, z2, r, s) in enumerate(wires, 1):
        length = math.dist((x1, y1, z1), (x2, y2, z2))
        if length <= 0:
            raise MaaError(f"Wire {k} has zero length.")
        feeder = (abs(x1 - x2) < 1e-9 and abs(y1 - y2) < 1e-9) or length < 0.01
        r = min(r, FEEDER_RADIUS) if feeder else r
        if r <= 0:
            r = 0.001
        n = int(s) if s > 0 else max(1, int(round(length / wl * per_wl)))
        n += n % 2 == 0
        segs.append(n)
        total += n
        out.append(f"GW {k} {n} {x1:.5f} {y1:.5f} {z1:.5f} {x2:.5f} {y2:.5f} {z2:.5f} {r:.6f}")
    if total > MAX_SEGMENTS:
        raise MaaError(f"The model needs {total} segments; the limit here is {MAX_SEGMENTS}.")
    out.append("GE 0")
    for tag, where in srcs[:1]:
        n = segs[tag - 1]
        out.append(f"EX 0 {tag} {dict(c=n // 2 + 1, b=1, e=n)[where]} 0 1 0")
    out += [f"FR 0 1 0 0 {freq} 0", rp, "EN"]
    return "\n".join(out) + "\n"


def _run(deck):
    with tempfile.TemporaryDirectory() as d:
        i, o = os.path.join(d, "a.nec"), os.path.join(d, "a.out")
        open(i, "w").write(deck)
        try:
            subprocess.run(["nec2c", "-i", i, "-o", o], check=True, capture_output=True, timeout=60)
        except subprocess.TimeoutExpired:
            raise MaaError("The model took too long to run.")
        except subprocess.CalledProcessError:
            raise MaaError("NEC couldn't run this model. Check the wires don't overlap or cross.")
        return open(o).read()


def _rows(out):
    b = out.split("RADIATION PATTERNS")[-1]
    rows = []
    for line in b.splitlines()[4:]:
        n = re.findall(r"[-+]?\d+\.\d+", line)
        if len(n) < 5:
            if rows:
                break
            continue
        rows.append([float(x) for x in n[:5]])   # theta, phi, vert, hor, total (dB)
    return np.array(rows)


def model(text, freq_mhz=None):
    """Model at freq_mhz (the band being analyzed) or, without it, the file's own frequency.

    dict: elev (-90..90), v, h, tot (dBi, normalized), freq_mhz, phi_deg, title, notes."""
    if not available():
        raise MaaError("MMANA import isn't available on this server (NEC isn't installed).")
    title, file_freq, wires, srcs = parse(text)
    freq = float(freq_mhz) if freq_mhz else file_freq
    # 1) whole sphere: find the strongest direction and the average power gain
    out = _run(_deck(wires, srcs, freq, "RP 0 37 72 1001 0 0 5 5"))
    m = re.search(r"AVERAGE POWER GAIN[:=\s]*([-+]?\d+\.\d+E[-+]\d+)", out)
    avg = float(m.group(1)) if m else 1.0
    if not avg > 0:
        raise MaaError("NEC returned no usable pattern for this model.")
    corr = -10 * math.log10(avg)       # a lossless antenna averages exactly 1 over the sphere
    sph = _rows(out)
    k = int(np.argmax(sph[:, 4]))
    phi = float(sph[k, 1])
    # 2) the elevation cut through that azimuth, theta 0..180 (elevation +90..-90)
    cut = _rows(_run(_deck(wires, srcs, freq, f"RP 0 181 1 1000 0 {phi} 1 0")))
    elev = 90.0 - cut[:, 0]
    o = np.argsort(elev)
    notes = [f"Modeled in free space with NEC at {freq:g} MHz, cut toward the strongest direction "
             f"({phi:g}° from the model's +X axis)."]
    if abs(freq - file_freq) > 0.03 * file_freq:
        notes.append(f"The file is set to {file_freq:g} MHz; it was modeled at {freq:g} MHz for this band. "
                     "MMANA's own wire lengths are used as they are.")
    if abs(corr) > 1.0:
        notes.append(f"NEC's raw gains were scaled by {corr:+.1f} dB to conserve power (common with "
                     "MMANA feeder wires).")
    lift = lambda a: np.maximum(a[o] + corr, -99.0)
    return {"elev": elev[o], "v": lift(cut[:, 2]), "h": lift(cut[:, 3]), "tot": lift(cut[:, 4]),
            "freq_mhz": freq, "phi_deg": phi, "title": title, "notes": notes}
