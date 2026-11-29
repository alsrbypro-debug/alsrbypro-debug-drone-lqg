"""Phase 5 — complete quadrotor flight dynamics (linear / nonlinear)."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, Optional, Tuple

import numpy as np
import sys
from pathlib import Path

_BACKEND = Path(__file__).resolve().parents[2] / "backend"
if str(_BACKEND) not in sys.path:
    sys.path.insert(0, str(_BACKEND))

from drone_model import QuadcopterModel  # noqa: E402


class DynamicsMode(str, Enum):
    LINEAR = "linear"
    NONLINEAR = "nonlinear"
    STATE_SPACE = "state_space"  # alias of linear


@dataclass
class DynamicsParams:
    mass: float = 1.2
    ixx: float = 0.015
    iyy: float = 0.015
    izz: float = 0.03
    g: float = 9.81
    drag_lin: float = 0.05
    drag_quad: float = 0.01
    wind: Tuple[float, float, float] = (0.0, 0.0, 0.0)
    motor_constant: float = 1.0
    motor_tau: float = 0.05
    payload_kg: float = 0.0
    ground_effect_gain: float = 0.8
    ground_effect_ref_z: float = 0.6
    arm_length: float = 0.22
    aero_moment_coeff: float = 0.002


@dataclass
class DynamicsSnapshot:
    mode: str
    mass_total: float
    A: list
    B: list
    params: Dict[str, Any]


class FlightDynamics:
    """
    Full dynamics facade:
    - LINEAR / STATE_SPACE: existing hover QuadcopterModel A,B
    - NONLINEAR: small-angle + drag + wind + ground effect + payload
    """

    def __init__(
        self,
        params: Optional[DynamicsParams] = None,
        mode: DynamicsMode = DynamicsMode.LINEAR,
    ) -> None:
        self.params = params or DynamicsParams()
        self.mode = mode
        self._u_filtered = np.zeros(4)
        self._rebuild_model()

    def _rebuild_model(self) -> None:
        m = self.params.mass + self.params.payload_kg
        self.model = QuadcopterModel(
            mass=m,
            ixx=self.params.ixx,
            iyy=self.params.iyy,
            izz=self.params.izz,
            g=self.params.g,
        )

    def set_mode(self, mode) -> None:
        self.mode = DynamicsMode(mode) if not isinstance(mode, DynamicsMode) else mode

    def update_params(self, **kwargs: Any) -> DynamicsParams:
        for k, v in kwargs.items():
            if k == "wind" and isinstance(v, (list, tuple)):
                self.params.wind = (float(v[0]), float(v[1]), float(v[2]) if len(v) > 2 else 0.0)
            elif hasattr(self.params, k):
                setattr(self.params, k, v)
        self._rebuild_model()
        return self.params

    def state_space(self):
        return self.model.get_state_space()

    def snapshot(self) -> Dict[str, Any]:
        A, B, C, D = self.state_space()
        return {
            "mode": self.mode.value,
            "mass_total": self.params.mass + self.params.payload_kg,
            "A": A.tolist(),
            "B": B.tolist(),
            "params": {
                "mass": self.params.mass,
                "ixx": self.params.ixx,
                "iyy": self.params.iyy,
                "izz": self.params.izz,
                "g": self.params.g,
                "drag_lin": self.params.drag_lin,
                "drag_quad": self.params.drag_quad,
                "wind": list(self.params.wind),
                "motor_constant": self.params.motor_constant,
                "payload_kg": self.params.payload_kg,
                "ground_effect_gain": self.params.ground_effect_gain,
            },
        }

    def _filter_motors(self, u: np.ndarray, dt: float) -> np.ndarray:
        tau = max(self.params.motor_tau, 1e-3)
        alpha = dt / (tau + dt)
        self._u_filtered = (1 - alpha) * self._u_filtered + alpha * u * self.params.motor_constant
        return self._u_filtered

    def step(
        self,
        x: np.ndarray,
        u: np.ndarray,
        dt: float,
        extra_accel: Tuple[float, float, float] = (0.0, 0.0, 0.0),
    ) -> np.ndarray:
        x = np.asarray(x, dtype=float).copy()
        u = self._filter_motors(np.asarray(u, dtype=float), dt)
        A, B, _, _ = self.state_space()

        if self.mode in (DynamicsMode.LINEAR, DynamicsMode.STATE_SPACE):
            dx = A @ x + B @ u
            dx[3] += self.params.wind[0] + extra_accel[0]
            dx[4] += self.params.wind[1] + extra_accel[1]
            dx[5] += self.params.wind[2] + extra_accel[2]
            return x + dx * dt

        # Nonlinear extension around hover
        phi, theta, psi = float(x[6]), float(x[7]), float(x[8])
        p, q, r = float(x[9]), float(x[10]), float(x[11])
        vx, vy, vz = float(x[3]), float(x[4]), float(x[5])
        m = self.params.mass + self.params.payload_kg
        g = self.params.g

        # Thrust in body → approx world (small angle)
        thrust = float(u[0])
        ax = g * theta + (thrust / m) * np.sin(theta)
        ay = -g * phi - (thrust / m) * np.sin(phi)
        az = (thrust / m) * np.cos(phi) * np.cos(theta) - g

        # Drag (linear + quadratic)
        speed = np.sqrt(vx * vx + vy * vy + vz * vz)
        ax += -self.params.drag_lin * vx - self.params.drag_quad * speed * vx
        ay += -self.params.drag_lin * vy - self.params.drag_quad * speed * vy
        az += -self.params.drag_lin * vz - self.params.drag_quad * speed * vz

        # Wind + external
        ax += self.params.wind[0] + extra_accel[0]
        ay += self.params.wind[1] + extra_accel[1]
        az += self.params.wind[2] + extra_accel[2]

        # Ground effect
        z = float(x[2])
        if self.params.ground_effect_gain > 0 and 0 < z < 3.0:
            ge = self.params.ground_effect_gain * np.exp(-z / max(self.params.ground_effect_ref_z, 1e-3))
            az += ge

        # Angular dynamics with mild gyroscopic coupling
        Ixx, Iyy, Izz = self.params.ixx, self.params.iyy, self.params.izz
        dp = (float(u[1]) + (Iyy - Izz) * q * r) / Ixx
        dq = (float(u[2]) + (Izz - Ixx) * p * r) / Iyy
        dr = (float(u[3]) + (Ixx - Iyy) * p * q) / Izz
        # aero damping on rates
        dp -= self.params.aero_moment_coeff * p
        dq -= self.params.aero_moment_coeff * q
        dr -= self.params.aero_moment_coeff * r

        dx = np.zeros(12)
        dx[0] = vx
        dx[1] = vy
        dx[2] = vz
        dx[3] = ax
        dx[4] = ay
        dx[5] = az
        # Euler kinematics (simplified)
        dx[6] = p + np.sin(phi) * np.tan(theta) * q + np.cos(phi) * np.tan(theta) * r
        dx[7] = np.cos(phi) * q - np.sin(phi) * r
        dx[8] = (np.sin(phi) / max(np.cos(theta), 1e-3)) * q + (np.cos(phi) / max(np.cos(theta), 1e-3)) * r
        dx[9] = dp
        dx[10] = dq
        dx[11] = dr
        return x + dx * dt
