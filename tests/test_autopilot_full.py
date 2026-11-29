"""
Comprehensive unit tests for Phases 3–10 autopilot platform.
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(BACKEND))

from autopilot.sensors import SensorFactory, SensorKind, SensorManager
from autopilot.estimators import EstimatorManager, SensorFusion, ClassicalKalmanFilter
from autopilot.dynamics import FlightDynamics, DynamicsMode, DynamicsParams
from autopilot.controllers import ControllerManager, compute_step_metrics
from autopilot.mission import MissionPlanner, Waypoint, MissionCommand
from autopilot.navigation import NavigationStack, Pose3D, Obstacle
from autopilot.environment import EnvironmentManager
from autopilot.telemetry import TelemetryRecorder, TelemetryFrame
from autopilot.analysis import AnalysisEngine
from autopilot_services import AutopilotServices


def test_sensors_suite():
    mgr = SensorManager()
    assert len(mgr.list_sensors()) >= 13
    out = mgr.feed_from_state_vector([1, 2, 3, 0, 0, 0, 0.1, 0, 0.2, 0, 0, 0])
    assert len(out) > 0


def test_estimators_all_kinds():
    mgr = EstimatorManager()
    for name in ("kf", "ekf", "ukf"):
        mgr.set_active(name)
        e = mgr.get()
        e.predict([1, 0, 0, 0], 0.01)
        est = e.update({"z": 2.0, "x": 0.1})
        assert len(est.state) == 12
        assert est.confidence > 0


def test_sensor_fusion_modes():
    readings = {
        "gps": {"lat": 1e-5, "lon": 2e-5, "alt": 4.0},
        "imu": {"roll": 0.1, "yaw": 0.2, "gx": 0, "gy": 0, "gz": 0},
        "compass": {"heading": 0.3},
        "lidar": {"range_min_m": 3.5},
        "camera": {"vo_x": 1.0, "vo_y": 2.0},
    }
    for mode in ("gps_imu", "gps_imu_compass", "gps_imu_camera", "gps_imu_lidar"):
        z = SensorFusion.fuse(readings, mode=mode)
        assert isinstance(z, dict)


def test_dynamics_linear_nonlinear():
    dyn = FlightDynamics(DynamicsParams(drag_lin=0.1, wind=(0.1, 0, 0)), DynamicsMode.LINEAR)
    x = np.zeros(12)
    u = np.array([12.0, 0, 0, 0])
    x2 = dyn.step(x, u, 0.01)
    assert x2[2] != 0 or x2[5] != 0
    dyn.set_mode("nonlinear")
    x3 = dyn.step(x, u, 0.01)
    assert np.all(np.isfinite(x3))
    snap = dyn.snapshot()
    assert "A" in snap and snap["mode"] == "nonlinear"


def test_controllers_switch_and_metrics():
    cm = ControllerManager()
    for name in cm.list_controllers():
        cm.set_active(name)
        u = cm.compute([0] * 12, [0, 0, 3, 0, 0, 0, 0, 0, 0, 0, 0, 0])
        assert len(u) == 4
    m = compute_step_metrics([0, 1, 2, 3, 4], [0, 1.5, 2.8, 3.0, 3.0], [[1, 0, 0, 0]] * 5, 3.0)
    assert m.steady_state_error < 0.5


def test_mission_save_load(tmp_path):
    mp = MissionPlanner(storage_dir=tmp_path)
    m = mp.create("t1")
    mp.add_waypoint(m.id, Waypoint(1, 2, 3, priority=5))
    path = mp.save(m.id)
    mp2 = MissionPlanner(storage_dir=tmp_path)
    loaded = mp2.load(path)
    assert loaded.name == "t1"
    assert len(loaded.items) == 1


def test_navigation_geofence_and_avoidance():
    nav = NavigationStack()
    start = Pose3D(0, 0, 2)
    goal = Pose3D(10, 0, 2)
    traj = nav.plan_to(start, goal)
    assert len(traj.points) > 2
    nav.add_obstacle(Obstacle(5, 0, 2))
    sp = nav.next_setpoint(Pose3D(4, 0, 2))
    assert abs(sp.y) > 0.01 or abs(sp.x - 4) > 0.01
    assert not nav.geofence.contains(Pose3D(100, 0, 1))
    clamped = nav.geofence.clamp(Pose3D(100, 0, 1))
    assert clamped.x <= nav.geofence.x_max


def test_environment_weather():
    env = EnvironmentManager()
    env.set_wind(1, -1, 0.1)
    env.set_weather(fog=0.5, rain=0.2)
    env.set_time_of_day(22)
    assert env.state.lighting < 0.5
    env.inject_random_disturbance(1.0)
    ax = env.process_noise_accel()
    assert len(ax) == 3


def test_telemetry_export(tmp_path):
    rec = TelemetryRecorder(storage_dir=tmp_path)
    rec.start()
    rec.append(TelemetryFrame(timestamp=time.time(), x_true=[0]*12, u=[1, 0, 0, 0], controller="lqg"))
    rec.stop()
    jp = rec.export_json(tmp_path / "t.json")
    cp = rec.export_csv(tmp_path / "t.csv")
    assert jp.exists() and cp.exists()
    n = rec.load_replay(jp)
    assert n == 1
    assert rec.replay_next() is not None


def test_analysis_engine():
    eng = AnalysisEngine()
    t = list(np.linspace(0, 5, 50))
    z = [3 * (1 - np.exp(-ti)) for ti in t]
    u = [[1, 0, 0, 0] for _ in t]
    r = eng.controller_performance(t, z, u, 3.0, "pid")
    assert "overshoot" in r.metrics
    xt = [[0, 0, zi, 0, 0, 0, 0, 0, 0, 0, 0, 0] for zi in z]
    xh = [[0, 0, zi + 0.05, 0, 0, 0, 0, 0, 0, 0, 0, 0] for zi in z]
    assert eng.estimation_accuracy(t, xt, xh).metrics["rmse_position"] > 0


def test_autopilot_services_soft_sim_and_goto():
    svc = AutopilotServices()
    snap = svc.start_soft_sim(target_z=2.5)
    assert snap["soft_sim_running"] is True
    time.sleep(0.25)
    svc.step_once()
    g = svc.goto(2.0, -1.0, 2.5)
    assert "mission_id" in g
    svc.controllers.set_active("pid")
    svc.estimators.set_active("ekf")
    svc.dynamics.set_mode(DynamicsMode.NONLINEAR)
    svc.environment.set_wind(0.5, 0, 0)
    full = svc.build_full_analysis()
    assert "controller" in full
    cmp_ = svc.compare_controllers_run(["lqg", "pid"], time_span=1.0, target_z=2.0)
    assert "best_by_sse" in cmp_
    svc.emergency_stop()
    svc.stop_soft_sim()
    assert svc.soft_sim_running is False


def test_fastapi_router_import():
    from autopilot_api import router
    paths = [getattr(r, "path", None) for r in router.routes]
    assert "/api/gcs/snapshot" in paths
    assert "/api/goto" in paths
    assert "/api/analysis/full" in paths
