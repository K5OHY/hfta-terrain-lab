"""Compatibility shim: the code now lives in terrain_lab/terrain.py."""
import sys

from terrain_lab import terrain as _module

sys.modules[__name__] = _module
