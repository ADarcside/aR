"""AI drone: labels a 3D grid of a trained room (wall, object, empty, junk, smear, unsure) and measures stretch.

Branch `drone` only, off by default, never part of the finale pipeline. Removal only: the drone proposes junk
Gaussians; any removal must still pass the auto fixer's photo test (pipeline/autofix.py).
"""
