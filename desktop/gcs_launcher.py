"""
Desktop Ground Control Station shell (Phase 10).

Embeds the web GCS inside a native PySide6 window so the operator uses one
application window. Does not replace FastAPI/HTML — it wraps them.

Features:
- Qt WebEngine embedded view of /gcs.html
- Auto-starts backend (uvicorn) if port 8000 is down
- Toolbar: Home GCS, Sensors, Mission, Reload, Open in browser
- Status bar with backend health
"""

from __future__ import annotations

import atexit
import os
import socket
import subprocess
import sys
import time
import webbrowser
from pathlib import Path
from typing import Optional

PROJECT_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = PROJECT_ROOT / "backend"
VENV_PYTHON = PROJECT_ROOT / ".venv" / "Scripts" / "python.exe"
BASE_URL = "http://127.0.0.1:8000"
GCS_URL = f"{BASE_URL}/gcs.html"
LOGIN_URL = f"{BASE_URL}/login.html"

_backend_proc: Optional[subprocess.Popen] = None


def _disable_proxies() -> None:
    """Cursor/Windows SOCKS proxy breaks localhost API calls — force direct."""
    for key in (
        "HTTP_PROXY",
        "HTTPS_PROXY",
        "ALL_PROXY",
        "http_proxy",
        "https_proxy",
        "all_proxy",
    ):
        os.environ.pop(key, None)
    os.environ["NO_PROXY"] = "127.0.0.1,localhost,::1"
    os.environ["no_proxy"] = "127.0.0.1,localhost,::1"
    # Chromium/WebEngine: bypass proxy entirely
    flags = os.environ.get("QTWEBENGINE_CHROMIUM_FLAGS", "")
    if "--proxy-server=direct://" not in flags:
        os.environ["QTWEBENGINE_CHROMIUM_FLAGS"] = (flags + " --proxy-server=direct://").strip()


def _python_exe() -> str:
    """Prefer project venv (short path + PySide6) over Store Python."""
    if VENV_PYTHON.exists():
        return str(VENV_PYTHON)
    return sys.executable


def _port_open(host: str = "127.0.0.1", port: int = 8000, timeout: float = 0.4) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def _stop_backend() -> None:
    global _backend_proc
    if _backend_proc and _backend_proc.poll() is None:
        _backend_proc.terminate()
        try:
            _backend_proc.wait(timeout=3)
        except subprocess.TimeoutExpired:
            _backend_proc.kill()
    _backend_proc = None


def _api_version_ok(host: str = "127.0.0.1", port: int = 8000) -> bool:
    """Require Autopilot API v3+ (has GCS/sensors/mission routes)."""
    try:
        import urllib.request

        with urllib.request.urlopen(f"http://{host}:{port}/api/health", timeout=2) as resp:
            import json

            data = json.loads(resp.read().decode("utf-8", errors="ignore"))
            ver = str(data.get("version", ""))
            return ver.startswith("3.")
    except Exception:
        return False


def _kill_listener_on_port(port: int = 8000) -> None:
    """Best-effort kill of whatever holds the API port (Windows)."""
    if sys.platform != "win32":
        return
    try:
        out = subprocess.check_output(["netstat", "-ano"], text=True, errors="ignore")
        pids = set()
        for line in out.splitlines():
            if f":{port}" in line and "LISTENING" in line:
                parts = line.split()
                if parts:
                    pids.add(parts[-1])
        for pid in pids:
            if pid.isdigit() and int(pid) > 0:
                subprocess.run(
                    ["taskkill", "/F", "/PID", pid],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    check=False,
                )
    except Exception:
        pass


def ensure_backend() -> bool:
    """Start (or replace outdated) uvicorn. Returns True when API v3 responds."""
    global _backend_proc

    if _port_open() and _api_version_ok():
        return True

    if _port_open() and not _api_version_ok():
        print("Outdated backend on :8000 — restarting Autopilot v3...")
        _kill_listener_on_port(8000)
        time.sleep(1.0)
        _stop_backend()

    python = _python_exe()
    log_path = PROJECT_ROOT / "downloads" / "backend_launch.log"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    log_fh = open(log_path, "a", encoding="utf-8")
    log_fh.write(f"\n--- launch {time.strftime('%Y-%m-%d %H:%M:%S')} with {python} ---\n")
    log_fh.flush()

    env = os.environ.copy()
    for key in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy"):
        env.pop(key, None)
    env["NO_PROXY"] = "127.0.0.1,localhost,::1"
    env["no_proxy"] = "127.0.0.1,localhost,::1"

    _backend_proc = subprocess.Popen(
        [
            python,
            "-m",
            "uvicorn",
            "main:app",
            "--host",
            "127.0.0.1",
            "--port",
            "8000",
        ],
        cwd=str(BACKEND_DIR),
        stdout=log_fh,
        stderr=subprocess.STDOUT,
        env=env,
        creationflags=subprocess.CREATE_NEW_PROCESS_GROUP if sys.platform == "win32" else 0,
    )
    # Do NOT atexit-kill the backend: Webots + simulation page need it after GCS closes.

    for _ in range(60):
        if _api_version_ok():
            return True
        time.sleep(0.25)
    return False


def launch_browser_fallback() -> int:
    ensure_backend()
    webbrowser.open(LOGIN_URL)
    print(f"Opened {LOGIN_URL} in system browser.")
    return 0


