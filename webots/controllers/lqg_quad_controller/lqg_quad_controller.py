"""
Webots Mavic controller — reliable file-bus + optional TCP bridge.

Flight/terrain/camera commands are read from webots/runtime/flight_command.json
so the drone works even when TCP :9001 is down. TCP is used for video/telemetry.
"""
import json
import math
import os
import socket
import time
import traceback
from pathlib import Path

CONTROLLER_DIR = Path(os.path.dirname(os.path.abspath(__file__)))
RUNTIME = Path(os.environ.get("LQG_RUNTIME", str(CONTROLLER_DIR.parent.parent / "runtime")))
BOOT_LOG = RUNTIME / "controller_boot.log"


def _boot(msg: str) -> None:
    try:
        RUNTIME.mkdir(parents=True, exist_ok=True)
        with open(BOOT_LOG, "a", encoding="utf-8") as fh:
            fh.write(f"{time.strftime('%H:%M:%S')} {msg}\n")
    except OSError:
        pass


_boot("script launch")
try:
    from controller import Supervisor
except Exception:
    _boot("import controller FAILED\n" + traceback.format_exc())
    raise
_boot("import controller OK")


def clamp(v, lo, hi):
    return min(max(v, lo), hi)


# Mavic gimbal limits from PROTO: pitch [-0.5, 1.7], yaw [-1.7, 1.7]
CAMERA_PRESETS = {
    "front": (0.20, 0.0),
    "down": (1.55, 0.0),
    "oblique": (0.90, 0.50),
    "left": (0.35, 1.55),
    "right": (0.35, -1.55),
    "rear": (0.40, 1.70),  # yaw max ≈ 97° (hardware limit, not full 180°)
}

TERRAIN_ZONES = {
    "flat": {"home": (-22.0, -22.0, 3.0), "x_min": -38.0, "x_max": -6.0, "y_min": -38.0, "y_max": -6.0, "z_max": 25.0},
    "hilly": {"home": (22.0, -22.0, 3.0), "x_min": 6.0, "x_max": 38.0, "y_min": -38.0, "y_max": -6.0, "z_max": 25.0},
    "urban": {"home": (-22.0, 22.0, 3.0), "x_min": -38.0, "x_max": -6.0, "y_min": 6.0, "y_max": 38.0, "z_max": 25.0},
    "desert": {"home": (22.0, 22.0, 3.0), "x_min": 6.0, "x_max": 38.0, "y_min": 6.0, "y_max": 38.0, "z_max": 25.0},
}

CONTROLLER_DIR = Path(os.path.dirname(os.path.abspath(__file__)))
# RUNTIME already set above for boot log
FLIGHT_CMD = RUNTIME / "flight_command.json"
STATUS_OUT = RUNTIME / "controller_status.json"
TELEMETRY_OUT = RUNTIME / "telemetry.json"
FRAME_JPG = RUNTIME / "latest.jpg"
FRAME_META = RUNTIME / "camera_meta.json"
BRIDGE_HOST = os.environ.get("LQG_BRIDGE_HOST", "127.0.0.1")
BRIDGE_PORT = int(os.environ.get("LQG_BRIDGE_PORT", "9001"))


