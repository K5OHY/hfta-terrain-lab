# Comparing with the original HFTA engine

`compare.c` loads the original HFTA `YTWCore.dll` (from the ARRL Antenna Book
software) and OpenHFTA's `OpenYTWCore.dll` side by side, feeds both the same
cases and writes both patterns to `results.csv`. `run_linux.py` runs the same
cases through the Linux `libopenytwcore.so` the hosted app uses. Results:
[VALIDATION.md](../../VALIDATION.md).

The original DLL can't run in Wine in every sandbox, so it runs natively on
Windows. Build on Linux with the OpenHFTA checkout (for `ytw_addrs.h` and the
Windows DLL):

```bash
cd openhfta && make test/OpenYTWCore.dll
i686-w64-mingw32-gcc -std=c11 -O1 -I test -o compare.exe ../tools/hfta_compare/compare.c -lkernel32
python ../tools/hfta_compare/make_cases.py PRO_DIR > cases.txt
```

Copy `compare.exe`, `OpenYTWCore.dll` (plus `libquadmath-0.dll` and
`libgcc_s_dw2-1.dll` from the mingw toolchain), `cases.txt`, a `pro/` folder
with the profiles, and your own `YTWCore.dll` + `DFORRT.DLL` into one folder
on Windows and run `compare.exe cases.txt results.csv`. The ARRL files are not
included in this repository.
