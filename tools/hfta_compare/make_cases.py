"""Write cases.txt for compare.exe / run_linux.py from a folder of .PRO profiles.

    python make_cases.py PRO_DIR > cases.txt
Each line: id profile MHz antenna_type diffraction_disable epsr sigma h1..h4(ft) phase1..4
"""
import os
import sys

pros = sorted(f for f in os.listdir(sys.argv[1]) if f.lower().endswith(".pro"))
freqs = [3.65, 7.1, 14.2, 21.2, 28.4]
ants = [("dip40", 1, [40, 0, 0, 0], [1, 1, 1, 1]), ("dip70", 1, [70, 0, 0, 0], [1, 1, 1, 1]),
        ("3el70", 3, [70, 0, 0, 0], [1, 1, 1, 1]), ("5el100", 5, [100, 0, 0, 0], [1, 1, 1, 1]),
        ("8el120", 7, [120, 0, 0, 0], [1, 1, 1, 1]), ("stk3", 4, [90, 60, 30, 0], [1, 1, 1, 1]),
        ("stk3oop", 4, [90, 60, 30, 0], [1, 1, -1, 1]), ("stk4", 6, [120, 90, 60, 30], [1, 1, 1, 1])]
soils = [("avg", 13.0, 0.005), ("poor", 5.0, 0.001), ("salt", 81.0, 5.0)]
cases = []
for p in pros:
    cases += [(p, f, a, soils[0], 0) for f in freqs for a in ants]
    for a in ants[:4]:
        cases += [(p, 14.2, a, s, 0) for s in soils[1:]] + [(p, 14.2, a, soils[0], 1)]
for p, f, a, s, dd in cases:
    cid = f"{p}|{f}|{a[0]}|{s[0]}|{'nodiff' if dd else 'diff'}"
    print(f"{cid} pro/{p} {f} {a[1]} {dd} {s[1]} {s[2]} {' '.join(map(str, a[2]))} {' '.join(map(str, a[3]))}\r")
