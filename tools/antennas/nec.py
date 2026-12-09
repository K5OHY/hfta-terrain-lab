"""Run nec2c on a list of wires and read back gain, front-to-back, impedance and the elevation cut.

Free space, horizontal antenna, beam toward +x (phi 0). Units: meters.
"""
import os
import re
import subprocess
import tempfile

import numpy as np

F_MHZ = 14.15                      # design frequency; free-space patterns scale with wavelength
WL = 299.792458 / F_MHZ


def deck(wires, feed, tls=(), freq=F_MHZ, comment="model"):
    """wires: [(x1,y1,z1,x2,y2,z2,radius,segments)], feed: (tag, segment). tls: [(tag1,seg1,tag2,seg2,z0)]."""
    out = [f"CM {comment}", "CE"]
    for i, (x1, y1, z1, x2, y2, z2, r, n) in enumerate(wires, 1):
        out.append(f"GW {i} {n} {x1:.5f} {y1:.5f} {z1:.5f} {x2:.5f} {y2:.5f} {z2:.5f} {r:.5f}")
    out.append("GE 0")
    for t1, s1, t2, s2, z0 in tls:
        out.append(f"TL {t1} {s1} {t2} {s2} {z0} 0 0 0 0 0")
    out.append(f"EX 0 {feed[0]} {feed[1]} 0 1 0")
    out.append(f"FR 0 1 0 0 {freq} 0")
    out.append("RP 0 1 2 1000 90 0 0 180")     # horizon, front and back
    out.append("RP 0 91 1 1000 0 0 1 0")       # elevation cut along the boom, theta 0..90
    out.append("EN")
    return "\n".join(out) + "\n"


def run(text):
    with tempfile.TemporaryDirectory(dir="/dev/shm" if os.path.isdir("/dev/shm") else None) as d:
        i, o = os.path.join(d, "a.nec"), os.path.join(d, "a.out")
        open(i, "w").write(text)
        subprocess.run(["nec2c", "-i", i, "-o", o], check=True, capture_output=True)
        return open(o).read()


def summary(out):
    """dict: gain_dbi (front, horizon), fb_db, z (complex), elev (deg 0..90), gain (dBi, hor pol)."""
    z = None
    i = out.find("ANTENNA INPUT PARAMETERS")
    if i >= 0:
        for line in out[i:].splitlines()[1:6]:
            nums = [float(x) for x in re.findall(r"[-+]?\d+\.\d+E[-+]\d+", line)]
            if len(nums) >= 6:
                z = complex(nums[4], nums[5])
                break
    blocks = out.split("RADIATION PATTERNS")[1:]
    rows = []
    for b in blocks:
        r = []
        for line in b.splitlines()[1:]:
            nums = re.findall(r"[-+]?\d+\.\d+", line.split("LINEAR")[0].split("RIGHT")[0].split("LEFT")[0])
            if len(nums) < 5:
                if r:
                    break
                continue
            r.append([float(x) for x in nums[:5]])
        rows.append(np.array(r))
    fb = rows[0]
    front, back = fb[fb[:, 1] == 0][0, 3], fb[fb[:, 1] == 180][0, 3]
    el = rows[1]
    elev = 90.0 - el[:, 0]
    order = np.argsort(elev)
    return {"gain_dbi": float(front), "fb_db": float(front - back), "z": z,
            "elev": elev[order], "gain": np.maximum(el[order, 3], -60.0), "out": out}
