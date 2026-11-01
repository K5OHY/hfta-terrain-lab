"""HFTA Terrain Lab: terrain profiles and HF antenna elevation patterns.

Framework-independent. Web front ends (server.py now, a FarField Lab page later)
call `analyze()`, `sweep()` and `options()` and render the results.
"""

MODEL_VERSION = "0.8.0"

from .model import (  # noqa: E402
    ANGLES, ANTENNAS, BANDS, SOILS, InputError, Request, TerrainUnavailable,
    analyze, elevation, find, headings, options, sweep,
)
