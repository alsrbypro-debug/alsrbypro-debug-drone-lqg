"""Terrain zone definitions shared by Soft-Sim, API, and Webots controller docs."""

from __future__ import annotations

from typing import Any, Dict

# Four side-by-side zones (not stacked). Each ~36x36 with wall margin.
# Bounds are flight geofence (slightly inside walls).
TERRAIN_ZONES: Dict[str, Dict[str, Any]] = {
    "flat": {
        "label_ar": "مستوية",
        "def": "ZONE_FLAT",
        "home": (-22.0, -22.0, 3.0),
        "x_min": -38.0,
        "x_max": -6.0,
        "y_min": -38.0,
        "y_max": -6.0,
        "z_max": 25.0,
    },
    "hilly": {
        "label_ar": "تلال",
        "def": "ZONE_HILLY",
        "home": (22.0, -22.0, 3.0),
        "x_min": 6.0,
        "x_max": 38.0,
        "y_min": -38.0,
        "y_max": -6.0,
        "z_max": 25.0,
    },
    "urban": {
        "label_ar": "حضرية",
        "def": "ZONE_URBAN",
        "home": (-22.0, 22.0, 3.0),
        "x_min": -38.0,
        "x_max": -6.0,
        "y_min": 6.0,
        "y_max": 38.0,
        "z_max": 25.0,
    },
    "desert": {
        "label_ar": "صحراوية",
        "def": "ZONE_DESERT",
        "home": (22.0, 22.0, 3.0),
        "x_min": 6.0,
        "x_max": 38.0,
        "y_min": 6.0,
        "y_max": 38.0,
        "z_max": 25.0,
    },
}


def get_zone(terrain: str) -> Dict[str, Any]:
    key = str(terrain or "flat").lower().strip()
    return dict(TERRAIN_ZONES.get(key, TERRAIN_ZONES["flat"]))
