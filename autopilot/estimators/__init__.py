"""Phase 4 — state estimation framework (KF / EKF / UKF) with runtime switching."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from enum import Enum
from typing import Callable, Dict, List, Optional

import numpy as np


class EstimatorKind(str, Enum):
    KF = "kf"
    EKF = "ekf"
    UKF = "ukf"


@dataclass
class Estimate:
    """Unified estimator output used by UI / fusion / controllers."""

    state: List[float]
    covariance: List[List[float]]
    timestamp: float
    innovation: List[float] = field(default_factory=list)
    residual: List[float] = field(default_factory=list)
    prediction_error: List[float] = field(default_factory=list)
    confidence: float = 1.0
    kind: str = "kf"

    def to_dict(self) -> Dict:
        return {
            "state": self.state,
            "covariance": self.covariance,
            "timestamp": self.timestamp,
            "innovation": self.innovation,
            "residual": self.residual,
            "prediction_error": self.prediction_error,
            "confidence": self.confidence,
            "kind": self.kind,
            # Named channels for GCS panels
            "position": self.state[0:3] if len(self.state) >= 3 else self.state,
            "velocity": self.state[3:6] if len(self.state) >= 6 else [],
            "attitude": self.state[6:9] if len(self.state) >= 9 else [],
            "rates": self.state[9:12] if len(self.state) >= 12 else [],
            "altitude": self.state[2] if len(self.state) > 2 else 0.0,
            "heading": self.state[8] if len(self.state) > 8 else 0.0,
        }


STATE_KEYS = ["x", "y", "z", "vx", "vy", "vz", "roll", "pitch", "yaw", "p", "q", "r"]


def _dict_to_vector(z: Dict[str, float], x_fallback: np.ndarray) -> np.ndarray:
    return np.array([float(z.get(k, x_fallback[i])) for i, k in enumerate(STATE_KEYS)], dtype=float)


class EstimatorBase(ABC):
    kind: EstimatorKind

    @abstractmethod
    def predict(self, u: Optional[List[float]], dt: float) -> Estimate:
        raise NotImplementedError

    @abstractmethod
    def update(self, z: Dict[str, float]) -> Estimate:
        raise NotImplementedError

    @abstractmethod
    def get_estimate(self) -> Estimate:
        raise NotImplementedError


class ClassicalKalmanFilter(EstimatorBase):
    """Linear KF for the existing 12-state hover model."""

    kind = EstimatorKind.KF

    def __init__(self, n: int = 12, m: int = 12) -> None:
        self.n = n
        self.x = np.zeros(n)
        self.P = np.eye(n)
        self.A = np.eye(n)
        self.B = np.zeros((n, 4))
        self.C = np.eye(m, n)
        self.Q = np.eye(n) * 0.01
        self.R = np.eye(m) * 0.1
        self._last = Estimate(state=self.x.tolist(), covariance=self.P.tolist(), timestamp=0.0, kind="kf")

    def set_model(self, A: np.ndarray, B: np.ndarray, C: Optional[np.ndarray] = None) -> None:
        self.A = np.asarray(A, dtype=float)
        self.B = np.asarray(B, dtype=float)
        if C is not None:
            self.C = np.asarray(C, dtype=float)

    def predict(self, u: Optional[List[float]], dt: float) -> Estimate:
        uu = np.zeros(self.B.shape[1]) if u is None else np.asarray(u, dtype=float)
        x_prev = self.x.copy()
        Ad = np.eye(self.n) + self.A * dt
        Bd = self.B * dt
        self.x = Ad @ self.x + Bd @ uu
        self.P = Ad @ self.P @ Ad.T + self.Q
        pred_err = (self.x - x_prev).tolist()
        self._last = Estimate(
            state=self.x.tolist(),
            covariance=self.P.tolist(),
            timestamp=self._last.timestamp + dt,
            prediction_error=pred_err,
            kind="kf",
        )
        return self._last

    def update(self, z: Dict[str, float]) -> Estimate:
        zz = _dict_to_vector(z, self.x)
        y = zz - self.C @ self.x
        S = self.C @ self.P @ self.C.T + self.R
        K = self.P @ self.C.T @ np.linalg.inv(S)
        self.x = self.x + K @ y
        self.P = (np.eye(self.n) - K @ self.C) @ self.P
        conf = float(1.0 / (1.0 + np.linalg.norm(y)))
        self._last = Estimate(
            state=self.x.tolist(),
            covariance=self.P.tolist(),
            timestamp=self._last.timestamp,
            innovation=y.tolist(),
            residual=y.tolist(),
            confidence=conf,
            kind="kf",
        )
        return self._last

    def get_estimate(self) -> Estimate:
        return self._last


class ExtendedKalmanFilter(EstimatorBase):
    """
    EKF with pluggable nonlinear f(x,u) / h(x).

    Default f/h match the linear hover model so it is drop-in compatible.
    """

    kind = EstimatorKind.EKF

    def __init__(self, n: int = 12) -> None:
        self.n = n
        self.x = np.zeros(n)
        self.P = np.eye(n)
        self.Q = np.eye(n) * 0.01
        self.R = np.eye(n) * 0.1
        self.A = np.eye(n)
        self.B = np.zeros((n, 4))
        self.f: Callable[[np.ndarray, np.ndarray, float], np.ndarray] = self._default_f
        self.h: Callable[[np.ndarray], np.ndarray] = lambda x: x.copy()
        self._last = Estimate(state=self.x.tolist(), covariance=self.P.tolist(), timestamp=0.0, kind="ekf")

    def set_model(self, A: np.ndarray, B: np.ndarray) -> None:
        self.A = np.asarray(A, dtype=float)
        self.B = np.asarray(B, dtype=float)

    def _default_f(self, x: np.ndarray, u: np.ndarray, dt: float) -> np.ndarray:
        return x + (self.A @ x + self.B @ u) * dt

    def _jacobian_f(self, x: np.ndarray, u: np.ndarray, dt: float, eps: float = 1e-6) -> np.ndarray:
        F = np.zeros((self.n, self.n))
        fx = self.f(x, u, dt)
        for i in range(self.n):
            xp = x.copy()
            xp[i] += eps
            F[:, i] = (self.f(xp, u, dt) - fx) / eps
        return F

    def _jacobian_h(self, x: np.ndarray, eps: float = 1e-6) -> np.ndarray:
        H = np.zeros((self.n, self.n))
        hx = self.h(x)
        for i in range(self.n):
            xp = x.copy()
            xp[i] += eps
            H[:, i] = (self.h(xp) - hx) / eps
        return H

    def predict(self, u: Optional[List[float]], dt: float) -> Estimate:
        uu = np.zeros(self.B.shape[1]) if u is None else np.asarray(u, dtype=float)
        x_prev = self.x.copy()
        F = self._jacobian_f(self.x, uu, dt)
        self.x = self.f(self.x, uu, dt)
        self.P = F @ self.P @ F.T + self.Q
        self._last = Estimate(
            state=self.x.tolist(),
            covariance=self.P.tolist(),
            timestamp=self._last.timestamp + dt,
            prediction_error=(self.x - x_prev).tolist(),
            kind="ekf",
        )
        return self._last

    def update(self, z: Dict[str, float]) -> Estimate:
        zz = _dict_to_vector(z, self.x)
        H = self._jacobian_h(self.x)
        y = zz - self.h(self.x)
        S = H @ self.P @ H.T + self.R
        K = self.P @ H.T @ np.linalg.inv(S)
        self.x = self.x + K @ y
        self.P = (np.eye(self.n) - K @ H) @ self.P
        conf = float(1.0 / (1.0 + np.linalg.norm(y)))
        self._last = Estimate(
            state=self.x.tolist(),
            covariance=self.P.tolist(),
            timestamp=self._last.timestamp,
            innovation=y.tolist(),
            residual=y.tolist(),
            confidence=conf,
            kind="ekf",
        )
        return self._last

    def get_estimate(self) -> Estimate:
        return self._last


class UnscentedKalmanFilter(EstimatorBase):
    """Unscented KF (additive noise) for the 12-state quadrotor."""

    kind = EstimatorKind.UKF

    def __init__(self, n: int = 12, alpha: float = 1e-3, beta: float = 2.0, kappa: float = 0.0) -> None:
        self.n = n
        self.x = np.zeros(n)
        self.P = np.eye(n)
        self.Q = np.eye(n) * 0.01
        self.R = np.eye(n) * 0.1
        self.A = np.eye(n)
        self.B = np.zeros((n, 4))
        self.alpha, self.beta, self.kappa = alpha, beta, kappa
        self._last = Estimate(state=self.x.tolist(), covariance=self.P.tolist(), timestamp=0.0, kind="ukf")

    def set_model(self, A: np.ndarray, B: np.ndarray) -> None:
        self.A = np.asarray(A, dtype=float)
        self.B = np.asarray(B, dtype=float)

    def _weights(self) -> tuple:
        lam = self.alpha**2 * (self.n + self.kappa) - self.n
        c = self.n + lam
        wm = np.full(2 * self.n + 1, 1.0 / (2.0 * c))
        wc = np.full(2 * self.n + 1, 1.0 / (2.0 * c))
        wm[0] = lam / c
        wc[0] = lam / c + (1.0 - self.alpha**2 + self.beta)
        return lam, wm, wc

    def _sigma_points(self, x: np.ndarray, P: np.ndarray) -> np.ndarray:
        lam, _, _ = self._weights()
        try:
            S = np.linalg.cholesky((self.n + lam) * P)
        except np.linalg.LinAlgError:
            S = np.linalg.cholesky((self.n + lam) * (P + np.eye(self.n) * 1e-9))
        pts = np.zeros((2 * self.n + 1, self.n))
        pts[0] = x
        for i in range(self.n):
            pts[i + 1] = x + S[:, i]
            pts[i + 1 + self.n] = x - S[:, i]
        return pts

    def _fx(self, x: np.ndarray, u: np.ndarray, dt: float) -> np.ndarray:
        return x + (self.A @ x + self.B @ u) * dt

    def predict(self, u: Optional[List[float]], dt: float) -> Estimate:
        uu = np.zeros(self.B.shape[1]) if u is None else np.asarray(u, dtype=float)
        x_prev = self.x.copy()
        _, wm, wc = self._weights()
        sig = self._sigma_points(self.x, self.P)
        sig_p = np.array([self._fx(s, uu, dt) for s in sig])
        self.x = np.sum(wm[:, None] * sig_p, axis=0)
        self.P = self.Q.copy()
        for i in range(sig_p.shape[0]):
            d = sig_p[i] - self.x
            self.P += wc[i] * np.outer(d, d)
        self._last = Estimate(
            state=self.x.tolist(),
            covariance=self.P.tolist(),
            timestamp=self._last.timestamp + dt,
            prediction_error=(self.x - x_prev).tolist(),
            kind="ukf",
        )
        return self._last

    def update(self, z: Dict[str, float]) -> Estimate:
        zz = _dict_to_vector(z, self.x)
        _, wm, wc = self._weights()
        sig = self._sigma_points(self.x, self.P)
        # Identity measurement model
        Z = sig.copy()
        z_pred = np.sum(wm[:, None] * Z, axis=0)
        Pzz = self.R.copy()
        Pxz = np.zeros((self.n, self.n))
        for i in range(Z.shape[0]):
            dz = Z[i] - z_pred
            dx = sig[i] - self.x
            Pzz += wc[i] * np.outer(dz, dz)
            Pxz += wc[i] * np.outer(dx, dz)
        K = Pxz @ np.linalg.inv(Pzz)
        y = zz - z_pred
        self.x = self.x + K @ y
        self.P = self.P - K @ Pzz @ K.T
        conf = float(1.0 / (1.0 + np.linalg.norm(y)))
        self._last = Estimate(
            state=self.x.tolist(),
            covariance=self.P.tolist(),
            timestamp=self._last.timestamp,
            innovation=y.tolist(),
            residual=y.tolist(),
            confidence=conf,
            kind="ukf",
        )
        return self._last

    def get_estimate(self) -> Estimate:
        return self._last


class SensorFusion:
    """Combine heterogeneous sensor dictionaries into a KF measurement vector."""

    @staticmethod
    def fuse(readings: Dict[str, Dict[str, float]], mode: str = "gps_imu") -> Dict[str, float]:
        out: Dict[str, float] = {}
        gps = readings.get("gps", {})
        imu = readings.get("imu", {})
        compass = readings.get("compass", {})
        camera = readings.get("camera", {})
        lidar = readings.get("lidar", {})

        if "gps" in mode or mode.startswith("gps"):
            if "alt" in gps:
                out["z"] = float(gps["alt"])
            # Prefer local ENU meters when present
            if "x" in gps:
                out["x"] = float(gps["x"])
            elif "lat" in gps:
                out["x"] = float(gps.get("lat", 0.0)) * 1e5
            if "y" in gps:
                out["y"] = float(gps["y"])
            elif "lon" in gps:
                out["y"] = float(gps.get("lon", 0.0)) * 1e5

        if "imu" in mode:
            for k in ("roll", "pitch", "yaw", "gx", "gy", "gz", "ax", "ay", "az"):
                if k in imu:
                    mapped = {"gx": "p", "gy": "q", "gz": "r"}.get(k, k)
                    out[mapped] = float(imu[k])

        if "compass" in mode and "heading" in compass:
            out["yaw"] = float(compass["heading"])
            out["heading"] = float(compass["heading"])

        if "camera" in mode and camera:
            # Placeholder visual odometry hooks
            out.setdefault("x", float(camera.get("vo_x", out.get("x", 0.0))))
            out.setdefault("y", float(camera.get("vo_y", out.get("y", 0.0))))

        if "lidar" in mode and "range_min_m" in lidar:
            out.setdefault("z", float(lidar.get("range_min_m", out.get("z", 0.0))))

        return out


class EstimatorManager:
    """Runtime switching between estimators (Phase 4)."""

    def __init__(self) -> None:
        self._estimators: Dict[str, EstimatorBase] = {
            "kf": ClassicalKalmanFilter(),
            "ekf": ExtendedKalmanFilter(),
            "ukf": UnscentedKalmanFilter(),
        }
        self.active = "kf"
        self.fusion_mode = "gps_imu"

    def set_active(self, name: str) -> None:
        if name not in self._estimators:
            raise KeyError(name)
        self.active = name

    def get(self) -> EstimatorBase:
        return self._estimators[self.active]

    def register(self, name: str, estimator: EstimatorBase) -> None:
        self._estimators[name] = estimator

    def list_estimators(self) -> List[str]:
        return list(self._estimators.keys())
