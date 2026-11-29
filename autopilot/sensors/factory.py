"""SensorFactory — create configured sensor instances by kind."""

from __future__ import annotations

from typing import Optional

from .base import SensorBase
from .devices import SENSOR_CLASS_MAP
from .types import (
    LatencyConfig,
    NoiseConfig,
    ReliabilityConfig,
    SensorConfig,
    SensorKind,
)


class SensorFactory:
    """Factory with sensible defaults for each sensor type."""

    _DEFAULTS = {
        SensorKind.GPS: dict(rate_hz=5.0, std=1.5e-5),  # ~1.5 m in local lat proxy
        SensorKind.IMU: dict(rate_hz=100.0, std=0.02),
        SensorKind.ACCELEROMETER: dict(rate_hz=100.0, std=0.05),
        SensorKind.GYROSCOPE: dict(rate_hz=100.0, std=0.01),
        SensorKind.COMPASS: dict(rate_hz=20.0, std=0.03),
        SensorKind.MAGNETOMETER: dict(rate_hz=20.0, std=0.02),
        SensorKind.ALTIMETER: dict(rate_hz=20.0, std=0.05),
        SensorKind.BAROMETER: dict(rate_hz=20.0, std=20.0),
        SensorKind.CAMERA: dict(rate_hz=15.0, std=0.0),
        SensorKind.DEPTH_CAMERA: dict(rate_hz=15.0, std=0.05),
        SensorKind.LIDAR: dict(rate_hz=10.0, std=0.03),
        SensorKind.DISTANCE: dict(rate_hz=30.0, std=0.02),
        SensorKind.RANGE_FINDER: dict(rate_hz=30.0, std=0.02),
    }

    @classmethod
    def create(
        cls,
        kind: SensorKind,
        name: Optional[str] = None,
        *,
        enabled: bool = True,
        rate_hz: Optional[float] = None,
        noise_std: Optional[float] = None,
        latency_s: float = 0.0,
        packet_loss: float = 0.0,
        failure_probability: float = 0.0,
    ) -> SensorBase:
        if kind not in SENSOR_CLASS_MAP:
            raise ValueError(f"Unsupported sensor kind: {kind}")
        defaults = cls._DEFAULTS[kind]
        cfg = SensorConfig(
            name=name or kind.value,
            kind=kind,
            enabled=enabled,
            rate_hz=float(rate_hz if rate_hz is not None else defaults["rate_hz"]),
            noise=NoiseConfig(std=float(noise_std if noise_std is not None else defaults["std"])),
            latency=LatencyConfig(delay_s=latency_s),
            reliability=ReliabilityConfig(
                packet_loss=packet_loss,
                failure_probability=failure_probability,
            ),
        )
        return SENSOR_CLASS_MAP[kind](cfg)

    @classmethod
    def create_default_suite(cls) -> list[SensorBase]:
        """Standard suite for the quadrotor imaging UAV."""
        kinds = [
            SensorKind.GPS,
            SensorKind.IMU,
            SensorKind.ACCELEROMETER,
            SensorKind.GYROSCOPE,
            SensorKind.COMPASS,
            SensorKind.MAGNETOMETER,
            SensorKind.ALTIMETER,
            SensorKind.BAROMETER,
            SensorKind.CAMERA,
            SensorKind.DEPTH_CAMERA,
            SensorKind.LIDAR,
            SensorKind.DISTANCE,
            SensorKind.RANGE_FINDER,
        ]
        return [cls.create(k) for k in kinds]