class LqgMavic(Supervisor):
    K_VERTICAL_THRUST = 68.5
    K_VERTICAL_OFFSET = 0.6
    K_VERTICAL_P = 3.0
    K_ROLL_P = 50.0
    K_PITCH_P = 30.0
    MAX_YAW_DISTURBANCE = 0.4
    MAX_PITCH_DISTURBANCE = -1.0
    TARGET_PRECISION = 0.6

    def __init__(self):
        super().__init__()
        self.time_step = int(self.getBasicTimeStep())
        RUNTIME.mkdir(parents=True, exist_ok=True)
        print(f"[LQG] runtime={RUNTIME}")

        self.camera = self.getDevice("camera")
        if self.camera:
            self.camera.enable(self.time_step)
        self.imu = self.getDevice("inertial unit")
        self.imu.enable(self.time_step)
        self.gps = self.getDevice("gps")
        self.gps.enable(self.time_step)
        self.gyro = self.getDevice("gyro")
        self.gyro.enable(self.time_step)

        self.fl = self.getDevice("front left propeller")
        self.fr = self.getDevice("front right propeller")
        self.rl = self.getDevice("rear left propeller")
        self.rr = self.getDevice("rear right propeller")
        for m in (self.fl, self.fr, self.rl, self.rr):
            m.setPosition(float("inf"))
            m.setVelocity(1.0)

        self.camera_pitch = self.getDevice("camera pitch")
        self.camera_yaw = self.getDevice("camera yaw")
        for motor in (self.camera_pitch, self.camera_yaw):
            if motor:
                try:
                    motor.setVelocity(2.5)
                except Exception:
                    pass

        # Init networking/state BEFORE set_camera (set_camera may call _send)
        self.active_camera = "front"
        self._zone = dict(TERRAIN_ZONES["flat"])
        self._current_terrain = "flat"
        hx, hy, hz = self._zone["home"]
        self.target_x, self.target_y, self.target_z = hx, hy, hz
        self.enabled = True
        self.running = True
        self.sock = None
        self.buf = b""
        self.frame_counter = 0
        self.z_hat = 0.0
        self._nav_t = 0.0
        self._cmd_seq = -1
        self._cmd_mtime = 0.0
        self._last_bridge_try = 0.0
        self._takeoff_done = False
        self._status_t = 0.0

        self.set_camera("front")

        # Short non-blocking connect attempt only (do NOT block Webots init for 30s)
        self._try_connect_bridge(timeout_s=1.5)
        self._write_status("init")
        # Force Play so GCS/sim leave "اضغط ▶" even if user left Webots paused
        try:
            mode = getattr(self, "SIMULATION_MODE_REAL_TIME", 1)
            self.simulationSetMode(mode)
            _boot("simulationSetMode REAL_TIME")
            print("[LQG] simulationSetMode REAL_TIME")
        except Exception as exc:
            _boot(f"simulationSetMode failed: {exc}")
            print("[LQG] simulationSetMode failed:", exc)

    def _try_connect_bridge(self, timeout_s=1.5):
        deadline = time.time() + timeout_s
        while time.time() < deadline:
            try:
                s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                s.settimeout(0.15)
                s.connect((BRIDGE_HOST, BRIDGE_PORT))
                s.setblocking(False)
                self.sock = s
                self._send({"type": "hello", "robot": "Mavic2Pro", "supervisor": True, "file_bus": True})
                print(f"[LQG] TCP connected {BRIDGE_HOST}:{BRIDGE_PORT}")
                return True
            except OSError:
                time.sleep(0.15)
        print(f"[LQG] TCP not ready — using FILE BUS {FLIGHT_CMD}")
        return False

    def _maybe_reconnect(self):
        if self.sock:
            return
        now = time.time()
        if now - self._last_bridge_try < 0.8:
            return
        self._last_bridge_try = now
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            s.settimeout(0.1)
            s.connect((BRIDGE_HOST, BRIDGE_PORT))
            s.setblocking(False)
            self.sock = s
            self._send({"type": "hello", "robot": "Mavic2Pro", "reconnected": True, "file_bus": True})
            print("[LQG] TCP reconnected")
        except OSError:
            pass

    def _send(self, obj):
        sock = getattr(self, "sock", None)
        if not sock:
            return
        try:
            sock.sendall((json.dumps(obj) + "\n").encode("utf-8"))
        except OSError:
            self.sock = None

    def _write_status(self, phase="run"):
        try:
            STATUS_OUT.write_text(
                json.dumps(
                    {
                        "phase": phase,
                        "t": time.time(),
                        "sim_t": self.getTime() if phase != "init" else 0,
                        "terrain": self._current_terrain,
                        "target": [self.target_x, self.target_y, self.target_z],
                        "enabled": self.enabled,
                        "tcp": self.sock is not None,
                        "camera": self.active_camera,
                        "cmd_seq": self._cmd_seq,
                        "runtime": str(RUNTIME),
                    },
                    indent=2,
                ),
                encoding="utf-8",
            )
        except OSError:
            pass

    def set_camera(self, name: str):
        name = str(name or "front").lower().strip()
        if name not in CAMERA_PRESETS:
            name = "front"
        pitch, yaw = CAMERA_PRESETS[name]
        if self.camera_pitch:
            try:
                self.camera_pitch.setVelocity(3.0)
                self.camera_pitch.setPosition(float(pitch))
            except Exception as exc:
                print("[LQG] pitch:", exc)
        if self.camera_yaw:
            try:
                self.camera_yaw.setVelocity(3.0)
                self.camera_yaw.setPosition(float(yaw))
            except Exception as exc:
                print("[LQG] yaw:", exc)
        self.active_camera = name
        print(f"[LQG] CAMERA -> {name}")
        try:
            FRAME_META.write_text(
                json.dumps({"camera": name, "t": time.time()}, indent=2),
                encoding="utf-8",
            )
        except OSError:
            pass
        self._send({"type": "camera_ack", "camera": name})

    def _teleport_to(self, x, y, z=0.15, yaw=0.0):
        node = self.getFromDef("MAVIC") or self.getSelf()
        if node is None:
            return False
        try:
            node.getField("translation").setSFVec3f([float(x), float(y), float(z)])
            node.getField("rotation").setSFRotation([0, 0, 1, float(yaw)])
            try:
                node.resetPhysics()
            except Exception:
                pass
            print(f"[LQG] TELEPORT ({x:.1f},{y:.1f},{z:.2f})")
            return True
        except Exception as exc:
            print("[LQG] teleport fail:", exc)
            return False

    def _clamp_target(self):
        z = self._zone
        self.target_x = clamp(self.target_x, z["x_min"], z["x_max"])
        self.target_y = clamp(self.target_y, z["y_min"], z["y_max"])
        self.target_z = clamp(self.target_z, 1.0, float(z["z_max"]))

    def apply_terrain(self, terrain: str, teleport: bool = True):
        terrain = str(terrain or "flat").lower().strip()
        if terrain not in TERRAIN_ZONES:
            terrain = "flat"
        changed = terrain != self._current_terrain
        self._zone = dict(TERRAIN_ZONES[terrain])
        self._current_terrain = terrain
        hx, hy, hz = self._zone["home"]
        if changed or teleport:
            self.target_x, self.target_y, self.target_z = hx, hy, max(hz, 3.0)
            # Zone change must always teleport. A later teleport=false (hello/reconnect)
            # must not leave the drone stuck in the previous environment.
            if teleport or changed:
                self._teleport_to(hx, hy, 0.2, 0.0)
                self._takeoff_done = False
        print(f"[LQG] terrain={terrain} changed={changed} teleport={teleport}")
        return True

    def apply_command(self, msg: dict):
        if not isinstance(msg, dict):
            return
        seq = msg.get("seq")
        if seq is not None:
            try:
                seq = float(seq)
                if seq <= self._cmd_seq:
                    return
                self._cmd_seq = seq
            except (TypeError, ValueError):
                pass

        if msg.get("enabled") is False or msg.get("action") == "stop":
            self.enabled = False
        else:
            self.enabled = True

        if msg.get("terrain"):
            self.apply_terrain(msg["terrain"], teleport=bool(msg.get("teleport", True)))

        if "target_x" in msg:
            self.target_x = float(msg["target_x"])
        if "target_y" in msg:
            self.target_y = float(msg["target_y"])
        if "target_z" in msg:
            self.target_z = float(msg["target_z"])
        x_ref = msg.get("x_ref") or []
        if len(x_ref) >= 3:
            self.target_x, self.target_y, self.target_z = float(x_ref[0]), float(x_ref[1]), float(x_ref[2])

        if msg.get("camera"):
            self.set_camera(msg["camera"])

        # Force takeoff helper
        if msg.get("action") in ("start", "takeoff", "goto") or msg.get("type") in ("goto", "set_reference", "command"):
            self.enabled = True
            self.target_z = max(float(self.target_z), 3.0)

        self._clamp_target()
        print(f"[LQG] CMD target=({self.target_x:.1f},{self.target_y:.1f},{self.target_z:.1f}) en={self.enabled}")

    def _poll_flight_file(self):
        try:
            if not FLIGHT_CMD.exists():
                return
            msg = json.loads(FLIGHT_CMD.read_text(encoding="utf-8"))
            # Never honor leftover "shutdown" from bridge.stop() — it kills the lab after Reload
            if str(msg.get("type", "")).lower() == "shutdown":
                return
            # Prefer seq over mtime — Windows mtime can miss rapid terrain clicks
            seq = msg.get("seq")
            if seq is not None:
                try:
                    seqf = float(seq)
                except (TypeError, ValueError):
                    seqf = None
                if seqf is not None and seqf <= self._cmd_seq:
                    return
            else:
                mtime = FLIGHT_CMD.stat().st_mtime
                if mtime <= self._cmd_mtime:
                    return
                self._cmd_mtime = mtime
            print(f"[LQG] file cmd seq={msg.get('seq')} type={msg.get('type')} terrain={msg.get('terrain')}")
            self.apply_command(msg)
        except Exception as exc:
            print("[LQG] flight file error:", exc)
            _boot(f"flight file error: {exc}")

    def _poll_tcp(self):
        self._maybe_reconnect()
        if not self.sock:
            return
        try:
            chunk = self.sock.recv(65536)
            if not chunk:
                self.sock = None
                return
            self.buf += chunk
        except BlockingIOError:
            return
        except OSError:
            self.sock = None
            return
        while b"\n" in self.buf:
            line, self.buf = self.buf.split(b"\n", 1)
            if not line:
                continue
            try:
                msg = json.loads(line.decode("utf-8"))
            except json.JSONDecodeError:
                continue
            mtype = msg.get("type")
            if mtype == "shutdown":
                self.running = False
            elif mtype in ("camera", "set_camera"):
                self.set_camera(msg.get("camera") or "front")
            else:
                self.apply_command(msg)

    def _goto_disturbances(self, x, y, yaw):
        dx = self.target_x - x
        dy = self.target_y - y
        dist = math.hypot(dx, dy)
        if dist < self.TARGET_PRECISION:
            return 0.0, 0.0, dist
        target_yaw = math.atan2(dy, dx)
        angle_left = (target_yaw - yaw + math.pi) % (2 * math.pi) - math.pi
        yaw_d = self.MAX_YAW_DISTURBANCE * angle_left / (2 * math.pi)
        if abs(angle_left) < 0.5:
            pitch_d = clamp(-0.6 * min(dist / 5.0, 1.0), self.MAX_PITCH_DISTURBANCE, 0.0)
        else:
            pitch_d = 0.0
        return yaw_d, pitch_d, dist

    def _auto_takeoff(self, altitude):
        """Climb automatically so the drone is never stuck on the pad."""
        if self._takeoff_done:
            return
        if self.getTime() < 0.3:
            return
        if altitude < 1.5:
            self.enabled = True
            self.target_z = max(self.target_z, 3.0)
            # keep XY at current zone home if still on pad
            if altitude < 0.4:
                hx, hy, _ = self._zone["home"]
                self.target_x, self.target_y = hx, hy
        if altitude >= 2.5:
            self._takeoff_done = True
            print("[LQG] takeoff reached ~3m")

    def _save_frame_file(self):
        """Primary video path: write JPEG to runtime/latest.jpg (no TCP needed)."""
        if not self.camera:
            return False
        try:
            # Absolute path with forward slashes — Webots saveImage is picky on Windows
            path = FRAME_JPG.resolve().as_posix()
            self.camera.saveImage(path, 80)
            return FRAME_JPG.exists() and FRAME_JPG.stat().st_size > 200
        except Exception as exc:
            print("[LQG] saveImage failed:", exc)
            return False

    def _write_telemetry_file(self, msg: dict):
        try:
            tmp = TELEMETRY_OUT.with_suffix(".tmp")
            tmp.write_text(json.dumps(msg, ensure_ascii=False), encoding="utf-8")
            tmp.replace(TELEMETRY_OUT)
        except OSError:
            pass

    def _publish_telemetry(self, msg: dict):
        """File bus first (GCS works without TCP), then optional TCP."""
        self._write_telemetry_file(msg)
        self._send(msg)

    def _send_frame(self):
        # Always try file bus first
        self._save_frame_file()
        if not self.sock or not self.camera:
            return
        try:
            image = self.camera.getImage()
            if not image:
                return
            header = {
                "type": "frame_raw",
                "width": self.camera.getWidth(),
                "height": self.camera.getHeight(),
                "size": len(image),
                "camera": self.active_camera,
            }
            self.sock.sendall((json.dumps(header) + "\n").encode("utf-8"))
            self.sock.sendall(image)
        except OSError:
            self.sock = None
        except Exception:
            pass

    def run(self):
        print("[LQG] RUN file-bus + auto-takeoff")
        print(f"[LQG] flight_command={FLIGHT_CMD}")
        print(f"[LQG] runtime={RUNTIME} camera={bool(self.camera)}")
        try:
            mode = getattr(self, "SIMULATION_MODE_REAL_TIME", 1)
            self.simulationSetMode(mode)
        except Exception:
            pass
        self._write_status("run")
        _boot("entered run loop")
        self._poll_flight_file()  # apply pending goto/takeoff immediately
        yaw_disturbance = 0.0
        pitch_disturbance = 0.0
        roll_disturbance = 0.0

        while self.running and self.step(self.time_step) != -1:
            self._poll_flight_file()
            self._poll_tcp()
            self.frame_counter += 1
            # Always publish camera frames (even when motors stopped) so GCS/sim UI leave "start/offline"
            if self.frame_counter > 2 and self.frame_counter % 2 == 0:
                self._save_frame_file()

            roll, pitch, yaw = self.imu.getRollPitchYaw()
            x, y, altitude = self.gps.getValues()
            roll_acceleration, pitch_acceleration, _ = self.gyro.getValues()
            self.z_hat = 0.85 * self.z_hat + 0.15 * altitude if self.z_hat else altitude

            self._auto_takeoff(altitude)

            # Keep inside zone
            z = self._zone
            if not (z["x_min"] <= x <= z["x_max"] and z["y_min"] <= y <= z["y_max"]):
                hx, hy, hz = z["home"]
                self.target_x, self.target_y = hx, hy
                self.target_z = max(self.target_z, 3.0)
            self._clamp_target()

            if not self.enabled:
                for m in (self.fl, self.fr, self.rl, self.rr):
                    m.setVelocity(0.0)
                now_paused = self.getTime()
                if now_paused - self._status_t > 0.5:
                    self._status_t = now_paused
                    self._write_status("paused")
                continue

            now = self.getTime()
            dist_xy = math.hypot(self.target_x - x, self.target_y - y)
            if altitude > self.target_z - 0.8:
                if now - self._nav_t > 0.1:
                    yaw_disturbance, pitch_disturbance, dist_xy = self._goto_disturbances(x, y, yaw)
                    self._nav_t = now
            else:
                yaw_disturbance = 0.0
                pitch_disturbance = 0.0

            roll_input = self.K_ROLL_P * clamp(roll, -1, 1) + roll_acceleration + roll_disturbance
            pitch_input = self.K_PITCH_P * clamp(pitch, -1, 1) + pitch_acceleration + pitch_disturbance
            yaw_input = yaw_disturbance
            clamped_diff = clamp(self.target_z - altitude + self.K_VERTICAL_OFFSET, -1, 1)
            vertical_input = self.K_VERTICAL_P * (clamped_diff ** 3)

            fl = self.K_VERTICAL_THRUST + vertical_input - yaw_input + pitch_input - roll_input
            fr = self.K_VERTICAL_THRUST + vertical_input + yaw_input + pitch_input + roll_input
            rl = self.K_VERTICAL_THRUST + vertical_input + yaw_input - pitch_input - roll_input
            rr = self.K_VERTICAL_THRUST + vertical_input - yaw_input - pitch_input + roll_input

            self.fl.setVelocity(fl)
            self.fr.setVelocity(-fr)
            self.rl.setVelocity(-rl)
            self.rr.setVelocity(rr)

            if self.frame_counter % 2 == 0:
                if abs(altitude - self.target_z) > 0.5:
                    status = "climbing" if altitude < self.target_z else "descending"
                elif dist_xy > self.TARGET_PRECISION:
                    status = "navigating"
                else:
                    status = "hovering"
                self._publish_telemetry(
                    {
                        "type": "telemetry",
                        "t": now,
                        "altitude": altitude,
                        "z_hat": self.z_hat,
                        "target_x": self.target_x,
                        "target_y": self.target_y,
                        "target_z": self.target_z,
                        "x_true": [x, y, altitude, 0, 0, 0, roll, pitch, yaw, roll_acceleration, pitch_acceleration, 0],
                        "x_hat": [x, y, self.z_hat, 0, 0, 0, roll, pitch, yaw, roll_acceleration, pitch_acceleration, 0],
                        "u": [vertical_input, roll_input, pitch_input, yaw_input],
                        "motors": [fl, fr, rl, rr],
                        "status": status,
                        "engine": "webots",
                        "terrain": self._current_terrain,
                        "camera": self.active_camera,
                        "tcp": self.sock is not None,
                        "file_bus": True,
                        "dist_xy": dist_xy,
                    }
                )

            if self.sock and self.frame_counter > 5 and self.frame_counter % 3 == 0:
                self._send_frame()

            if now - self._status_t > 0.4:
                self._status_t = now
                self._write_status("run")

        if self.sock:
            try:
                self._send({"type": "bye"})
                self.sock.close()
            except OSError:
                pass


robot = LqgMavic()
try:
    robot.run()
except Exception:
    _boot("RUN CRASH\n" + traceback.format_exc())
    raise
_boot("controller exited cleanly")
