"""Phase 6 scaffolding — controller registry (extends existing LQG)."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from enum import Enum
from typing import Dict, List, Optional

import numpy as np
import sys
from pathlib import Path

_BACKEND = Path(__file__).resolve().parents[2] / "backend"
if str(_BACKEND) not in sys.path:
    sys.path.insert(0, str(_BACKEND))

from drone_model import QuadcopterModel  # noqa: E402
from lqg_controller import LQGController  # noqa: E402


class ControllerKind(str, Enum):
    PID = "pid"
    LQR = "lqr"
    LQG = "lqg"
    CASCADE = "cascade"
    HOVER = "hover"
    ALTITUDE_HOLD = "altitude_hold"
    POSITION_HOLD = "position_hold"
    HEADING_HOLD = "heading_hold"
    VELOCITY_HOLD = "velocity_hold"
    WAYPOINT = "waypoint"
    MISSION = "mission"


@dataclass
class PerformanceMetrics:
    overshoot: float = 0.0
    settling_time_s: float = 0.0
    rise_time_s: float = 0.0
    steady_state_error: float = 0.0
    energy: float = 0.0
    tracking_error: float = 0.0
    control_effort: float = 0.0

    def to_dict(self) -> Dict[str, float]:
        return self.__dict__.copy()


def compute_step_metrics(
    time: List[float],
    y: List[float],
    u: List[List[float]],
    reference: float,
    band: float = 0.05,
) -> PerformanceMetrics:
    """Basic step-response metrics for altitude / channel comparison."""
    if not time or not y:
        return PerformanceMetrics()
    y_arr = np.asarray(y, dtype=float)
    t_arr = np.asarray(time, dtype=float)
    final = float(y_arr[-1])
    peak = float(np.max(y_arr))
    overshoot = max(0.0, (peak - reference) / max(abs(reference), 1e-6) * 100.0)
    ss_err = abs(reference - final)
    settle = float(t_arr[-1])
    lo, hi = reference * (1 - band), reference * (1 + band)
    outside = np.where((y_arr < min(lo, hi)) | (y_arr > max(lo, hi)))[0]
    if len(outside):
        settle = float(t_arr[min(outside[-1] + 1, len(t_arr) - 1)])
    y10, y90 = reference * 0.1, reference * 0.9
    try:
        t10 = float(t_arr[np.where(y_arr >= y10)[0][0]])
        t90 = float(t_arr[np.where(y_arr >= y90)[0][0]])
        rise = max(0.0, t90 - t10)
    except IndexError:
        rise = 0.0
    u_arr = np.asarray(u, dtype=float) if u else np.zeros((len(y), 1))
    dt = float(t_arr[1] - t_arr[0]) if len(t_arr) > 1 else 0.01
    energy = float(np.sum(u_arr**2) * dt)
    track = float(np.mean(np.abs(y_arr - reference)))
    effort = float(np.mean(np.linalg.norm(u_arr, axis=1))) if u_arr.ndim == 2 else float(np.mean(np.abs(u_arr)))
    return PerformanceMetrics(
        overshoot=overshoot,
        settling_time_s=settle,
        rise_time_s=rise,
        steady_state_error=ss_err,
        energy=energy,
        tracking_error=track,
        control_effort=effort,
    )


class ControllerBase(ABC):
    kind: ControllerKind

    @abstractmethod
    def compute(self, x_hat: np.ndarray, x_ref: np.ndarray) -> np.ndarray:
        raise NotImplementedError


class LqgAdapter(ControllerBase):
    """Adapter over the existing production LQGController."""

    kind = ControllerKind.LQG

    def __init__(self, drone: Optional[QuadcopterModel] = None) -> None:
        self._inner = LQGController(drone_model=drone or QuadcopterModel())

    def compute(self, x_hat: np.ndarray, x_ref: np.ndarray) -> np.ndarray:
        return np.asarray(self._inner.compute_control_input(x_hat, x_ref), dtype=float)


class LqrAdapter(ControllerBase):
    """State-feedback LQR using the existing LQG gain K (estimation external)."""

    kind = ControllerKind.LQR

    def __init__(self, drone: Optional[QuadcopterModel] = None) -> None:
        self._inner = LQGController(drone_model=drone or QuadcopterModel())

    def compute(self, x_hat: np.ndarray, x_ref: np.ndarray) -> np.ndarray:
        return np.asarray(self._inner.compute_control_input(x_hat, x_ref), dtype=float)


class PidHoverController(ControllerBase):
    """
    Stable hover/position PD for the linear hover model.

    Maps XY errors into roll/pitch torque channels with strong saturation
    so the loop cannot explode (previous gains were unstable).
    """

    kind = ControllerKind.PID

    def __init__(
        self,
        kp_z: float = 8.0,
        kd_z: float = 5.0,
        kp_xy: float = 1.2,
        kd_xy: float = 1.8,
        u_max: float = 25.0,
    ) -> None:
        self.kp_z = kp_z
        self.kd_z = kd_z
        self.kp_xy = kp_xy
        self.kd_xy = kd_xy
        self.u_max = u_max

    def compute(self, x_hat: np.ndarray, x_ref: np.ndarray) -> np.ndarray:
        ez = float(x_ref[2] - x_hat[2])
        evz = float(x_ref[5] - x_hat[5])
        ex = float(np.clip(x_ref[0] - x_hat[0], -8.0, 8.0))
        ey = float(np.clip(x_ref[1] - x_hat[1], -8.0, 8.0))
        evx = float(np.clip(x_ref[3] - x_hat[3], -5.0, 5.0))
        evy = float(np.clip(x_ref[4] - x_hat[4], -5.0, 5.0))
        # Desired pitch/roll proxies (small-angle): +theta → +x, -phi → +y
        u1 = self.kp_z * ez + self.kd_z * evz
        u_roll = self.kp_xy * (-ey) + self.kd_xy * (-evy)  # roll channel
        u_pitch = self.kp_xy * ex + self.kd_xy * evx       # pitch channel
        u_yaw = 1.5 * float(x_ref[8] - x_hat[8]) - 0.8 * float(x_hat[11])
        u = np.array([u1, u_roll, u_pitch, u_yaw], dtype=float)
        return np.clip(u, -self.u_max, self.u_max)


class CascadeController(ControllerBase):
    """Outer position PD + inner rate damping (simplified cascade)."""

    kind = ControllerKind.CASCADE

    def __init__(self) -> None:
        self.outer = PidHoverController(kp_z=10.0, kd_z=6.0, kp_xy=1.5, kd_xy=2.0, u_max=20.0)
        self.kp_att = 3.0
        self.kd_rate = 1.2

    def compute(self, x_hat: np.ndarray, x_ref: np.ndarray) -> np.ndarray:
        u = self.outer.compute(x_hat, x_ref)
        u[1] -= self.kd_rate * float(x_hat[9])
        u[2] -= self.kd_rate * float(x_hat[10])
        u[3] -= self.kd_rate * float(x_hat[11])
        u[3] += self.kp_att * float(x_ref[8] - x_hat[8])
        return np.clip(u, -20.0, 20.0)


class HeadingHoldController(PidHoverController):
    kind = ControllerKind.HEADING_HOLD

    def compute(self, x_hat: np.ndarray, x_ref: np.ndarray) -> np.ndarray:
        u = super().compute(x_hat, x_ref)
        u[3] = 3.0 * float(x_ref[8] - x_hat[8]) - 1.2 * float(x_hat[11])
        return np.clip(u, -20.0, 20.0)


class VelocityHoldController(ControllerBase):
    kind = ControllerKind.VELOCITY_HOLD

    def __init__(self) -> None:
        self.kp = 3.0

    def compute(self, x_hat: np.ndarray, x_ref: np.ndarray) -> np.ndarray:
        ev = np.clip(x_ref[3:6] - x_hat[3:6], -5.0, 5.0)
        u1 = self.kp * float(ev[2])
        u2 = self.kp * float(-ev[1])
        u3 = self.kp * float(ev[0])
        return np.clip(np.array([u1, u2, u3, 0.0], dtype=float), -15.0, 15.0)


class WaypointController(ControllerBase):
    """
    Waypoint tracking: LQG on the linear hover model (stable),
    not the old divergent PD.
    """

    kind = ControllerKind.WAYPOINT

    def __init__(self, drone: Optional[QuadcopterModel] = None) -> None:
        self._lqg = LqgAdapter(drone)

    def compute(self, x_hat: np.ndarray, x_ref: np.ndarray) -> np.ndarray:
        return np.clip(self._lqg.compute(x_hat, x_ref), -30.0, 30.0)


class ControllerManager:
    def __init__(self) -> None:
        self._controllers: Dict[str, ControllerBase] = {
            "lqg": LqgAdapter(),
            "lqr": LqrAdapter(),
            "pid": PidHoverController(),
            "cascade": CascadeController(),
            "hover": PidHoverController(kp_z=10.0, kd_z=6.0, kp_xy=0.8, kd_xy=1.2),
            "altitude_hold": PidHoverController(kp_z=12.0, kd_z=7.0, kp_xy=0.0, kd_xy=0.0),
            "position_hold": PidHoverController(kp_z=9.0, kd_z=5.5, kp_xy=1.4, kd_xy=2.0),
            "heading_hold": HeadingHoldController(),
            "velocity_hold": VelocityHoldController(),
            "waypoint": WaypointController(),
            "mission": WaypointController(),
        }
        self.active = "lqg"
        self.last_metrics = PerformanceMetrics()

    def set_active(self, name: str) -> None:
        if name not in self._controllers:
            raise KeyError(name)
        self.active = name

    def compute(self, x_hat: List[float], x_ref: List[float]) -> List[float]:
        xh = np.nan_to_num(np.asarray(x_hat, dtype=float), nan=0.0)
        xr = np.nan_to_num(np.asarray(x_ref, dtype=float), nan=0.0)
        u = self._controllers[self.active].compute(xh, xr)
        u = np.nan_to_num(np.asarray(u, dtype=float), nan=0.0)
        return np.clip(u, -40.0, 40.0).tolist()

    def list_controllers(self) -> List[str]:
        return list(self._controllers.keys())
