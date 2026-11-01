"""Compatibility shim: the code now lives in terrain_lab/analysis.py."""
import sys

from terrain_lab import analysis as _module

sys.modules[__name__] = _module
