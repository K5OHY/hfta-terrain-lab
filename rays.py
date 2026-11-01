"""Compatibility shim: the code now lives in terrain_lab/rays.py."""
import sys

from terrain_lab import rays as _module

sys.modules[__name__] = _module
