"""Compatibility shim: the code now lives in terrain_lab/places.py."""
import sys

from terrain_lab import places as _module

sys.modules[__name__] = _module
