"""Compatibility shim: the code now lives in terrain_lab/engine.py."""
import sys

from terrain_lab import engine as _module

sys.modules[__name__] = _module
