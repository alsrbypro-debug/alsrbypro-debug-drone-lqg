"""
SensorManager — central registry, time sync, publishing bus, diagnostics.
"""

from __future__ import annotations

import logging
import threading
import time
from typing import Any, Callable, Dict, List, Optional

from .base import SensorBase, SensorData
from .factory import SensorFactory
from .types import SensorKind

logger = logging.getLogger("autopilot.sensors")

Publisher = Callable[[SensorData], None]


class SensorManager:
    """
    Owns all sensors, feeds them truth samples, and publishes SensorData.

    Designed for both numeric simulation and Webots telemetry injection.
    """

    def __init__(self, sensors: Optional[List[SensorBase]] = None) -> None:
        self._lock = threading.RLock()
        self._sensors: Dict[str, SensorBase] = {}
        self._by_name: Dict[str, str] = {}
        self._subscribers: List[Publisher] = []
        self._latest: Dict[str, SensorData] = {}
        self._clock_offset_s = 0.0
        self._created_at = time.time()
        for s in sensors or SensorFactory.create_default_suite():
            self.register(s)

    def register(self, sensor: SensorBase) -> str:
        with self._lock:
            self._sensors[sensor.sensor_id] = sensor
            self._by_name[sensor.name] = sensor.sensor_id
            logger.info("Registered sensor %s (%s)", sensor.name, sensor.kind.value)
            return sensor.sensor_id

    def unregister(self, sensor_id: str) -> None:
        with self._lock:
            sensor = self._sensors.pop(sensor_id, None)
            if sensor:
                self._by_name.pop(sensor.name, None)
                self._latest.pop(sensor_id, None)

    def subscribe(self, callback: Publisher) -> None:
        self._subscribers.append(callback)

    def set_enabled(self, name_or_id: str, enabled: bool) -> bool:
        sensor = self._resolve(name_or_id)
        if not sensor:
            return False
        if enabled:
            sensor.enable()
        else:
            sensor.disable()
        return True

    def calibrate(self, name_or_id: str) -> Optional[Dict[str, Any]]:
        sensor = self._resolve(name_or_id)
        if not sensor:
            return None
        health = sensor.calibrate()
        return sensor.diagnostics()

    def now(self) -> float:
        return time.time() + self._clock_offset_s

    def sync_time(self, reference_unix_s: float) -> None:
        """Align manager clock to an external reference (e.g., Webots host time)."""
        self._clock_offset_s = float(reference_unix_s) - time.time()

    def feed_truth(self, truth: Dict[str, float], timestamp: Optional[float] = None) -> List[SensorData]:
        """
        Inject one physics sample into all sensors.

        `truth` keys commonly include:
        x,y,z, vx,vy,vz, roll,pitch,yaw, p,q,r, ax,ay,az, heading, range, ...
        """
        ts = self.now() if timestamp is None else float(timestamp)
        published: List[SensorData] = []
        with self._lock:
            sensors = list(self._sensors.values())
        for sensor in sensors:
            data = sensor.inject_truth(truth, timestamp=ts)
            if data:
                published.append(data)
                self._publish(data)
            for delayed in sensor.poll_delayed(ts):
                published.append(delayed)
                self._publish(delayed)
        return published

    def feed_from_state_vector(
        self,
        x: List[float],
        *,
        u: Optional[List[float]] = None,
        timestamp: Optional[float] = None,
        extra: Optional[Dict[str, float]] = None,
    ) -> List[SensorData]:
        """Convenience mapper from the project's 12-state vector."""
        # x = [x,y,z, vx,vy,vz, phi,theta,psi, p,q,r]
        truth = {
            "x": float(x[0]) if len(x) > 0 else 0.0,
            "y": float(x[1]) if len(x) > 1 else 0.0,
            "z": float(x[2]) if len(x) > 2 else 0.0,
            "vx": float(x[3]) if len(x) > 3 else 0.0,
            "vy": float(x[4]) if len(x) > 4 else 0.0,
            "vz": float(x[5]) if len(x) > 5 else 0.0,
            "roll": float(x[6]) if len(x) > 6 else 0.0,
            "pitch": float(x[7]) if len(x) > 7 else 0.0,
            "yaw": float(x[8]) if len(x) > 8 else 0.0,
            "phi": float(x[6]) if len(x) > 6 else 0.0,
            "theta": float(x[7]) if len(x) > 7 else 0.0,
            "psi": float(x[8]) if len(x) > 8 else 0.0,
            "p": float(x[9]) if len(x) > 9 else 0.0,
            "q": float(x[10]) if len(x) > 10 else 0.0,
            "r": float(x[11]) if len(x) > 11 else 0.0,
            "gx": float(x[9]) if len(x) > 9 else 0.0,
            "gy": float(x[10]) if len(x) > 10 else 0.0,
            "gz": float(x[11]) if len(x) > 11 else 0.0,
            "alt": float(x[2]) if len(x) > 2 else 0.0,
            "heading": float(x[8]) if len(x) > 8 else 0.0,
            "range": float(x[2]) if len(x) > 2 else 0.0,
            "ax": 0.0,
            "ay": 0.0,
            "az": 9.81,
        }
        if u and len(u) > 0:
            # crude vertical accel proxy from thrust channel
            truth["az"] = 9.81 + float(u[0]) * 0.05
        if extra:
            truth.update(extra)
        return self.feed_truth(truth, timestamp=timestamp)

    def snapshot(self) -> Dict[str, Any]:
        with self._lock:
            latest = {sid: d.to_dict() for sid, d in self._latest.items()}
            sensors = [s.diagnostics() for s in self._sensors.values()]
        return {
            "clock": self.now(),
            "sensor_count": len(sensors),
            "sensors": sensors,
            "latest": latest,
        }

    def list_sensors(self) -> List[Dict[str, Any]]:
        with self._lock:
            return [s.diagnostics() for s in self._sensors.values()]

    def get_history(self, name_or_id: str, n: int = 50) -> List[Dict[str, Any]]:
        sensor = self._resolve(name_or_id)
        if not sensor:
            return []
        return [d.to_dict() for d in sensor.history(n)]

    def _publish(self, data: SensorData) -> None:
        with self._lock:
            self._latest[data.sensor_id] = data
        for cb in list(self._subscribers):
            try:
                cb(data)
            except Exception as exc:  # noqa: BLE001
                logger.exception("Sensor subscriber failed: %s", exc)

    def _resolve(self, name_or_id: str) -> Optional[SensorBase]:
        with self._lock:
            if name_or_id in self._sensors:
                return self._sensors[name_or_id]
            sid = self._by_name.get(name_or_id)
            return self._sensors.get(sid) if sid else None


# Process-wide singleton used by FastAPI routes (extends existing backend)
_sensor_manager: Optional[SensorManager] = None


def get_sensor_manager() -> SensorManager:
    global _sensor_manager
    if _sensor_manager is None:
        _sensor_manager = SensorManager()
    return _sensor_manager
