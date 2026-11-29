"""
Sensor base classes, health model, and unified SensorData payload.
"""

from __future__ import annotations

import time
import uuid
from abc import ABC, abstractmethod
from collections import deque
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Deque, Dict, List, Optional, Sequence

import numpy as np

from .types import SensorConfig, SensorKind


class SensorStatus(str, Enum):
    OK = "ok"
    DEGRADED = "degraded"
    FAILED = "failed"
    DISABLED = "disabled"
    CALIBRATING = "calibrating"
    NO_DATA = "no_data"


@dataclass
class SensorHealth:
    status: SensorStatus = SensorStatus.NO_DATA
    message: str = ""
    update_hz: float = 0.0
    last_update_s: float = 0.0
    packet_loss_rate: float = 0.0
    failure_active: bool = False
    calibrated: bool = False
    sample_count: int = 0
    dropped_count: int = 0


@dataclass
class SensorData:
    """Unified sensor message published by every sensor module."""

    sensor_id: str
    name: str
    kind: SensorKind
    timestamp: float
    values: Dict[str, float]
    frame: Optional[bytes] = None
    covariance: Optional[List[float]] = None
    quality: float = 1.0
    health: SensorHealth = field(default_factory=SensorHealth)
    sequence: int = 0
    meta: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "sensor_id": self.sensor_id,
            "name": self.name,
            "kind": self.kind.value,
            "timestamp": self.timestamp,
            "values": self.values,
            "has_frame": self.frame is not None,
            "covariance": self.covariance,
            "quality": self.quality,
            "health": {
                "status": self.health.status.value,
                "message": self.health.message,
                "update_hz": self.health.update_hz,
                "last_update_s": self.health.last_update_s,
                "packet_loss_rate": self.health.packet_loss_rate,
                "failure_active": self.health.failure_active,
                "calibrated": self.health.calibrated,
                "sample_count": self.health.sample_count,
                "dropped_count": self.health.dropped_count,
            },
            "sequence": self.sequence,
            "meta": self.meta,
        }


