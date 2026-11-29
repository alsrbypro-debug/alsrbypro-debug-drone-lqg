"""Phase 9 — environment / weather simulation controls."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List
import random
import time

from autopilot.environment.zones import TERRAIN_ZONES, get_zone


@dataclass
class EnvironmentState:
    wind: tuple = (0.0, 0.0, 0.0)
    rain: float = 0.0
    fog: float = 0.0
    snow: float = 0.0
    dust: float = 0.0
    temperature_c: float = 25.0
    lighting: float = 1.0
    time_of_day_h: float = 12.0
    visibility_m: float = 1000.0
    surface_friction: float = 1.0
    terrain: str = "flat"
    disturbance_scale: float = 0.0

    def to_dict(self) -> Dict[str, Any]:
        zone = get_zone(self.terrain)
        return {
            "wind": list(self.wind),
            "rain": self.rain,
            "fog": self.fog,
            "snow": self.snow,
            "dust": self.dust,
            "temperature_c": self.temperature_c,
            "lighting": self.lighting,
            "time_of_day_h": self.time_of_day_h,
            "visibility_m": self.visibility_m,
            "surface_friction": self.surface_friction,
            "terrain": self.terrain,
            "disturbance_scale": self.disturbance_scale,
            "zone": {
                "label_ar": zone.get("label_ar"),
                "home": list(zone["home"]),
                "bounds": [
                    zone["x_min"],
                    zone["x_max"],
                    zone["y_min"],
                    zone["y_max"],
                    zone["z_max"],
                ],
            },
            "zones": {
                k: {
                    "label_ar": v["label_ar"],
                    "home": list(v["home"]),
                    "bounds": [v["x_min"], v["x_max"], v["y_min"], v["y_max"], v["z_max"]],
                }
                for k, v in TERRAIN_ZONES.items()
            },
        }


class EnvironmentManager:
    """Runtime weather / disturbance injector for soft-sim and diagnostics."""

    def __init__(self) -> None:
        self.state = EnvironmentState()
        self._log: List[Dict[str, Any]] = []

    def set_wind(self, wx: float, wy: float, wz: float = 0.0) -> EnvironmentState:
        self.state.wind = (float(wx), float(wy), float(wz))
        self._log_event("set_wind", {"wind": list(self.state.wind)})
        return self.state

    def set_weather(self, **kwargs: Any) -> EnvironmentState:
        for k, v in kwargs.items():
            if k == "wind" and isinstance(v, (list, tuple)) and len(v) >= 2:
                self.state.wind = (float(v[0]), float(v[1]), float(v[2]) if len(v) > 2 else 0.0)
            elif k == "terrain":
                key = str(v).lower().strip()
                if key not in TERRAIN_ZONES:
                    key = "flat"
                self.state.terrain = key
            elif hasattr(self.state, k) and k not in ("terrain",):
                setattr(self.state, k, float(v))
        self._recompute_visibility()
        self._log_event("set_weather", kwargs)
        return self.state

    def current_zone(self) -> Dict[str, Any]:
        return get_zone(self.state.terrain)

    def set_time_of_day(self, hour: float) -> EnvironmentState:
        self.state.time_of_day_h = float(hour) % 24.0
        # crude lighting model
        h = self.state.time_of_day_h
        if 6 <= h <= 18:
            self.state.lighting = max(0.2, 1.0 - abs(h - 12) / 12.0)
        else:
            self.state.lighting = 0.15
        self._log_event("time_of_day", {"hour": self.state.time_of_day_h, "lighting": self.state.lighting})
        return self.state

    def inject_random_disturbance(self, scale: float = 1.0) -> EnvironmentState:
        self.state.disturbance_scale = float(scale)
        self.state.wind = (
            random.uniform(-2, 2) * scale,
            random.uniform(-2, 2) * scale,
            random.uniform(-0.2, 0.2) * scale,
        )
        self.state.fog = max(0.0, min(1.0, self.state.fog + random.uniform(-0.1, 0.2) * scale))
        self.state.rain = max(0.0, min(1.0, random.uniform(0, 0.5) * scale))
        self._recompute_visibility()
        self._log_event("random_disturbance", self.state.to_dict())
        return self.state

    def process_noise_accel(self) -> tuple:
        """Extra acceleration disturbance from wind / weather for dynamics step."""
        wx, wy, wz = self.state.wind
        turb = self.state.disturbance_scale * 0.05
        return (
            wx * 0.15 + random.uniform(-turb, turb),
            wy * 0.15 + random.uniform(-turb, turb),
            wz * 0.15 + random.uniform(-turb, turb),
        )

    def sensor_degradation(self) -> Dict[str, float]:
        """Suggested noise multipliers for sensors under weather."""
        fog = self.state.fog
        rain = self.state.rain
        return {
            "camera": 1.0 + fog * 2.0 + rain * 1.5,
            "lidar": 1.0 + rain * 1.2 + self.state.dust * 1.5,
            "gps": 1.0 + self.state.dust * 0.5,
            "visibility_m": self.state.visibility_m,
        }

    def _recompute_visibility(self) -> None:
        vis = 1000.0
        vis *= max(0.05, 1.0 - 0.7 * self.state.fog)
        vis *= max(0.1, 1.0 - 0.5 * self.state.rain)
        vis *= max(0.1, 1.0 - 0.6 * self.state.dust)
        vis *= max(0.2, 1.0 - 0.4 * self.state.snow)
        self.state.visibility_m = vis

    def _log_event(self, kind: str, payload: Dict[str, Any]) -> None:
        self._log.append({"t": time.time(), "kind": kind, "payload": payload})
        if len(self._log) > 200:
            self._log = self._log[-100:]

    def history(self, n: int = 50) -> List[Dict[str, Any]]:
        return self._log[-n:]
