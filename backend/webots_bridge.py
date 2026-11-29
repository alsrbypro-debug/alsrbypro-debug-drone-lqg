"""
جسر Backend ↔ Webots:
- يستمع على TCP :9001 لاتصال الـ controller
- يشغّل/يوقف Webots (webotsw.exe)
- يعطّل Proxy ويندوز مؤقتًا لأن SOCKS يمنع منافذ Webots 1234-1244
"""
from __future__ import annotations

import json
import os
import socket
import subprocess
import threading
import time
import winreg
from pathlib import Path
from typing import Any, Dict, List, Optional, Callable

PROJECT_ROOT = Path(__file__).resolve().parent.parent
WORLD_PATH = PROJECT_ROOT / "webots" / "worlds" / "lqg_mavic_lab.wbt"
WEBOTS_HOME = Path(r"C:\Program Files\Webots")
WEBOTSW = WEBOTS_HOME / "msys64" / "mingw64" / "bin" / "webotsw.exe"
WEBOTS_BIN = WEBOTS_HOME / "msys64" / "mingw64" / "bin" / "webots-bin.exe"
LOG_PATH = PROJECT_ROOT / "downloads" / "webots_launch.log"
BRIDGE_HOST = "127.0.0.1"
BRIDGE_PORT = 9001
PROXY_REG = (winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Internet Settings")


def _get_proxy_enable() -> int:
    try:
        key = winreg.OpenKey(PROXY_REG[0], PROXY_REG[1], 0, winreg.KEY_READ)
        val, _ = winreg.QueryValueEx(key, "ProxyEnable")
        winreg.CloseKey(key)
        return int(val)
    except OSError:
        return 0


def _set_proxy_enable(value: int) -> None:
    try:
        key = winreg.OpenKey(PROXY_REG[0], PROXY_REG[1], 0, winreg.KEY_SET_VALUE)
        winreg.SetValueEx(key, "ProxyEnable", 0, winreg.REG_DWORD, int(value))
        winreg.CloseKey(key)
    except OSError as e:
        LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
        with open(LOG_PATH, "a", encoding="utf-8") as f:
            f.write(f"proxy set failed: {e}\n")


def _clean_env() -> dict:
    env = os.environ.copy()
    env["WEBOTS_HOME"] = str(WEBOTS_HOME)
    # أزل متغيرات البروكسي من بيئة العملية
    for k in list(env.keys()):
        lk = k.lower()
        if "proxy" in lk:
            env.pop(k, None)
    env["NO_PROXY"] = "*"
    env["no_proxy"] = "*"
    # PATH الخاص بـ Webots
    mingw = str(WEBOTS_HOME / "msys64" / "mingw64" / "bin")
    usr = str(WEBOTS_HOME / "msys64" / "usr" / "bin")
    env["PATH"] = mingw + os.pathsep + usr + os.pathsep + env.get("PATH", "")
    return env


class WebotsBridge:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.process: Optional[subprocess.Popen] = None
        self.server_sock: Optional[socket.socket] = None
        self.client_sock: Optional[socket.socket] = None
        self._accept_thread: Optional[threading.Thread] = None
        self._reader_thread: Optional[threading.Thread] = None
        self.running = False
        self.latest_telemetry: Dict[str, Any] = {}
        self.latest_jpeg: Optional[bytes] = None
        self.history: List[Dict[str, Any]] = []
        self.started_at: Optional[float] = None
        self.target_z: float = 3.0
        self.target_x: float = -22.0
        self.target_y: float = -22.0
        self.last_error: str = ""
        self._saved_proxy: Optional[int] = None
        self.on_telemetry: Optional[Any] = None
        self.on_controller_hello: Optional[Any] = None
        self._cmd_seq: float = 0.0
        self.runtime_dir = PROJECT_ROOT / "webots" / "runtime"
        self.runtime_dir.mkdir(parents=True, exist_ok=True)
        self.flight_cmd_path = self.runtime_dir / "flight_command.json"
        self.frame_path = self.runtime_dir / "latest.jpg"
        self.telemetry_path = self.runtime_dir / "telemetry.json"
        self._frame_thread: Optional[threading.Thread] = None
        self._frame_poll_stop = False
        self._keep_proxy_off = False
        self.controller_process: Optional[subprocess.Popen] = None
        self._controller_log = None

    def frame_age_s(self) -> Optional[float]:
        try:
            if not self.frame_path.exists():
                return None
            return time.time() - self.frame_path.stat().st_mtime
        except OSError:
            return None

    def status(self) -> Dict[str, Any]:
        alive = bool(self.process and self.process.poll() is None)
        listening = self.server_sock is not None
        # Refresh frame from disk for accurate has_frame
        self._load_frame_file()
        age = self.frame_age_s()
        has = age is not None and age <= 3.0
        cstat = self.controller_status()
        controller_live = bool(cstat.get("present") and float(cstat.get("age_s", 999)) < 2.5)
        cam_meta = {}
        meta_path = self.runtime_dir / "camera_meta.json"
        try:
            if meta_path.exists():
                cam_meta = json.loads(meta_path.read_text(encoding="utf-8"))
        except Exception:
            cam_meta = {}
        with self._lock:
            jpeg_len = len(self.latest_jpeg) if self.latest_jpeg else 0
            return {
                "running": self.running and alive,
                "webots_alive": alive,
                "bridge_listening": listening,
                "bridge_port": BRIDGE_PORT,
                "controller_connected": self.client_sock is not None or controller_live,
                "controller_running": controller_live,
                "file_bus": True,
                "flight_command": str(self.flight_cmd_path),
                "controller_status": cstat,
                "target_z": self.target_z,
                "target_x": self.target_x,
                "target_y": self.target_y,
                "telemetry": self.latest_telemetry,
                "has_frame": has,
                "frame_age_s": age,
                "frame_bytes": jpeg_len,
                "active_camera": cam_meta.get("camera") or self.latest_telemetry.get("camera"),
                "samples": len(self.history),
                "world": str(WORLD_PATH),
                "last_error": self.last_error,
                "exe": str(WEBOTSW if WEBOTSW.exists() else WEBOTS_BIN),
            }

    def _load_frame_file(self) -> bool:
        try:
            if not self.frame_path.exists():
                return False
            data = self.frame_path.read_bytes()
            if len(data) > 100 and data[:2] == b"\xff\xd8":
                with self._lock:
                    self.latest_jpeg = data
                return True
        except OSError:
            pass
        return False

    def start_frame_poller(self) -> None:
        if self._frame_thread and self._frame_thread.is_alive():
            return
        self._frame_poll_stop = False

        def _loop():
            while not self._frame_poll_stop:
                self._load_frame_file()
                self._load_telemetry_file()
                time.sleep(0.05)

        self._frame_thread = threading.Thread(target=_loop, daemon=True)
        self._frame_thread.start()

    def _load_telemetry_file(self) -> bool:
        """Ingest controller telemetry.json when TCP is down."""
        try:
            if not self.telemetry_path.exists():
                return False
            age = time.time() - self.telemetry_path.stat().st_mtime
            if age > 3.0:
                return False
            msg = json.loads(self.telemetry_path.read_text(encoding="utf-8"))
            if not isinstance(msg, dict) or msg.get("type") not in (None, "telemetry"):
                if msg.get("altitude") is None and not msg.get("x_true"):
                    return False
            msg.setdefault("type", "telemetry")
            with self._lock:
                prev_t = float((self.latest_telemetry or {}).get("t") or -1)
                new_t = float(msg.get("t") or 0)
                if new_t <= prev_t and self.latest_telemetry:
                    return False
                self.latest_telemetry = msg
                self.history.append(msg)
                if len(self.history) > 5000:
                    self.history = self.history[-3000:]
            cb = self.on_telemetry
            if cb:
                try:
                    cb(msg)
                except Exception:
                    pass
            return True
        except Exception:
            return False

    def ensure_server(self) -> bool:
        """Always keep TCP :9001 listening so Reload world can reconnect."""
        if self.server_sock is not None:
            return True
        try:
            self._start_server()
            self._write_bridge_ready()
            return True
        except OSError as exc:
            self.last_error = f"ensure_server: {exc}"
            # Port may already be owned — treat as OK if we can see LISTENING via netstat later
            return False

    def _write_bridge_ready(self) -> None:
        runtime = PROJECT_ROOT / "webots" / "runtime"
        runtime.mkdir(parents=True, exist_ok=True)
        payload = {
            "host": BRIDGE_HOST,
            "port": BRIDGE_PORT,
            "t": time.time(),
            "world": str(WORLD_PATH),
        }
        try:
            (runtime / "bridge_ready.json").write_text(
                json.dumps(payload, indent=2), encoding="utf-8"
            )
        except OSError:
            pass

    def start(self, target_z: float = 3.0, target_x: float = -22.0, target_y: float = -22.0) -> Dict[str, Any]:
        # إذا كانت جلسة سابقة ميتة، نظّفها بدون إغلاق منفذ الجسر
        if self.process and self.process.poll() is not None:
            self.running = False
            self.process = None
            self._close_client()

        self.target_z = float(target_z)
        self.target_x = float(target_x)
        self.target_y = float(target_y)
        self.write_runtime_ini()
        self.ensure_server()
        self.start_frame_poller()
        self.arm_takeoff_command()

        if self.running and self.process and self.process.poll() is None:
            # Webots already open — (re)start extern controller + push takeoff
            self.start_extern_controller()
            self.send_command(
                {
                    "type": "set_reference",
                    "target_x": self.target_x,
                    "target_y": self.target_y,
                    "target_z": self.target_z,
                    "x_ref": [self.target_x, self.target_y, self.target_z, 0, 0, 0, 0, 0, 0, 0, 0, 0],
                    "action": "start",
                    "enabled": True,
                }
            )
            live = self.wait_for_controller(timeout_s=12.0)
            st = self.status()
            st["controller_live"] = live
            st["hint"] = (
                "المتحكم يعمل (extern)."
                if live
                else "Webots مفتوح لكن المتحكم لم يرتبط — داخل Webots: File → Reload World (العالم يجب أن يكون controller=<extern>). "
                     "راجع downloads/webots_controller.log"
            )
            return st

        if not WORLD_PATH.exists():
            raise FileNotFoundError(f"عالم Webots غير موجود: {WORLD_PATH}")

        exe = WEBOTSW if WEBOTSW.exists() else WEBOTS_BIN
        if not exe.exists():
            raise FileNotFoundError("لم يتم العثور على webotsw.exe / webots-bin.exe")

        self.history = []
        self.latest_telemetry = {}
        self.latest_jpeg = None
        self.last_error = ""
        # افتح الجسر قبل Webots حتى يجد المتحكم المنفذ 9001 فور الإقلاع
        if not self.ensure_server():
            # حاول مرة أخرى بعد تحرير المنفذ
            time.sleep(0.3)
            if not self.ensure_server():
                raise RuntimeError(
                    f"تعذر فتح جسر TCP على {BRIDGE_HOST}:{BRIDGE_PORT}. "
                    f"أغلق أي نسخة قديمة من السيرفر ثم أعد المحاولة. {self.last_error}"
                )

        LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
        env = _clean_env()
        env["LQG_RUNTIME"] = str(PROJECT_ROOT / "webots" / "runtime")
        env["LQG_BRIDGE_HOST"] = BRIDGE_HOST
        env["LQG_BRIDGE_PORT"] = str(BRIDGE_PORT)
        env["PYTHONIOENCODING"] = "utf-8"

        # عطّل Proxy النظام طوال تشغيل Webots (لا تستعجل إعادته بعد 3 ثوانٍ)
        self._saved_proxy = _get_proxy_enable()
        self._keep_proxy_off = True
        if self._saved_proxy:
            _set_proxy_enable(0)

        cmd = [str(exe), "--mode=realtime", "--port=1234", str(WORLD_PATH)]
        creationflags = 0
        if hasattr(subprocess, "CREATE_NEW_PROCESS_GROUP"):
            creationflags = subprocess.CREATE_NEW_PROCESS_GROUP

        # cwd = مجلد مشروع Webots حتى يجد controllers/ بجانب worlds/
        webots_project = str(PROJECT_ROOT / "webots")
        try:
            logf = open(LOG_PATH, "w", encoding="utf-8")
            logf.write(
                f"cmd={cmd}\ncwd={webots_project}\nWEBOTS_HOME={env.get('WEBOTS_HOME')}\n"
                f"proxy_was={self._saved_proxy}\nbridge={BRIDGE_HOST}:{BRIDGE_PORT}\n"
                f"mode=extern-controller\n"
            )
            logf.flush()
            # Do not capture GUI stdout — can stall webotsw on Windows
            self.process = subprocess.Popen(
                cmd,
                cwd=webots_project,
                env=env,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=creationflags,
            )
            logf.write(f"webots_pid={self.process.pid}\n")
            logf.close()
        except Exception as e:
            self._keep_proxy_off = False
            if self._saved_proxy is not None:
                _set_proxy_enable(self._saved_proxy)
                self._saved_proxy = None
            raise RuntimeError(f"فشل تشغيل Webots: {e}") from e

        self.running = True
        self.started_at = time.time()

        # Give Webots time to load world, then attach extern controller
        time.sleep(2.5)
        if self.process.poll() is not None:
            self.last_error = "Webots أغلق فورًا بعد التشغيل."
            self.running = False
            raise RuntimeError(self.last_error)

        self.start_extern_controller()

        # راقب حتى يظهر heartbeat من المتحكم
        for i in range(80):
            if self.controller_is_live():
                break
            if self.process.poll() is not None:
                self.last_error = "Webots أغلق أثناء انتظار المتحكم."
                self._keep_proxy_off = False
                if self._saved_proxy is not None:
                    _set_proxy_enable(self._saved_proxy)
                    self._saved_proxy = None
                self.running = False
                raise RuntimeError(self.last_error)
            # retry extern launch once if process died
            if self.controller_process and self.controller_process.poll() is not None and i == 20:
                self.start_extern_controller()
            time.sleep(0.25)

        self.send_command(
            {
                "type": "set_reference",
                "target_x": self.target_x,
                "target_y": self.target_y,
                "target_z": self.target_z,
                "x_ref": [self.target_x, self.target_y, self.target_z, 0, 0, 0, 0, 0, 0, 0, 0, 0],
                "action": "start",
                "enabled": True,
                "camera": "front",
            }
        )
        live = self.wait_for_controller(timeout_s=20.0)
        st = self.status()
        st["controller_live"] = live
        st["hint"] = (
            "المتحكم متصل — البث والتيليمتري يعملان."
            if live
            else "Webots فُتح لكن المتحكم لم يبدأ. داخل Webots: File → Reload World. إن فشل راجع webots/runtime/controller_boot.log"
        )
        return st

    def stop(self) -> Dict[str, Any]:
        # Pause motors via file (do NOT leave type=shutdown in the file bus)
        self.write_flight_command(
            {
                "type": "command",
                "action": "stop",
                "enabled": False,
                "target_x": self.target_x,
                "target_y": self.target_y,
                "target_z": self.target_z,
            }
        )
        # TCP-only shutdown so the running controller exits; file stays non-fatal for Reload
        with self._lock:
            sock = self.client_sock
        if sock:
            try:
                sock.sendall(b'{"type":"shutdown"}\n')
            except OSError:
                pass
        time.sleep(0.3)
        self._close_client()
        self.stop_extern_controller()
        # أبقِ منفذ 9001 مفتوحاً حتى يعمل Reload world + إعادة اتصال
        self.ensure_server()
        if self.process and self.process.poll() is None:
            try:
                self.process.terminate()
                self.process.wait(timeout=5)
            except Exception:
                try:
                    self.process.kill()
                except Exception:
                    pass
        self.process = None
        self.running = False
        self._keep_proxy_off = False
        if self._saved_proxy is not None:
            _set_proxy_enable(self._saved_proxy)
            self._saved_proxy = None
        # Arm takeoff command for next Webots session / Reload
        self.write_flight_command(
            {
                "type": "takeoff",
                "action": "start",
                "enabled": True,
                "terrain": "flat",
                "teleport": False,
                "target_x": self.target_x,
                "target_y": self.target_y,
                "target_z": max(float(self.target_z), 3.0),
                "camera": "front",
            }
        )
        return self.status()

    def stop_extern_controller(self) -> None:
        proc = self.controller_process
        self.controller_process = None
        if proc and proc.poll() is None:
            try:
                proc.terminate()
                proc.wait(timeout=3)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass
        if self._controller_log:
            try:
                self._controller_log.close()
            except Exception:
                pass
            self._controller_log = None

    def start_extern_controller(self) -> bool:
        """Launch lqg_quad_controller as Webots <extern> (reliable on Windows)."""
        self.stop_extern_controller()
        ctrl_py = (
            PROJECT_ROOT
            / "webots"
            / "controllers"
            / "lqg_quad_controller"
            / "lqg_quad_controller.py"
        )
        if not ctrl_py.exists():
            self.last_error = f"controller missing: {ctrl_py}"
            return False

        launcher = WEBOTS_HOME / "msys64" / "mingw64" / "bin" / "webots-controller.exe"
        py = PROJECT_ROOT / ".venv" / "Scripts" / "python.exe"
        env = _clean_env()
        env["LQG_RUNTIME"] = str(self.runtime_dir)
        env["LQG_BRIDGE_HOST"] = BRIDGE_HOST
        env["LQG_BRIDGE_PORT"] = str(BRIDGE_PORT)
        env["PYTHONIOENCODING"] = "utf-8"
        env["PYTHONPATH"] = str(WEBOTS_HOME / "lib" / "controller" / "python") + os.pathsep + env.get(
            "PYTHONPATH", ""
        )

        log_path = PROJECT_ROOT / "downloads" / "webots_controller.log"
        log_path.parent.mkdir(parents=True, exist_ok=True)
        self._controller_log = open(log_path, "w", encoding="utf-8")

        # Prefer direct Python extern launch (more reliable than webots-controller + runtime.ini)
        if py.exists():
            cmd = [str(py), str(ctrl_py.name)]
        elif launcher.exists():
            cmd = [str(launcher), "--protocol=ipc", "--port=1234", str(ctrl_py)]
        else:
            self.last_error = "No venv python or webots-controller.exe"
            return False

        self._controller_log.write(f"cmd={cmd}\n")
        self._controller_log.flush()
        try:
            self.controller_process = subprocess.Popen(
                cmd,
                cwd=str(ctrl_py.parent),
                env=env,
                stdout=self._controller_log,
                stderr=subprocess.STDOUT,
                creationflags=subprocess.CREATE_NEW_PROCESS_GROUP if hasattr(subprocess, "CREATE_NEW_PROCESS_GROUP") else 0,
            )
            print(f"[WebotsBridge] extern controller pid={self.controller_process.pid}")
            return True
        except Exception as exc:
            self.last_error = f"extern controller launch failed: {exc}"
            return False

    def write_runtime_ini(self) -> None:
        """Ensure Webots uses project venv Python + correct LQG_RUNTIME paths."""
        ctrl_dir = PROJECT_ROOT / "webots" / "controllers" / "lqg_quad_controller"
        ini = ctrl_dir / "runtime.ini"
        py = PROJECT_ROOT / ".venv" / "Scripts" / "python.exe"
        if not py.exists():
            py = Path(os.environ.get("PYTHON", "python"))
        runtime = (PROJECT_ROOT / "webots" / "runtime").as_posix()
        webots_py = (WEBOTS_HOME / "lib" / "controller" / "python").as_posix()
        body = (
            "; Auto-generated by webots_bridge — do not hand-edit while lab is running\n"
            "[python]\n"
            f"COMMAND = {py.as_posix()}\n"
            "\n"
            "[environment variables]\n"
            f"LQG_BRIDGE_HOST = {BRIDGE_HOST}\n"
            f"LQG_BRIDGE_PORT = {BRIDGE_PORT}\n"
            "PYTHONIOENCODING = utf-8\n"
            "\n"
            "[environment variables with paths]\n"
            f"LQG_RUNTIME = {runtime}\n"
            f"PYTHONPATH = {webots_py}\n"
        )
        try:
            ctrl_dir.mkdir(parents=True, exist_ok=True)
            ini.write_text(body, encoding="utf-8")
        except OSError as exc:
            self.last_error = f"runtime.ini write failed: {exc}"

    def arm_takeoff_command(self) -> bool:
        return self.write_flight_command(
            {
                "type": "takeoff",
                "action": "start",
                "enabled": True,
                "terrain": "flat",
                "teleport": False,
                "target_x": self.target_x,
                "target_y": self.target_y,
                "target_z": max(float(self.target_z), 3.0),
                "camera": "front",
            }
        )

    def controller_is_live(self) -> bool:
        st = self.controller_status()
        if st.get("present") and float(st.get("age_s", 999)) < 2.5:
            return True
        age = self.frame_age_s()
        if age is not None and age <= 3.0:
            return True
        return self.client_sock is not None

    def wait_for_controller(self, timeout_s: float = 25.0) -> bool:
        deadline = time.time() + timeout_s
        while time.time() < deadline:
            self._load_frame_file()
            self._load_telemetry_file()
            if self.controller_is_live():
                return True
            time.sleep(0.25)
        return False

    def write_flight_command(self, msg: Dict[str, Any]) -> bool:
        """Primary command channel — Webots controller polls this file every step."""
        self._cmd_seq += 1.0
        payload = dict(msg)
        payload["seq"] = self._cmd_seq
        payload["t"] = time.time()
        if "target_x" in payload:
            self.target_x = float(payload["target_x"])
        if "target_y" in payload:
            self.target_y = float(payload["target_y"])
        if "target_z" in payload:
            self.target_z = float(payload["target_z"])
        try:
            self.runtime_dir.mkdir(parents=True, exist_ok=True)
            # atomic-ish write
            tmp = self.flight_cmd_path.with_suffix(".tmp")
            tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
            tmp.replace(self.flight_cmd_path)
            return True
        except OSError as exc:
            self.last_error = f"flight_command write failed: {exc}"
            return False

    def send_command(self, msg: Dict[str, Any]) -> bool:
        """Write file bus ALWAYS, then try TCP (video/telemetry path)."""
        file_ok = self.write_flight_command(msg)
        tcp_ok = False
        with self._lock:
            sock = self.client_sock
        if sock:
            try:
                sock.sendall((json.dumps(msg) + "\n").encode("utf-8"))
                tcp_ok = True
            except OSError:
                self._close_client()
                tcp_ok = False
        if "target_z" in msg:
            self.target_z = float(msg["target_z"])
        if "target_x" in msg:
            self.target_x = float(msg["target_x"])
        if "target_y" in msg:
            self.target_y = float(msg["target_y"])
        # Success if file written — drone can fly without TCP
        return bool(file_ok or tcp_ok)

    def controller_status(self) -> Dict[str, Any]:
        path = self.runtime_dir / "controller_status.json"
        if not path.exists():
            return {"present": False}
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            data["present"] = True
            data["age_s"] = time.time() - float(data.get("t", 0))
            return data
        except Exception:
            return {"present": False}

    def get_history_for_save(self) -> Dict[str, Any]:
        with self._lock:
            hist = list(self.history)
        if not hist:
            return {
                "time": [],
                "states_true": [],
                "states_estimated": [],
                "control_inputs": [],
            }
        return {
            "time": [h.get("t", 0) for h in hist],
            "states_true": [h.get("x_true", [0] * 12) for h in hist],
            "states_estimated": [h.get("x_hat", [0] * 12) for h in hist],
            "control_inputs": [h.get("u", [0] * 4) for h in hist],
        }

    def _start_server(self) -> None:
        if self.server_sock is not None:
            return
        srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        srv.bind((BRIDGE_HOST, BRIDGE_PORT))
        srv.listen(5)
        srv.settimeout(1.0)
        self.server_sock = srv
        self._accept_thread = threading.Thread(target=self._accept_loop, daemon=True)
        self._accept_thread.start()
        print(f"[WebotsBridge] listening on {BRIDGE_HOST}:{BRIDGE_PORT}")

    def _stop_server(self) -> None:
        self._close_client()
        sock = self.server_sock
        self.server_sock = None
        if sock:
            try:
                sock.close()
            except OSError:
                pass

    def _close_client(self) -> None:
        with self._lock:
            sock = self.client_sock
            self.client_sock = None
        if sock:
            try:
                sock.close()
            except OSError:
                pass

    def _accept_loop(self) -> None:
        while self.server_sock:
            try:
                conn, addr = self.server_sock.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            print(f"[WebotsBridge] controller connected from {addr}")
            self._close_client()
            conn.settimeout(1.0)
            with self._lock:
                self.client_sock = conn
            self._reader_thread = threading.Thread(
                target=self._reader_loop, args=(conn,), daemon=True
            )
            self._reader_thread.start()
            self._write_bridge_ready()

    def _reader_loop(self, conn: socket.socket) -> None:
        buf = b""
        while True:
            try:
                chunk = conn.recv(65536)
            except socket.timeout:
                continue
            except OSError:
                break
            if not chunk:
                break
            buf += chunk
            while b"\n" in buf:
                line, buf = buf.split(b"\n", 1)
                if not line:
                    continue
                try:
                    msg = json.loads(line.decode("utf-8"))
                except json.JSONDecodeError:
                    continue
                mtype = msg.get("type")
                if mtype == "frame":
                    size = int(msg.get("size", 0))
                    while len(buf) < size:
                        try:
                            more = conn.recv(65536)
                        except OSError:
                            more = b""
                        if not more:
                            break
                        buf += more
                    payload = buf[:size]
                    buf = buf[size:]
                    with self._lock:
                        self.latest_jpeg = payload
                elif mtype == "frame_raw":
                    size = int(msg.get("size", 0))
                    width = int(msg.get("width", 0))
                    height = int(msg.get("height", 0))
                    while len(buf) < size:
                        try:
                            more = conn.recv(65536)
                        except OSError:
                            more = b""
                        if not more:
                            break
                        buf += more
                    raw = buf[:size]
                    buf = buf[size:]
                    jpeg = self._raw_bgra_to_jpeg(raw, width, height)
                    if jpeg:
                        with self._lock:
                            self.latest_jpeg = jpeg
                elif mtype == "telemetry":
                    with self._lock:
                        self.latest_telemetry = msg
                        self.history.append(msg)
                        if len(self.history) > 5000:
                            self.history = self.history[-3000:]
                    cb = self.on_telemetry
                    if cb:
                        try:
                            cb(msg)
                        except Exception:
                            pass
                elif mtype == "hello":
                    cb = getattr(self, "on_controller_hello", None)
                    if cb:
                        try:
                            cb(msg)
                        except Exception:
                            pass
                elif mtype == "environment_ack":
                    with self._lock:
                        self.latest_telemetry = {
                            **(self.latest_telemetry or {}),
                            "terrain": msg.get("terrain"),
                            "environment_ack": True,
                        }
                elif mtype == "bye":
                    break
        self._close_client()

    @staticmethod
    def _raw_bgra_to_jpeg(raw: bytes, width: int, height: int) -> Optional[bytes]:
        if width <= 0 or height <= 0 or len(raw) < width * height * 4:
            return None
        try:
            import io
            import numpy as np
            from PIL import Image

            arr = np.frombuffer(raw, dtype=np.uint8).reshape((height, width, 4))
            rgb = arr[:, :, [2, 1, 0]]
            im = Image.fromarray(rgb, "RGB")
            buf = io.BytesIO()
            im.save(buf, format="JPEG", quality=55)
            return buf.getvalue()
        except Exception:
            return None


bridge = WebotsBridge()


def _boot_bridge() -> None:
    try:
        bridge.write_runtime_ini()
        bridge.ensure_server()
        bridge.start_frame_poller()
        # default takeoff command so Reload world starts climbing immediately
        bridge.arm_takeoff_command()
        print(f"[WebotsBridge] boot OK listening={bridge.server_sock is not None}")
    except Exception as exc:
        print(f"[WebotsBridge] boot failed: {exc}")


threading.Thread(target=_boot_bridge, daemon=True).start()
