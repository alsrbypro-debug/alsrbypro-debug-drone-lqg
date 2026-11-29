"""Shared sensor enumerations and configuration dataclasses."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Dict


class SensorKind(str, Enum):
    GPS = "gps"
    IMU = "imu"
    ACCELEROMETER = "accelerometer"
    GYROSCOPE = "gyroscope"
    COMPASS = "compass"
    MAGNETOMETER = "magnetometer"
    ALTIMETER = "altimeter"
    BAROMETER = "barometer"
    CAMERA = "camera"
    DEPTH_CAMERA = "depth_camera"
    LIDAR = "lidar"
    DISTANCE = "distance"
    RANGE_FINDER = "range_finder"


@dataclass
class NoiseConfig:
    """Gaussian noise and bias for a sensor channel."""

    std: float = 0.0
    bias: float = 0.0
    bias_walk_std: float = 0.0


@dataclass
class LatencyConfig:
    """Fixed + jitter latency in seconds."""

    delay_s: float = 0.0
    jitter_s: float = 0.0


@dataclass
class ReliabilityConfig:
    """Packet loss and hard failure simulation."""

    packet_loss: float = 0.0  # 0..1
    failure_probability: float = 0.0  # per update
    recovery_probability: float = 0.05


@dataclass
class SensorConfig:
    """Runtime configuration for any sensor instance."""

    name: str
    kind: SensorKind
    enabled: bool = True
    rate_hz: float = 50.0
    noise: NoiseConfig = field(default_factory=NoiseConfig)
    latency: LatencyConfig = field(default_factory=LatencyConfig)
    reliability: ReliabilityConfig = field(default_factory=ReliabilityConfig)
    calibrated: bool = False
    metadata: Dict[str, float] = field(default_factory=dict)
