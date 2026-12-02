"""Offline geometry candidate; not registered in the policy interpreter."""

from __future__ import annotations

from vibe.core.hardware.capabilities.geometry_v2._surface import surface_geometry
from vibe.core.hardware.capabilities.geometry_v2.models import SurfaceGeometryReport

__all__ = ["SurfaceGeometryReport", "surface_geometry"]
