"""Compatibility shim: the code now lives in terrain_lab/vertical.py."""
import sys

from terrain_lab import vertical as _module

sys.modules[__name__] = _module
