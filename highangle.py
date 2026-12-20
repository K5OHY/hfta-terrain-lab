"""Compatibility shim: the code now lives in terrain_lab/highangle.py."""
import sys

from terrain_lab import highangle as _module

sys.modules[__name__] = _module