class SensorBase(ABC):
    """Abstract sensor with noise, latency, packet loss, and failure effects."""

    def __init__(self, config: SensorConfig) -> None:
        self.config = config
        self.sensor_id = str(uuid.uuid4())
        self._seq = 0
        self._bias = float(config.noise.bias)
        self._rng = np.random.default_rng()
        self._health = SensorHealth(calibrated=config.calibrated)
        self._history: Deque[SensorData] = deque(maxlen=500)
        self._latency_buffer: Deque[SensorData] = deque()
        self._last_emit_t = 0.0
        self._update_times: Deque[float] = deque(maxlen=40)
        self._failed = False

    @property
    def kind(self) -> SensorKind:
        return self.config.kind

    @property
    def name(self) -> str:
        return self.config.name

    @property
    def enabled(self) -> bool:
        return self.config.enabled

    def enable(self) -> None:
        self.config.enabled = True
        if self._health.status == SensorStatus.DISABLED:
            self._health.status = SensorStatus.NO_DATA

    def disable(self) -> None:
        self.config.enabled = False
        self._health.status = SensorStatus.DISABLED
        self._health.message = "disabled by operator"

    def calibrate(self, samples: Optional[Sequence[Dict[str, float]]] = None) -> SensorHealth:
        """Simple bias calibration using provided or historical samples."""
        self._health.status = SensorStatus.CALIBRATING
        vals: List[Dict[str, float]] = list(samples or [])
        if not vals:
            vals = [d.values for d in list(self._history)[-20:]]
        if vals:
            keys = vals[0].keys()
            means = {k: float(np.mean([v.get(k, 0.0) for v in vals])) for k in keys}
            # Store residual mean as bias correction for primary channel if present
            primary = next(iter(means.values()), 0.0)
            self._bias = float(self.config.noise.bias) - primary * 0.0  # keep configured bias
            self.config.metadata.update({f"cal_mean_{k}": v for k, v in means.items()})
        self.config.calibrated = True
        self._health.calibrated = True
        self._health.status = SensorStatus.OK
        self._health.message = "calibration complete"
        return self._health

    def inject_truth(self, truth: Dict[str, float], timestamp: Optional[float] = None) -> Optional[SensorData]:
        """Push ground-truth physical values; sensor applies effects and may publish."""
        now = time.time() if timestamp is None else float(timestamp)
        if not self.config.enabled:
            self._health.status = SensorStatus.DISABLED
            return None

        # Rate limiting
        min_dt = 1.0 / max(self.config.rate_hz, 1e-3)
        if self._last_emit_t and (now - self._last_emit_t) < min_dt * 0.5:
            return None

        # Failure simulation
        rel = self.config.reliability
        if self._failed:
            if self._rng.random() < rel.recovery_probability:
                self._failed = False
            else:
                self._health.status = SensorStatus.FAILED
                self._health.failure_active = True
                self._health.message = "sensor failure active"
                return None
        elif self._rng.random() < rel.failure_probability:
            self._failed = True
            self._health.status = SensorStatus.FAILED
            self._health.failure_active = True
            self._health.message = "simulated hard failure"
            return None

        # Packet loss
        if self._rng.random() < rel.packet_loss:
            self._health.dropped_count += 1
            total = max(1, self._health.sample_count + self._health.dropped_count)
            self._health.packet_loss_rate = self._health.dropped_count / total
            self._health.status = SensorStatus.DEGRADED
            self._health.message = "packet dropped"
            return None

        measured = self._measure(truth, now)
        measured = self._apply_noise(measured)

        self._seq += 1
        self._update_times.append(now)
        self._last_emit_t = now
        hz = 0.0
        if len(self._update_times) >= 2:
            span = self._update_times[-1] - self._update_times[0]
            if span > 0:
                hz = (len(self._update_times) - 1) / span

        self._health = SensorHealth(
            status=SensorStatus.OK,
            message="ok",
            update_hz=hz,
            last_update_s=now,
            packet_loss_rate=self._health.packet_loss_rate,
            failure_active=False,
            calibrated=self.config.calibrated,
            sample_count=self._health.sample_count + 1,
            dropped_count=self._health.dropped_count,
        )

        data = SensorData(
            sensor_id=self.sensor_id,
            name=self.name,
            kind=self.kind,
            timestamp=now,
            values=measured,
            quality=max(0.0, 1.0 - self._health.packet_loss_rate),
            health=self._health,
            sequence=self._seq,
            meta={"rate_hz": self.config.rate_hz},
        )

        # Latency buffer
        delay = self.config.latency.delay_s + float(
            self._rng.normal(0.0, self.config.latency.jitter_s)
            if self.config.latency.jitter_s > 0
            else 0.0
        )
        delay = max(0.0, delay)
        if delay <= 1e-4:
            self._history.append(data)
            return data

        ready_at = now + delay
        self._latency_buffer.append(data)
        # stash ready time in meta
        data.meta["ready_at"] = ready_at
        return None

    def poll_delayed(self, now: Optional[float] = None) -> List[SensorData]:
        """Release latency-buffered packets that are due."""
        t = time.time() if now is None else float(now)
        due: List[SensorData] = []
        remain: Deque[SensorData] = deque()
        while self._latency_buffer:
            item = self._latency_buffer.popleft()
            ready_at = float(item.meta.get("ready_at", t))
            if ready_at <= t:
                item.timestamp = t
                self._history.append(item)
                due.append(item)
            else:
                remain.append(item)
        self._latency_buffer = remain
        return due

    def latest(self) -> Optional[SensorData]:
        return self._history[-1] if self._history else None

    def history(self, n: int = 50) -> List[SensorData]:
        items = list(self._history)
        return items[-n:]

    def diagnostics(self) -> Dict[str, Any]:
        return {
            "sensor_id": self.sensor_id,
            "name": self.name,
            "kind": self.kind.value,
            "enabled": self.enabled,
            "rate_hz": self.config.rate_hz,
            "calibrated": self.config.calibrated,
            "health": {
                "status": self._health.status.value,
                "message": self._health.message,
                "update_hz": self._health.update_hz,
                "packet_loss_rate": self._health.packet_loss_rate,
                "failure_active": self._health.failure_active,
                "sample_count": self._health.sample_count,
                "dropped_count": self._health.dropped_count,
            },
            "noise": {
                "std": self.config.noise.std,
                "bias": self.config.noise.bias,
            },
            "latency_s": self.config.latency.delay_s,
            "packet_loss": self.config.reliability.packet_loss,
        }

    def _apply_noise(self, values: Dict[str, float]) -> Dict[str, float]:
        std = self.config.noise.std
        if self.config.noise.bias_walk_std > 0:
            self._bias += float(self._rng.normal(0.0, self.config.noise.bias_walk_std))
        out: Dict[str, float] = {}
        for k, v in values.items():
            noise = float(self._rng.normal(0.0, std)) if std > 0 else 0.0
            out[k] = float(v) + self._bias + noise
        return out

    @abstractmethod
    def _measure(self, truth: Dict[str, float], timestamp: float) -> Dict[str, float]:
        """Map simulator truth dictionary into sensor-native channels."""
