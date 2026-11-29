"""Concrete sensor implementations."""

from __future__ import annotations

from typing import Dict

from .base import SensorBase
from .types import SensorConfig, SensorKind


class GpsSensor(SensorBase):
    def _measure(self, truth: Dict[str, float], timestamp: float) -> Dict[str, float]:
        # Local ENU meters + optional lat/lon proxy (1e-5 deg ≈ 1.1 m)
        x = truth.get("x", 0.0)
        y = truth.get("y", 0.0)
        return {
            "x": x,
            "y": y,
            "lat": truth.get("lat", x * 1e-5),
            "lon": truth.get("lon", y * 1e-5),
            "alt": truth.get("alt", truth.get("z", 0.0)),
            "fix_count": truth.get("fix_count", 10.0),
            "hdop": truth.get("hdop", 1.0),
        }


class ImuSensor(SensorBase):
    def _measure(self, truth: Dict[str, float], timestamp: float) -> Dict[str, float]:
        return {
            "ax": truth.get("ax", 0.0),
            "ay": truth.get("ay", 0.0),
            "az": truth.get("az", 9.81),
            "gx": truth.get("gx", truth.get("p", 0.0)),
            "gy": truth.get("gy", truth.get("q", 0.0)),
            "gz": truth.get("gz", truth.get("r", 0.0)),
            "roll": truth.get("roll", truth.get("phi", 0.0)),
            "pitch": truth.get("pitch", truth.get("theta", 0.0)),
            "yaw": truth.get("yaw", truth.get("psi", 0.0)),
        }


class AccelerometerSensor(SensorBase):
    def _measure(self, truth: Dict[str, float], timestamp: float) -> Dict[str, float]:
        return {
            "ax": truth.get("ax", 0.0),
            "ay": truth.get("ay", 0.0),
            "az": truth.get("az", 9.81),
        }


class GyroscopeSensor(SensorBase):
    def _measure(self, truth: Dict[str, float], timestamp: float) -> Dict[str, float]:
        return {
            "gx": truth.get("gx", truth.get("p", 0.0)),
            "gy": truth.get("gy", truth.get("q", 0.0)),
            "gz": truth.get("gz", truth.get("r", 0.0)),
        }


class CompassSensor(SensorBase):
    def _measure(self, truth: Dict[str, float], timestamp: float) -> Dict[str, float]:
        return {"heading": truth.get("heading", truth.get("yaw", truth.get("psi", 0.0)))}


class MagnetometerSensor(SensorBase):
    def _measure(self, truth: Dict[str, float], timestamp: float) -> Dict[str, float]:
        return {
            "mx": truth.get("mx", 0.2),
            "my": truth.get("my", 0.0),
            "mz": truth.get("mz", 0.4),
        }


class AltimeterSensor(SensorBase):
    def _measure(self, truth: Dict[str, float], timestamp: float) -> Dict[str, float]:
        return {"altitude": truth.get("alt", truth.get("z", 0.0))}


class BarometerSensor(SensorBase):
    def _measure(self, truth: Dict[str, float], timestamp: float) -> Dict[str, float]:
        alt = truth.get("alt", truth.get("z", 0.0))
        # ISA approximation: P = 101325 * (1 - 2.25577e-5 * h)^5.25588
        pressure = 101325.0 * max(0.0, (1.0 - 2.25577e-5 * alt)) ** 5.25588
        return {"pressure_pa": pressure, "altitude": alt}


class CameraSensor(SensorBase):
    def _measure(self, truth: Dict[str, float], timestamp: float) -> Dict[str, float]:
        return {
            "fps": self.config.rate_hz,
            "width": self.config.metadata.get("width", 480.0),
            "height": self.config.metadata.get("height", 270.0),
        }


class DepthCameraSensor(SensorBase):
    def _measure(self, truth: Dict[str, float], timestamp: float) -> Dict[str, float]:
        return {
            "min_depth_m": truth.get("min_depth", 0.2),
            "max_depth_m": truth.get("max_depth", 20.0),
            "center_depth_m": truth.get("center_depth", truth.get("range", 5.0)),
        }


class LidarSensor(SensorBase):
    def _measure(self, truth: Dict[str, float], timestamp: float) -> Dict[str, float]:
        return {
            "range_min_m": truth.get("lidar_min", 0.1),
            "range_max_m": truth.get("lidar_max", 30.0),
            "scan_points": self.config.metadata.get("scan_points", 360.0),
        }


class DistanceSensor(SensorBase):
    def _measure(self, truth: Dict[str, float], timestamp: float) -> Dict[str, float]:
        return {"distance_m": truth.get("distance", truth.get("range", 1.0))}


class RangeFinderSensor(SensorBase):
    def _measure(self, truth: Dict[str, float], timestamp: float) -> Dict[str, float]:
        return {"range_m": truth.get("range", truth.get("alt", truth.get("z", 0.0)))}


# Registry map used by SensorFactory
SENSOR_CLASS_MAP = {
    SensorKind.GPS: GpsSensor,
    SensorKind.IMU: ImuSensor,
    SensorKind.ACCELEROMETER: AccelerometerSensor,
    SensorKind.GYROSCOPE: GyroscopeSensor,
    SensorKind.COMPASS: CompassSensor,
    SensorKind.MAGNETOMETER: MagnetometerSensor,
    SensorKind.ALTIMETER: AltimeterSensor,
    SensorKind.BAROMETER: BarometerSensor,
    SensorKind.CAMERA: CameraSensor,
    SensorKind.DEPTH_CAMERA: DepthCameraSensor,
    SensorKind.LIDAR: LidarSensor,
    SensorKind.DISTANCE: DistanceSensor,
    SensorKind.RANGE_FINDER: RangeFinderSensor,
}
