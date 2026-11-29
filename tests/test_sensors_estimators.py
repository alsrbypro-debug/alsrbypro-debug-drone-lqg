"""
Unit tests for Phase-3 sensor abstraction and Phase-4 estimators.

Run from project root:
    python -m pytest tests/ -q
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from autopilot.sensors import SensorFactory, SensorKind, SensorManager
from autopilot.estimators import (
    ClassicalKalmanFilter,
    ExtendedKalmanFilter,
    EstimatorManager,
    SensorFusion,
    UnscentedKalmanFilter,
)


@pytest.fixture
def manager() -> SensorManager:
    return SensorManager()


def test_default_suite_covers_all_kinds(manager: SensorManager):
    kinds = {s["kind"] for s in manager.list_sensors()}
    expected = {k.value for k in SensorKind}
    assert expected.issubset(kinds)
    assert len(manager.list_sensors()) >= 13


def test_feed_truth_publishes_enabled_sensors(manager: SensorManager):
    published = manager.feed_truth(
        {
            "x": 1.0,
            "y": 2.0,
            "z": 3.0,
            "alt": 3.0,
            "roll": 0.1,
            "pitch": 0.0,
            "yaw": 0.2,
            "ax": 0.0,
            "ay": 0.0,
            "az": 9.81,
            "p": 0.0,
            "q": 0.0,
            "r": 0.0,
            "heading": 0.2,
            "range": 3.0,
        }
    )
    assert len(published) > 0
    snap = manager.snapshot()
    assert snap["sensor_count"] >= 13
    assert len(snap["latest"]) > 0


def test_disable_and_calibrate(manager: SensorManager):
    assert manager.set_enabled("gps", False) is True
    gps = next(s for s in manager.list_sensors() if s["name"] == "gps")
    assert gps["enabled"] is False
    assert manager.set_enabled("gps", True) is True
    manager.feed_from_state_vector([0, 0, 2, 0, 0, 0, 0, 0, 0, 0, 0, 0])
    diag = manager.calibrate("gps")
    assert diag is not None
    assert diag["calibrated"] is True


def test_packet_loss_simulation():
    s = SensorFactory.create(SensorKind.ALTIMETER, packet_loss=1.0)
    mgr = SensorManager(sensors=[s])
    out = mgr.feed_truth({"z": 5.0, "alt": 5.0})
    assert out == []
    assert s.diagnostics()["health"]["dropped_count"] >= 1


def test_factory_unknown_kind():
    with pytest.raises(ValueError):
        SensorFactory.create("not_a_sensor")  # type: ignore[arg-type]


def test_classical_kf_predict_update():
    kf = ClassicalKalmanFilter()
    est = kf.predict([1, 0, 0, 0], 0.01)
    assert len(est.state) == 12
    est2 = kf.update({"z": 1.0, "x": 0.0, "y": 0.0})
    assert est2.confidence > 0
    assert len(est2.innovation) == 12


def test_ekf_and_ukf_run():
    for Est in (ExtendedKalmanFilter, UnscentedKalmanFilter):
        est = Est()
        est.predict([0, 0, 0, 0], 0.01)
        out = est.update({"z": 2.0})
        assert out.kind in ("ekf", "ukf")
        assert np.isfinite(out.state).all() if hasattr(np.isfinite(out.state), "all") else True


def test_estimator_manager_switch():
    mgr = EstimatorManager()
    assert "kf" in mgr.list_estimators()
    assert "ekf" in mgr.list_estimators()
    assert "ukf" in mgr.list_estimators()
    mgr.set_active("ekf")
    assert mgr.active == "ekf"
    with pytest.raises(KeyError):
        mgr.set_active("nope")


def test_sensor_fusion_modes():
    readings = {
        "gps": {"lat": 0.00001, "lon": 0.00002, "alt": 3.0},
        "imu": {"roll": 0.1, "pitch": 0.0, "yaw": 0.2, "gx": 0, "gy": 0, "gz": 0},
        "compass": {"heading": 0.25},
    }
    z = SensorFusion.fuse(readings, mode="gps_imu_compass")
    assert "z" in z and "yaw" in z
