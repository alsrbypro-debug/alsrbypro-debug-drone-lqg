"""
Composition root for Phase 3–10 autopilot services.

Extends the existing FastAPI/Webots lab — does not replace LQGController or Webots bridge.
"""

from __future__ import annotations

import logging
import math
import sys
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from autopilot.sensors.manager import SensorManager, get_sensor_manager
from autopilot.estimators import EstimatorManager, SensorFusion
from autopilot.controllers import ControllerManager, compute_step_metrics
from autopilot.mission import MissionPlanner, MissionCommand, MissionItem, Waypoint, MissionStatus
from autopilot.environment import EnvironmentManager
from autopilot.environment.zones import get_zone, TERRAIN_ZONES
from autopilot.dynamics import FlightDynamics, DynamicsMode, DynamicsParams
from autopilot.navigation import NavigationStack, Pose3D, Obstacle, distance, Geofence
from autopilot.telemetry import TelemetryRecorder, TelemetryFrame
from autopilot.analysis import AnalysisEngine

from drone_model import QuadcopterModel  # noqa: E402

logger = logging.getLogger("autopilot.services")


class AutopilotServices:
    """DI-friendly singleton owning sensors, estimators, control, mission, nav, env."""

    def __init__(self) -> None:
        self.sensors: SensorManager = get_sensor_manager()
        self.estimators = EstimatorManager()
        self.controllers = ControllerManager()
        self.missions = MissionPlanner()
        self.environment = EnvironmentManager()
        self.dynamics = FlightDynamics(DynamicsParams(), DynamicsMode.LINEAR)
        self.navigation = NavigationStack()
        self.telemetry = TelemetryRecorder()
        self.analysis = AnalysisEngine()

        self._lock = threading.RLock()
        self.x_true = np.zeros(12)
        self.x_hat = np.zeros(12)
        self.u = np.zeros(4)
        self.x_ref = np.array([0.0, 0.0, 3.0, 0, 0, 0, 0, 0, 0, 0, 0, 0], dtype=float)
        self.dt = 0.02
        self.sim_speed = 1.0
        self.soft_sim_running = False
        self._soft_thread: Optional[threading.Thread] = None
        self.logs: List[Dict[str, Any]] = []
        self.errors: List[Dict[str, Any]] = []
        self.battery_pct = 100.0
        self.motors = [0.0, 0.0, 0.0, 0.0]
        self.last_estimate: Dict[str, Any] = {}
        self.history_true: List[List[float]] = []
        self.history_hat: List[List[float]] = []
        self.history_u: List[List[float]] = []
        self.history_t: List[float] = []
        self._t0 = time.time()
        # soft = numeric digital twin | webots = real 3D physics (source of truth)
        self.physics_source = "soft"
        self.webots_status: Dict[str, Any] = {}

        # Seed default mission; geofence follows active terrain zone
        m = self.missions.create("default_hover")
        home = get_zone("flat")["home"]
        self.missions.add_waypoint(m.id, Waypoint(home[0], home[1], home[2], priority=1))
        self.apply_terrain_zone("flat", teleport_soft=True)

        # Sync estimator model with dynamics
        self._sync_estimator_model()
        self.log("system", "Autopilot services initialized (v3.0)")

    def apply_terrain_zone(self, terrain: str, teleport_soft: bool = True) -> Dict[str, Any]:
        """Switch Soft-Sim home + geofence to the selected terrain zone."""
        key = str(terrain or "flat").lower().strip()
        if key not in TERRAIN_ZONES:
            key = "flat"
        zone = get_zone(key)
        self.environment.state.terrain = key
        nfz = list(self.navigation.geofence.no_fly)
        self.navigation.geofence = Geofence(
            zone["x_min"], zone["x_max"], zone["y_min"], zone["y_max"], zone["z_max"]
        )
        self.navigation.geofence.no_fly = nfz
        hx, hy, hz = zone["home"]
        # When Webots is the physics source, do not fake Soft-Sim jumps — wait for real teleport
        if teleport_soft and self.physics_source != "webots":
            self.x_true = np.zeros(12)
            self.x_hat = np.zeros(12)
            self.x_true[0], self.x_true[1], self.x_true[2] = hx, hy, hz
            self.x_hat[:] = self.x_true
            self.x_ref = np.array([hx, hy, hz, 0, 0, 0, 0, 0, 0, 0, 0, 0], dtype=float)
            self.u = np.zeros(4)
            self.motors = [0.0, 0.0, 0.0, 0.0]
        elif self.physics_source == "webots":
            # Still update reference so goto/RTL use the new zone home
            self.x_ref = np.array([hx, hy, hz, 0, 0, 0, 0, 0, 0, 0, 0, 0], dtype=float)
        self.navigation.home = Pose3D(hx, hy, hz)
        self.log("info", f"Terrain zone -> {key} home=({hx},{hy},{hz})")
        return zone

    # ---------- logging ----------
    def log(self, level: str, message: str) -> None:
        entry = {"t": time.time(), "level": level, "message": message}
        self.logs.append(entry)
        if len(self.logs) > 500:
            self.logs = self.logs[-300:]
        if level in ("error", "critical"):
            self.errors.append(entry)
            if len(self.errors) > 200:
                self.errors = self.errors[-100:]
        logger.log(logging.ERROR if level == "error" else logging.INFO, message)

    # ---------- sensors / ingest ----------
    def apply_webots_telemetry(self, msg: Dict[str, Any]) -> None:
        """
        Webots is the physics truth when connected.
        Stops Soft-Sim from overwriting the 3D aircraft state.
        """
        with self._lock:
            self.physics_source = "webots"
            if self.soft_sim_running:
                self.soft_sim_running = False
                self.log("info", "Soft-Sim paused — Webots 3D is now the physics source")

            xt = msg.get("x_true") or []
            xh = msg.get("x_hat") or xt
            if len(xt) >= 12:
                self.x_true = np.asarray(xt[:12], dtype=float)
            elif msg.get("altitude") is not None:
                self.x_true[2] = float(msg["altitude"])
            if len(xh) >= 12:
                self.x_hat = np.asarray(xh[:12], dtype=float)
            else:
                self.x_hat = self.x_true.copy()

            if msg.get("u"):
                self.u = np.asarray(msg["u"][:4], dtype=float)
            motors = msg.get("motors") or []
            if len(motors) >= 4:
                # normalize Webots propeller speeds ~0..110 → 0..1
                self.motors = [float(min(1.0, abs(m) / 110.0)) for m in motors[:4]]

            self.webots_status = {
                "status": msg.get("status"),
                "target_x": msg.get("target_x"),
                "target_y": msg.get("target_y"),
                "target_z": msg.get("target_z"),
                "altitude": msg.get("altitude"),
            }
            # Update mission progress from Webots XY distance (soft-sim ticker is off)
            try:
                m = self.missions._active()
                if m and m.status == MissionStatus.RUNNING:
                    tx = float(msg.get("target_x", self.x_true[0]))
                    ty = float(msg.get("target_y", self.x_true[1]))
                    dist = float(
                        msg.get("dist_xy")
                        if msg.get("dist_xy") is not None
                        else math.hypot(tx - float(self.x_true[0]), ty - float(self.x_true[1]))
                    )
                    # progress: 1 when within 0.6m, else decays with distance
                    m.progress = float(max(0.0, min(1.0, 1.0 - dist / 30.0)))
                    if dist <= 0.6 and abs(float(self.x_true[2]) - float(msg.get("target_z", 3))) < 0.8:
                        m.progress = 1.0
                        m.status = MissionStatus.COMPLETED
            except Exception:
                pass
            # Feed sensors for dashboards without re-running soft dynamics
            self.sensors.feed_from_state_vector(
                self.x_true.tolist(),
                u=self.u.tolist(),
            )
            self.last_estimate = {
                "state": self.x_hat.tolist(),
                "kind": "webots",
                "confidence": 1.0,
                "altitude": float(self.x_hat[2]),
                "position": self.x_hat[0:3].tolist(),
            }
            self._record_frame()

    def send_webots_goto(self, x: float, y: float, z: float, yaw: float = 0.0) -> bool:
        try:
            from webots_bridge import bridge
        except Exception:
            return False
        try:
            bridge.ensure_server()
        except Exception:
            pass
        ok = bridge.send_command(
            {
                "type": "goto",
                "action": "start",
                "enabled": True,
                "target_x": float(x),
                "target_y": float(y),
                "target_z": float(z),
                "target_yaw": float(yaw),
                "x_ref": [float(x), float(y), float(z), 0, 0, 0, 0, 0, float(yaw), 0, 0, 0],
            }
        )
        return bool(ok)

    def webots_is_live(self) -> bool:
        try:
            from webots_bridge import bridge
            st = bridge.controller_status()
            # File-bus alive if controller wrote status recently OR TCP connected OR process alive
            file_live = bool(st.get("present") and float(st.get("age_s", 999)) < 3.0)
            return bool(
                file_live
                or bridge.client_sock is not None
                or (bridge.running and bridge.process and bridge.process.poll() is None)
                or self.physics_source == "webots"
            )
        except Exception:
            return self.physics_source == "webots"

    def ingest_telemetry(
        self,
        *,
        x_true: Optional[List[float]] = None,
        x_hat: Optional[List[float]] = None,
        u: Optional[List[float]] = None,
        altitude: Optional[float] = None,
        extra: Optional[Dict[str, float]] = None,
        run_estimator: bool = True,
    ) -> Dict[str, Any]:
        with self._lock:
            x = list(x_true or x_hat or self.x_true.tolist())
            if altitude is not None and len(x) > 2:
                x[2] = float(altitude)
            if x_true is not None:
                self.x_true = np.asarray(x_true, dtype=float)
            if x_hat is not None:
                self.x_hat = np.asarray(x_hat, dtype=float)
            if u is not None:
                self.u = np.asarray(u, dtype=float)
                self.motors = [
                    max(0.0, float(self.u[0]) * 0.1 + abs(float(self.u[i])) * 0.05)
                    for i in range(4)
                ]

            published = self.sensors.feed_from_state_vector(x, u=u, extra=extra)

            if run_estimator:
                est = self.estimators.get()
                est.predict(self.u.tolist(), self.dt)
                # Build fused measurement from latest sensor values
                readings: Dict[str, Dict[str, float]] = {}
                snap = self.sensors.snapshot()
                for sid, data in (snap.get("latest") or {}).items():
                    readings[data["name"]] = data.get("values") or {}
                z = SensorFusion.fuse(readings, mode=self.estimators.fusion_mode)
                # Always include direct state channels as soft measurements
                z.setdefault("x", float(x[0]))
                z.setdefault("y", float(x[1]))
                z.setdefault("z", float(x[2]))
                estimate = est.update(z)
                self.last_estimate = estimate.to_dict()
                self.x_hat = np.asarray(estimate.state, dtype=float)

            self._record_frame()
            self.battery_pct = max(0.0, self.battery_pct - 0.0015 * (1.0 + abs(float(self.u[0])) * 0.01))
            return {
                "published": len(published),
                "estimate": self.last_estimate,
                "snapshot": self.sensors.snapshot(),
            }

    def _record_frame(self) -> None:
        sensor_vals = {}
        for sid, data in (self.sensors.snapshot().get("latest") or {}).items():
            sensor_vals[data["name"]] = data.get("values") or {}
        self.telemetry.append(
            TelemetryFrame(
                timestamp=time.time(),
                x_true=self.x_true.tolist(),
                x_hat=self.x_hat.tolist(),
                u=self.u.tolist(),
                sensors=sensor_vals,
                estimate=self.last_estimate,
                controller=self.controllers.active,
                mission_id=self.missions.active_id,
            )
        )

    def _sync_estimator_model(self) -> None:
        A, B, C, _ = self.dynamics.state_space()
        for name in self.estimators.list_estimators():
            est = self.estimators._estimators[name]
            if hasattr(est, "set_model"):
                try:
                    est.set_model(A, B, C)
                except TypeError:
                    est.set_model(A, B)

    # ---------- soft simulation ----------
    def start_soft_sim(self, target_z: float = 3.0, reset: bool = True) -> Dict[str, Any]:
        target_z = float(target_z)
        if reset or not self.soft_sim_running:
            # Hard reset so a stuck/NaN session cannot freeze the aircraft
            self.soft_sim_running = False
            time.sleep(0.05)
            self.x_true = np.zeros(12)
            self.x_hat = np.zeros(12)
            self.u = np.zeros(4)
            self.x_ref = np.zeros(12)
            self.x_ref[2] = target_z
            self.motors = [0.0, 0.0, 0.0, 0.0]
            self.battery_pct = 100.0
            self.navigation.active_traj = None
            self.navigation.traj_index = 0
            # Stop any previous mission that was collapsing xref near origin
            if self.missions.active_id:
                self.missions.abort()
            self.dynamics._u_filtered = np.zeros(4)
            self.controllers.set_active("lqg")
            self.history_true.clear()
            self.history_hat.clear()
            self.history_u.clear()
            self.history_t.clear()
            self._t0 = time.time()
            self.telemetry.start()
            self.physics_source = "soft"
            self.log("info", f"Soft-sim RESET target_z={target_z}")

        self.x_ref[2] = target_z
        if self.soft_sim_running:
            return self.gcs_snapshot()

        self.soft_sim_running = True
        self._soft_thread = threading.Thread(target=self._soft_loop, daemon=True)
        self._soft_thread.start()
        self.log("info", f"Soft-sim started target_z={target_z}")
        return self.gcs_snapshot()

    def stop_soft_sim(self) -> Dict[str, Any]:
        self.soft_sim_running = False
        self.telemetry.stop()
        self.log("info", "Soft-sim stopped")
        return self.gcs_snapshot()

    def _soft_loop(self) -> None:
        while self.soft_sim_running:
            try:
                self.step_once()
            except Exception as exc:  # noqa: BLE001
                self.log("error", f"soft-sim step failed: {exc}")
                # Recover from bad numerical state instead of freezing at origin
                self.x_true = np.nan_to_num(self.x_true, nan=0.0)
                self.x_hat = np.nan_to_num(self.x_hat, nan=0.0)
                self.u = np.zeros(4)
            time.sleep(max(0.005, self.dt / max(self.sim_speed, 0.1)))

    def step_once(self) -> Dict[str, Any]:
        with self._lock:
            # Mission / navigation setpoint
            self._update_reference_from_mission()

            # Control: soft-sim uses true state for stable flight; estimator still updates for UI
            x_fb = self.x_true
            if np.all(np.isfinite(self.x_hat)) and np.linalg.norm(self.x_hat[0:3] - self.x_true[0:3]) < 5.0:
                # Blend when estimate is trustworthy
                x_fb = 0.7 * self.x_true + 0.3 * self.x_hat
            self.u = np.asarray(
                self.controllers.compute(x_fb.tolist(), self.x_ref.tolist()),
                dtype=float,
            )
            self.u = np.clip(np.nan_to_num(self.u, nan=0.0), -40.0, 40.0)

            # Environment disturbance into dynamics
            wx, wy, wz = self.environment.process_noise_accel()
            self.dynamics.params.wind = (
                float(self.environment.state.wind[0]),
                float(self.environment.state.wind[1]),
                float(self.environment.state.wind[2]),
            )
            x_next = self.dynamics.step(self.x_true, self.u, self.dt, extra_accel=(wx, wy, wz))
            if not np.all(np.isfinite(x_next)):
                self.log("error", "dynamics produced NaN — holding previous state")
                x_next = self.x_true.copy()
            self.x_true = np.clip(x_next, -80.0, 80.0)
            # Attitude / rate safety
            self.x_true[6:9] = np.clip(self.x_true[6:9], -1.2, 1.2)
            self.x_true[9:12] = np.clip(self.x_true[9:12], -5.0, 5.0)
            self.x_true[3:6] = np.clip(self.x_true[3:6], -8.0, 8.0)

            # Clamp below ground (allow lift-off: do not zero vz when commanding climb)
            if self.x_true[2] < 0.0:
                self.x_true[2] = 0.0
                if self.x_true[5] < 0.0:
                    self.x_true[5] = 0.0

            # Motor visualization (normalized |u|)
            self.motors = [
                float(min(1.0, abs(self.u[0]) / 15.0 + abs(self.u[i]) / 25.0))
                for i in range(4)
            ]

            # Sensors + estimator
            self.ingest_telemetry(
                x_true=self.x_true.tolist(),
                u=self.u.tolist(),
                run_estimator=True,
            )

            t = time.time() - self._t0
            self.history_t.append(t)
            self.history_true.append(self.x_true.tolist())
            self.history_hat.append(self.x_hat.tolist())
            self.history_u.append(self.u.tolist())
            if len(self.history_t) > 5000:
                self.history_t = self.history_t[-3000:]
                self.history_true = self.history_true[-3000:]
                self.history_hat = self.history_hat[-3000:]
                self.history_u = self.history_u[-3000:]

            # Mission progress
            m = self.missions._active()
            if m and m.status == MissionStatus.RUNNING and self.navigation.active_traj:
                total = max(1, len(self.navigation.active_traj.points) - 1)
                m.progress = min(1.0, self.navigation.traj_index / total)
                if m.progress >= 0.999 and distance(
                    Pose3D(float(self.x_true[0]), float(self.x_true[1]), float(self.x_true[2])),
                    self.navigation.active_traj.points[-1],
                ) < 1.0:
                    m.status = MissionStatus.COMPLETED

            return self.gcs_snapshot()

    def _update_reference_from_mission(self) -> None:
        m = self.missions._active()
        if not m or m.status != MissionStatus.RUNNING:
            return
        cur = Pose3D(
            float(self.x_true[0]),
            float(self.x_true[1]),
            float(self.x_true[2]),
            float(self.x_true[8]),
        )
        if not self.navigation.active_traj:
            wps = []
            for it in m.items:
                if it.command == MissionCommand.WAYPOINT and it.waypoint:
                    wps.append(Pose3D(it.waypoint.x, it.waypoint.y, it.waypoint.z, it.waypoint.yaw))
                elif it.command == MissionCommand.TAKEOFF:
                    wps.append(Pose3D(cur.x, cur.y, it.params.get("z", 3.0), cur.yaw))
                elif it.command == MissionCommand.LAND:
                    wps.append(Pose3D(cur.x, cur.y, 0.05, cur.yaw))
                elif it.command == MissionCommand.RTL:
                    wps.append(Pose3D(self.navigation.home.x, self.navigation.home.y, max(2.0, cur.z)))
            if wps:
                self.navigation.plan_mission(cur, wps)
            else:
                return
        sp = self.navigation.next_setpoint(cur)
        # Carrot limiting: never ask LQG for a huge jump (prevents blow-up)
        max_step = 2.5
        dx = float(np.clip(sp.x - cur.x, -max_step, max_step))
        dy = float(np.clip(sp.y - cur.y, -max_step, max_step))
        dz = float(np.clip(sp.z - cur.z, -max_step, max_step))
        self.x_ref[0] = cur.x + dx
        self.x_ref[1] = cur.y + dy
        self.x_ref[2] = max(0.05, cur.z + dz)
        self.x_ref[8] = sp.yaw
        self.x_ref[3] = np.clip(0.5 * dx, -2.0, 2.0)
        self.x_ref[4] = np.clip(0.5 * dy, -2.0, 2.0)
        self.x_ref[5] = np.clip(0.5 * dz, -2.0, 2.0)

    # ---------- click-to-fly / goto ----------
    def goto(self, x: float, y: float, z: Optional[float] = None, yaw: float = 0.0) -> Dict[str, Any]:
        z_t = float(self.x_true[2] if z is None else z)
        if z_t < 0.5:
            z_t = 3.0
        cur = Pose3D(float(self.x_true[0]), float(self.x_true[1]), float(max(self.x_true[2], 0.0)))
        goal = Pose3D(float(x), float(y), z_t, float(yaw))
        if not self.navigation.geofence.contains(goal):
            goal = self.navigation.geofence.clamp(goal)
            self.log("warn", "Goto clamped by geofence")

        prefer_webots = self.physics_source == "webots" or self.webots_is_live()

        # --- Webots path: NEVER start Soft-Sim (that was the fake-motion bug) ---
        if prefer_webots:
            self.stop_soft_sim()
            self.physics_source = "webots"
            sent = self.send_webots_goto(goal.x, goal.y, goal.z, goal.yaw)
            self.x_ref[0], self.x_ref[1], self.x_ref[2] = goal.x, goal.y, goal.z
            self.x_ref[8] = goal.yaw
            m = self.missions.create(f"goto_webots_{int(time.time())}")
            self.missions.add_waypoint(m.id, Waypoint(goal.x, goal.y, goal.z, yaw=goal.yaw, priority=10))
            self.missions.start(m.id)
            if (sent):
                self.log("info", f"Webots GOTO ({goal.x:.1f},{goal.y:.1f},{goal.z:.1f}) via file/TCP")
            else:
                self.log("error", "تعذر كتابة أمر الطيران — تحقق من مجلد webots/runtime")
            return {
                "goal": {"x": goal.x, "y": goal.y, "z": goal.z},
                "mission_id": m.id,
                "controller": self.controllers.active,
                "physics_source": "webots",
                "webots_command_sent": sent,
                "hint": None
                if sent
                else "فشل كتابة flight_command.json",
            }

        # --- Soft-Sim only path ---
        if cur.z < 1.0:
            self.x_ref[:] = 0.0
            self.x_ref[2] = goal.z
            if not self.soft_sim_running:
                self.start_soft_sim(target_z=goal.z, reset=True)
            takeoff = Pose3D(cur.x, cur.y, goal.z, goal.yaw)
            self.navigation.plan_mission(cur, [takeoff, goal])
        else:
            self.navigation.plan_to(cur, goal)

        m = self.missions.create(f"goto_{int(time.time())}")
        self.missions.add_waypoint(m.id, Waypoint(goal.x, goal.y, goal.z, yaw=goal.yaw, priority=10))
        self.missions.start(m.id)
        if not self.soft_sim_running:
            self.start_soft_sim(target_z=goal.z, reset=False)
        self.controllers.set_active("lqg")
        max_step = 2.5
        self.x_ref[0] = cur.x + float(np.clip(goal.x - cur.x, -max_step, max_step))
        self.x_ref[1] = cur.y + float(np.clip(goal.y - cur.y, -max_step, max_step))
        self.x_ref[2] = goal.z
        self.x_ref[8] = goal.yaw
        self.log("info", f"Soft GOTO ({goal.x:.1f},{goal.y:.1f},{goal.z:.1f}) ctrl=lqg")
        return {
            "goal": {"x": goal.x, "y": goal.y, "z": goal.z},
            "mission_id": m.id,
            "controller": self.controllers.active,
            "physics_source": "soft",
            "webots_command_sent": False,
        }

    def emergency_stop(self) -> Dict[str, Any]:
        self.missions.emergency_stop()
        self.u[:] = 0
        self.x_ref = self.x_true.copy()
        self.navigation.active_traj = None
        self.log("error", "EMERGENCY STOP")
        return self.gcs_snapshot()

    def rtl(self) -> Dict[str, Any]:
        cur = Pose3D(float(self.x_true[0]), float(self.x_true[1]), float(self.x_true[2]))
        self.navigation.return_home(cur)
        m = self.missions.create("RTL")
        self.missions.add_waypoint(
            m.id,
            Waypoint(self.navigation.home.x, self.navigation.home.y, max(2.0, cur.z), priority=99),
        )
        self.missions.start(m.id)
        if not self.soft_sim_running:
            self.start_soft_sim()
        self.log("info", "RTL engaged")
        return self.gcs_snapshot()

    # ---------- compare controllers ----------
    def compare_controllers_run(
        self,
        names: List[str],
        time_span: float = 5.0,
        target_z: float = 3.0,
    ) -> Dict[str, Any]:
        reports = {}
        for name in names:
            if name not in self.controllers.list_controllers():
                continue
            dyn = FlightDynamics(DynamicsParams(), self.dynamics.mode)
            x = np.zeros(12)
            x_hat = np.zeros(12)
            xref = np.zeros(12)
            xref[2] = target_z
            prev = self.controllers.active
            self.controllers.set_active(name)
            t_hist, z_hist, u_hist = [], [], []
            steps = int(time_span / self.dt)
            for i in range(steps):
                u = np.asarray(self.controllers.compute(x_hat.tolist(), xref.tolist()), dtype=float)
                x = dyn.step(x, u, self.dt)
                # perfect measurement soft
                x_hat = x.copy()
                t_hist.append(i * self.dt)
                z_hist.append(float(x[2]))
                u_hist.append(u.tolist())
            self.controllers.set_active(prev)
            reports[name] = self.analysis.controller_performance(t_hist, z_hist, u_hist, target_z, name)
        return self.analysis.compare_controllers(reports)

    def build_full_analysis(self) -> Dict[str, Any]:
        z = [row[2] for row in self.history_true] if self.history_true else []
        ctrl = self.analysis.controller_performance(
            self.history_t, z, self.history_u, float(self.x_ref[2]), self.controllers.active
        )
        est = self.analysis.estimation_accuracy(self.history_t, self.history_true, self.history_hat)
        track = self.analysis.tracking_accuracy(self.history_t, self.history_true, self.x_ref.tolist())
        energy = self.analysis.energy_analysis(self.history_t, self.history_u)
        sensors = self.analysis.sensor_comparison(self.sensors.list_sensors())
        return {
            "controller": ctrl.to_dict(),
            "estimation": est.to_dict(),
            "tracking": track.to_dict(),
            "energy": energy.to_dict(),
            "sensors": sensors.to_dict(),
        }

    # ---------- GCS snapshot ----------
    @staticmethod
    def _clean(obj: Any) -> Any:
        """Make payloads JSON-safe (no NaN/Inf)."""
        if isinstance(obj, dict):
            return {k: AutopilotServices._clean(v) for k, v in obj.items()}
        if isinstance(obj, (list, tuple)):
            return [AutopilotServices._clean(v) for v in obj]
        if isinstance(obj, (float, np.floating)):
            v = float(obj)
            if not np.isfinite(v):
                return 0.0
            return v
        if isinstance(obj, (np.integer,)):
            return int(obj)
        if isinstance(obj, np.ndarray):
            return AutopilotServices._clean(obj.tolist())
        return obj

    def gcs_snapshot(self) -> Dict[str, Any]:
        # Guard against divergent soft-sim states
        if not np.all(np.isfinite(self.x_true)):
            self.x_true = np.nan_to_num(self.x_true, nan=0.0, posinf=0.0, neginf=0.0)
            self.log("error", "x_true had NaN — reset non-finite values")
        if not np.all(np.isfinite(self.x_hat)):
            self.x_hat = np.nan_to_num(self.x_hat, nan=0.0, posinf=0.0, neginf=0.0)
        if not np.all(np.isfinite(self.u)):
            self.u = np.nan_to_num(self.u, nan=0.0, posinf=0.0, neginf=0.0)

        xt = self.x_true.tolist()
        xh = self.x_hat.tolist()
        speed = float(np.linalg.norm(self.x_true[3:6]))
        if not np.isfinite(speed):
            speed = 0.0
        wb = dict(self.webots_status)
        try:
            from webots_bridge import bridge

            bridge.ensure_server()
            wb.update(bridge.status())
        except Exception:
            pass

        payload = {
            "version": "3.0.0",
            "physics_source": self.physics_source,
            "soft_sim_running": self.soft_sim_running,
            "sim_speed": self.sim_speed,
            "time": time.time() - self._t0,
            "webots": wb,
            "state": {
                "x_true": xt,
                "x_hat": xh,
                "x_ref": self.x_ref.tolist(),
                "u": self.u.tolist(),
                "position": xt[0:3],
                "velocity": xt[3:6],
                "attitude_deg": [float(np.degrees(a)) if np.isfinite(a) else 0.0 for a in xt[6:9]],
                "rates": xt[9:12],
                "altitude": xt[2],
                "heading_deg": float(np.degrees(xt[8])) if np.isfinite(xt[8]) else 0.0,
                "speed": speed,
            },
            "battery_pct": float(self.battery_pct) if np.isfinite(self.battery_pct) else 0.0,
            "motors": [float(m) if np.isfinite(m) else 0.0 for m in self.motors],
            "controller": self.controllers.active,
            "controllers": self.controllers.list_controllers(),
            "estimator": self.estimators.active,
            "estimators": self.estimators.list_estimators(),
            "fusion_mode": self.estimators.fusion_mode,
            "estimate": self.last_estimate,
            "dynamics": self.dynamics.snapshot(),
            "environment": self.environment.state.to_dict(),
            "mission": self.missions.status(),
            "navigation": self.navigation.status(),
            "sensors": self.sensors.list_sensors(),
            "logs": self.logs[-30:],
            "errors": self.errors[-20:],
            "telemetry_recording": self.telemetry.recording,
            "telemetry_frames": len(self.telemetry.frames),
        }
        return self._clean(payload)


_services: Optional[AutopilotServices] = None


def get_services() -> AutopilotServices:
    global _services
    if _services is None:
        _services = AutopilotServices()
    return _services