def launch_pyside() -> int:
    _disable_proxies()
    # Must set OpenGL share context before QApplication for WebEngine on some Windows setups
    from PySide6.QtCore import QTimer, QUrl, Qt
    from PySide6.QtGui import QAction, QColor, QPalette
    from PySide6.QtNetwork import QNetworkProxy, QNetworkProxyFactory
    from PySide6.QtWidgets import (
        QApplication,
        QLabel,
        QMainWindow,
        QMessageBox,
        QStatusBar,
        QToolBar,
    )
    from PySide6.QtWebEngineWidgets import QWebEngineView
    from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineSettings

    QApplication.setAttribute(Qt.ApplicationAttribute.AA_ShareOpenGLContexts, True)
    # Disable Qt network proxy (system SOCKS breaks 127.0.0.1 fetch)
    QNetworkProxyFactory.setUseSystemConfiguration(False)
    QNetworkProxy.setApplicationProxy(QNetworkProxy(QNetworkProxy.ProxyType.NoProxy))

    app = QApplication(sys.argv)
    app.setApplicationName("Autopilot LQG GCS")
    app.setStyle("Fusion")

    # Dark palette closer to the web GCS
    palette = QPalette()
    palette.setColor(QPalette.ColorRole.Window, QColor(11, 15, 25))
    palette.setColor(QPalette.ColorRole.WindowText, QColor(226, 232, 240))
    palette.setColor(QPalette.ColorRole.Base, QColor(15, 23, 42))
    palette.setColor(QPalette.ColorRole.Text, QColor(226, 232, 240))
    palette.setColor(QPalette.ColorRole.Button, QColor(30, 41, 59))
    palette.setColor(QPalette.ColorRole.ButtonText, QColor(226, 232, 240))
    palette.setColor(QPalette.ColorRole.Highlight, QColor(14, 165, 233))
    app.setPalette(palette)

    if not ensure_backend():
        QMessageBox.critical(
            None,
            "Backend",
            "تعذر تشغيل خادم FastAPI على المنفذ 8000.\n"
            "شغّله يدوياً من مجلد backend ثم أعد المحاولة.",
        )
        return 1

    win = QMainWindow()
    win.setWindowTitle("Autopilot LQG — Ground Control Station")
    win.resize(1480, 920)

    view = QWebEngineView()
    settings = view.settings()
    settings.setAttribute(QWebEngineSettings.WebAttribute.JavascriptEnabled, True)
    settings.setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessRemoteUrls, True)
    settings.setAttribute(QWebEngineSettings.WebAttribute.PlaybackRequiresUserGesture, False)

    page = QWebEnginePage(view)
    view.setPage(page)
    # ابدأ بصفحة الدخول بدون شريط الأدوات
    view.setUrl(QUrl(LOGIN_URL))
    win.setCentralWidget(view)

    toolbar = QToolBar("Navigation")
    toolbar.setMovable(False)
    toolbar.setStyleSheet(
        "QToolBar{background:#0f172a;spacing:6px;padding:4px;}"
        "QToolButton{color:#e2e8f0;padding:6px 10px;}"
    )
    win.addToolBar(toolbar)
    toolbar.hide()  # مخفي حتى بعد تسجيل الدخول

    def go(path: str) -> None:
        view.setUrl(QUrl(f"{BASE_URL}/{path}"))

    actions = [
        ("GCS", lambda: go("gcs.html")),
        ("الحساسات", lambda: go("sensors.html")),
        ("التقدير", lambda: go("estimation.html")),
        ("المهام", lambda: go("mission.html")),
        ("البيئة", lambda: go("environment.html")),
        ("التحليل", lambda: go("analysis.html")),
        ("المحاكاة", lambda: go("simulation.html")),
        ("تحديث", view.reload),
        ("متصفح", lambda: webbrowser.open(view.url().toString())),
    ]
    for label, slot in actions:
        act = QAction(label, win)
        act.triggered.connect(slot)
        toolbar.addAction(act)

    status = QStatusBar()
    status.setStyleSheet("color:#94a3b8;background:#020617;")
    win.setStatusBar(status)
    status_label = QLabel("جاري الاتصال...")
    status.addWidget(status_label)

    def sync_chrome_for_url(url: str) -> None:
        """إخفاء شريط الأدوات في صفحة الدخول فقط."""
        is_login = "login.html" in url or url.rstrip("/").endswith(":8000")
        # بعد login يذهب لـ index/gcs — أظهر الشريط
        if "login.html" in url:
            toolbar.hide()
            status.hide()
            win.setWindowTitle("Autopilot LQG — تسجيل الدخول")
        else:
            toolbar.show()
            status.show()
            win.setWindowTitle("Autopilot LQG — Ground Control Station")

    def on_url_changed(qurl: QUrl) -> None:
        sync_chrome_for_url(qurl.toString())

    view.urlChanged.connect(on_url_changed)
    sync_chrome_for_url(LOGIN_URL)

    def check_health() -> None:
        ok = _port_open()
        status_label.setText(
            "Backend: متصل · " + view.url().toString()
            if ok
            else "Backend: غير متصل — حاول إعادة التشغيل"
        )

    timer = QTimer(win)
    timer.timeout.connect(check_health)
    timer.start(2000)
    check_health()

    win.show()
    code = app.exec()
    # Keep backend if user started it externally; only stop if we spawned it
    # and this was a dedicated desktop session.
    return int(code)


def main() -> int:
    _disable_proxies()
    try:
        return launch_pyside()
    except ImportError as exc:
        print(f"PySide6 غير متوفر ({exc}) — فتح المتصفح بدلاً منه.")
        print("تثبيت: python -m pip install PySide6")
        return launch_browser_fallback()


if __name__ == "__main__":
    raise SystemExit(main())
