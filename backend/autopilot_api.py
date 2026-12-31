"""
FastAPI router for Phase 3–10 autopilot features.

Mounted from main.py without replacing existing LQG / Webots / DB routes.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Optional
import json
import time

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from authz import require_authenticated_user, require_permission
from autopilot_services import get_services
from autopilot.mission import Waypoint, MissionCommand, MissionItem
from autopilot.dynamics import DynamicsMode
from autopilot.navigation import Obstacle, Pose3D

router = APIRouter(
    tags=["autopilot"],
    dependencies=[Depends(require_authenticated_user)],
)


# ---------- Schemas ----------

class NameRequest(BaseModel):
    name: str


class FusionModeRequest(BaseModel):
    mode: str = "gps_imu"


class DynamicsModeRequest(BaseModel):
    mode: str


class DynamicsParamsRequest(BaseModel):
    mass: Optional[float] = None
    ixx: Optional[float] = None
    iyy: Optional[float] = None
    izz: Optional[float] = None
    g: Optional[float] = None
    drag_lin: Optional[float] = None
    drag_quad: Optional[float] = None
    payload_kg: Optional[float] = None
    motor_constant: Optional[float] = None
    ground_effect_gain: Optional[float] = None
    wind: Optional[List[float]] = None


class SoftSimStart(BaseModel):
    target_z: float = 3.0
    sim_speed: float = 1.0
    reset: bool = True


class GotoRequest(BaseModel):
    x: float
    y: float
    z: Optional[float] = None
    yaw: float = 0.0


class WaypointRequest(BaseModel):
    mission_id: str
    x: float
    y: float
    z: float
    yaw: float = 0.0
    priority: int = 0


class MissionCreateRequest(BaseModel):
    name: str
    takeoff_z: float = 3.0


class MissionIdRequest(BaseModel):
    mission_id: str


class ControllerSelect(BaseModel):
    name: str


class CompareControllersRequest(BaseModel):
    names: List[str] = Field(default_factory=lambda: ["lqg", "pid", "cascade"])
    time_span: float = 5.0
    target_z: float = 3.0


class EnvironmentUpdate(BaseModel):
    wind: Optional[List[float]] = None
    rain: Optional[float] = None
    fog: Optional[float] = None
    snow: Optional[float] = None
    dust: Optional[float] = None
    temperature_c: Optional[float] = None
    lighting: Optional[float] = None
    time_of_day_h: Optional[float] = None
    terrain: Optional[str] = None
    surface_friction: Optional[float] = None
    visibility_m: Optional[float] = None


class ObstacleRequest(BaseModel):
    x: float
    y: float
    radius: float = 1.5
    name: str = ""
    z_min: float = 0.0
    z_max: float = 50.0


class GeofenceRequest(BaseModel):
    x_min: float = -40
    x_max: float = 40
    y_min: float = -40
    y_max: float = 40
    z_max: float = 30


class SimSpeedRequest(BaseModel):
    speed: float = 1.0


# ---------- Status / GCS ----------

@router.get("/api/autopilot/status")
def api_status(_user=Depends(require_permission("simulation.read"))):
    return get_services().gcs_snapshot()


@router.get("/api/gcs/snapshot")
def api_gcs(_user=Depends(require_permission("simulation.read"))):
    return get_services().gcs_snapshot()


@router.get("/api/gcs/logs")
def api_logs(
    n: int = 50,
    _user=Depends(require_permission("simulation.read")),
):
    svc = get_services()
    return {"logs": svc.logs[-n:], "errors": svc.errors[-n:]}


# ---------- Soft sim ----------

@router.post("/api/sim/start")
def api_sim_start(
    req: SoftSimStart,
    _user=Depends(require_permission("simulation.run")),
):
    svc = get_services()
    svc.sim_speed = max(0.1, min(req.sim_speed, 10.0))
    return svc.start_soft_sim(target_z=req.target_z, reset=req.reset)


@router.post("/api/sim/stop")
def api_sim_stop(_user=Depends(require_permission("simulation.run"))):
    return get_services().stop_soft_sim()


@router.post("/api/sim/step")
def api_sim_step(_user=Depends(require_permission("simulation.run"))):
    return get_services().step_once()


@router.post("/api/sim/speed")
def api_sim_speed(
    req: SimSpeedRequest,
    _user=Depends(require_permission("simulation.run")),
):
    svc = get_services()
    svc.sim_speed = max(0.1, min(req.speed, 10.0))
    return {"sim_speed": svc.sim_speed}


# ---------- Estimators ----------

@router.post("/api/estimators/select")
def api_est_select(
    req: NameRequest,
    _user=Depends(require_permission("simulation.run")),
):
    try:
        get_services().estimators.set_active(req.name)
        get_services()._sync_estimator_model()
    except KeyError:
        raise HTTPException(404, "estimator not found")
    return {"active": get_services().estimators.active}


@router.post("/api/estimators/fusion")
def api_est_fusion(
    req: FusionModeRequest,
    _user=Depends(require_permission("simulation.run")),
):
    get_services().estimators.fusion_mode = req.mode
    return {"fusion_mode": req.mode}


@router.get("/api/estimators/estimate")
def api_est_get(_user=Depends(require_permission("simulation.read"))):
    svc = get_services()
    return svc.last_estimate or svc.estimators.get().get_estimate().to_dict()


@router.get("/api/estimators/history")
def api_est_history(_user=Depends(require_permission("simulation.read"))):
    svc = get_services()
    return {
        "time": svc.history_t[-200:],
        "x_true": svc.history_true[-200:],
        "x_hat": svc.history_hat[-200:],
    }


# ---------- Dynamics ----------

@router.get("/api/dynamics")
def api_dyn_get(_user=Depends(require_permission("simulation.read"))):
    return get_services().dynamics.snapshot()


@router.post("/api/dynamics/mode")
def api_dyn_mode(
    req: DynamicsModeRequest,
    _user=Depends(require_permission("simulation.run")),
):
    try:
        get_services().dynamics.set_mode(DynamicsMode(req.mode))
    except ValueError:
        raise HTTPException(400, "invalid mode")
    get_services()._sync_estimator_model()
    return get_services().dynamics.snapshot()


@router.post("/api/dynamics/params")
def api_dyn_params(
    req: DynamicsParamsRequest,
    _user=Depends(require_permission("simulation.run")),
):
    payload = {k: v for k, v in req.model_dump().items() if v is not None}
    get_services().dynamics.update_params(**payload)
    get_services()._sync_estimator_model()
    return get_services().dynamics.snapshot()


# ---------- Controllers ----------

@router.get("/api/controllers")
def api_ctrl_list(_user=Depends(require_permission("controller.read"))):
    svc = get_services()
    return {"controllers": svc.controllers.list_controllers(), "active": svc.controllers.active}


@router.post("/api/controllers/select")
def api_ctrl_select(
    req: ControllerSelect,
    _user=Depends(require_permission("simulation.run")),
):
    try:
        get_services().controllers.set_active(req.name)
    except KeyError:
        raise HTTPException(404, "controller not found")
    get_services().log("info", f"Controller -> {req.name}")
    return {"active": req.name}


@router.post("/api/controllers/compare")
def api_ctrl_compare(
    req: CompareControllersRequest,
    _user=Depends(require_permission("simulation.run")),
):
    return get_services().compare_controllers_run(req.names, req.time_span, req.target_z)


# ---------- Mission ----------

@router.get("/api/missions")
def api_missions(_user=Depends(require_permission("simulation.read"))):
    return get_services().missions.status()


@router.post("/api/missions/create")
def api_mission_create(
    req: MissionCreateRequest,
    _user=Depends(require_permission("simulation.run")),
):
    svc = get_services()
    m = svc.missions.create(req.name)
    m.items.append(MissionItem(command=MissionCommand.TAKEOFF, params={"z": req.takeoff_z}))
    return m.to_dict()


@router.post("/api/missions/waypoint")
def api_mission_wp(
    req: WaypointRequest,
    _user=Depends(require_permission("simulation.run")),
):
    svc = get_services()
    if req.mission_id not in svc.missions.missions:
        raise HTTPException(404, "mission not found")
    m = svc.missions.add_waypoint(
        req.mission_id,
        Waypoint(req.x, req.y, req.z, yaw=req.yaw, priority=req.priority),
    )
    return m.to_dict()


@router.post("/api/missions/start")
def api_mission_start(
    req: MissionIdRequest,
    _user=Depends(require_permission("simulation.run")),
):
    svc = get_services()
    if req.mission_id not in svc.missions.missions:
        raise HTTPException(404, "mission not found")
    m = svc.missions.start(req.mission_id)
    # Build nav path
    cur = Pose3D(float(svc.x_true[0]), float(svc.x_true[1]), float(svc.x_true[2]))
    wps = []
    for it in m.items:
        if it.waypoint:
            wps.append(Pose3D(it.waypoint.x, it.waypoint.y, it.waypoint.z, it.waypoint.yaw))
        elif it.command == MissionCommand.TAKEOFF:
            wps.append(Pose3D(cur.x, cur.y, it.params.get("z", 3.0)))
    if wps:
        svc.navigation.plan_mission(cur, wps)
    if not svc.soft_sim_running:
        svc.start_soft_sim()
    svc.controllers.set_active("mission")
    return m.to_dict()


@router.post("/api/missions/pause")
def api_mission_pause(_user=Depends(require_permission("simulation.run"))):
    get_services().missions.pause()
    return get_services().missions.status()


@router.post("/api/missions/resume")
def api_mission_resume(_user=Depends(require_permission("simulation.run"))):
    get_services().missions.resume()
    return get_services().missions.status()


@router.post("/api/missions/abort")
def api_mission_abort(_user=Depends(require_permission("simulation.run"))):
    get_services().missions.abort()
    return get_services().missions.status()


@router.post("/api/missions/save")
def api_mission_save(
    req: MissionIdRequest,
    _user=Depends(require_permission("simulation.run")),
):
    path = get_services().missions.save(req.mission_id)
    return {"path": str(path)}


@router.post("/api/missions/load")
def api_mission_load(
    path: str,
    _user=Depends(require_permission("simulation.run")),
):
    p = Path(path)
    if not p.exists():
        raise HTTPException(404, "file not found")
    m = get_services().missions.load(p)
    return m.to_dict()


@router.post("/api/goto")
def api_goto(
    req: GotoRequest,
    _user=Depends(require_permission("simulation.run")),
):
    return get_services().goto(req.x, req.y, req.z, req.yaw)


@router.post("/api/rtl")
def api_rtl(_user=Depends(require_permission("simulation.run"))):
    return get_services().rtl()


@router.post("/api/emergency_stop")
def api_estop(_user=Depends(require_permission("simulation.run"))):
    return get_services().emergency_stop()


# ---------- Navigation ----------

@router.get("/api/navigation")
def api_nav(_user=Depends(require_permission("simulation.read"))):
    return get_services().navigation.status()


@router.post("/api/navigation/obstacle")
def api_nav_obs(
    req: ObstacleRequest,
    _user=Depends(require_permission("simulation.run")),
):
    get_services().navigation.add_obstacle(
        Obstacle(req.x, req.y, req.radius, req.z_min, req.z_max, req.name)
    )
    return get_services().navigation.status()


@router.post("/api/navigation/geofence")
def api_nav_geo(
    req: GeofenceRequest,
    _user=Depends(require_permission("simulation.run")),
):
    nav = get_services().navigation
    from autopilot.navigation import Geofence

    nfz = list(nav.geofence.no_fly)
    nav.geofence = Geofence(req.x_min, req.x_max, req.y_min, req.y_max, req.z_max)
    nav.geofence.no_fly = nfz
    return nav.status()


@router.post("/api/navigation/home")
def api_nav_home(
    req: GotoRequest,
    _user=Depends(require_permission("simulation.run")),
):
    get_services().navigation.set_home(Pose3D(req.x, req.y, req.z or 0.0, req.yaw))
    return get_services().navigation.status()


# ---------- Environment ----------

@router.get("/api/environment")
def api_env_get(_user=Depends(require_permission("simulation.read"))):
    return get_services().environment.state.to_dict()


def _push_environment_to_webots(extra: Optional[dict] = None) -> dict:
    """Forward environment to Webots via flight_command file (+ TCP if connected)."""
    from webots_bridge import bridge

    st = get_services().environment.state.to_dict()
    msg = {
        "type": "environment",
        "action": "start",
        "enabled": True,
        "terrain": st.get("terrain", "flat"),
        "wind": st.get("wind"),
        "fog": st.get("fog", 0),
        "dust": st.get("dust", 0),
        "rain": st.get("rain", 0),
        "snow": st.get("snow", 0),
        "lighting": st.get("lighting", 1),
        "time_of_day_h": st.get("time_of_day_h", 12),
        "teleport": False,
    }
    if extra:
        msg.update(extra)
    # Zone home targets when teleporting
    if msg.get("teleport") and msg.get("home"):
        hx, hy, hz = msg["home"][:3]
        msg["target_x"], msg["target_y"], msg["target_z"] = float(hx), float(hy), float(hz or 3)

    # Also keep legacy env_command.json for compatibility
    runtime = Path(__file__).resolve().parent.parent / "webots" / "runtime"
    runtime.mkdir(parents=True, exist_ok=True)
    try:
        (runtime / "env_command.json").write_text(
            json.dumps(msg, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        file_ok = True
    except OSError:
        file_ok = False

    sent = bridge.send_command(msg)
    st_bridge = bridge.status()
    cstat = st_bridge.get("controller_status") or {}
    return {
        "webots_synced": bool(sent or file_ok),
        "webots_connected": bool(st_bridge.get("controller_connected")),
        "webots_tcp": bool(st_bridge.get("controller_connected")),
        "webots_file": True,
        "bridge_listening": bool(st_bridge.get("bridge_listening")),
        "controller_running": bool(cstat.get("present") and float(cstat.get("age_s", 999)) < 5),
        "terrain": st.get("terrain"),
        "flight_command": st_bridge.get("flight_command"),
    }


@router.post("/api/environment")
def api_env_set(
    req: EnvironmentUpdate,
    _user=Depends(require_permission("environment.write")),
):
    payload = {k: v for k, v in req.model_dump().items() if v is not None}
    if "time_of_day_h" in payload:
        get_services().environment.set_time_of_day(payload.pop("time_of_day_h"))
    terrain = payload.get("terrain")
    if payload:
        get_services().environment.set_weather(**payload)
    zone = None
    if terrain is not None:
        zone = get_services().apply_terrain_zone(str(terrain), teleport_soft=True)
        # تحديث نقطة المنزل للملاحة
        hx, hy, hz = zone["home"]
        get_services().navigation.home = Pose3D(hx, hy, hz)
    out = get_services().environment.state.to_dict()
    extra = {"teleport": False}
    if zone:
        extra = {
            "teleport": True,  # zone change → allow one teleport in Webots
            "home": list(zone["home"]),
            "bounds": [
                zone["x_min"],
                zone["x_max"],
                zone["y_min"],
                zone["y_max"],
                zone["z_max"],
            ],
        }
    sync = _push_environment_to_webots(extra)
    out.update(sync)
    if zone:
        out["active_zone"] = zone
    if not sync.get("webots_tcp"):
        out["hint"] = (
            "تم تطبيق المنطقة على Soft-Sim والملف. لرؤيتها في Webots: شغّل Webots 3D "
            "ثم Reload world ثم ▶ واختر التضاريس مرة أخرى."
        )
    return out


@router.post("/api/environment/disturbance")
def api_env_dist(
    scale: float = 1.0,
    _user=Depends(require_permission("environment.write")),
):
    st = get_services().environment.inject_random_disturbance(scale)
    out = st.to_dict()
    out.update(_push_environment_to_webots())
    return out


# ---------- Telemetry ----------

@router.post("/api/telemetry/start")
def api_tel_start(_user=Depends(require_permission("simulation.run"))):
    sid = get_services().telemetry.start()
    return {"session_id": sid, "recording": True}


@router.post("/api/telemetry/stop")
def api_tel_stop(_user=Depends(require_permission("simulation.run"))):
    return get_services().telemetry.stop()


@router.get("/api/telemetry/latest")
def api_tel_latest(
    n: int = 20,
    _user=Depends(require_permission("simulation.read")),
):
    return {"frames": get_services().telemetry.latest(n)}


@router.post("/api/telemetry/export/json")
def api_tel_json(_user=Depends(require_permission("simulation.run"))):
    path = get_services().telemetry.export_json()
    return {"path": str(path)}


@router.post("/api/telemetry/export/csv")
def api_tel_csv(_user=Depends(require_permission("simulation.run"))):
    path = get_services().telemetry.export_csv()
    return {"path": str(path)}


@router.post("/api/telemetry/replay/load")
def api_tel_replay_load(
    path: str,
    _user=Depends(require_permission("simulation.run")),
):
    p = Path(path)
    if not p.exists():
        raise HTTPException(404, "file not found")
    n = get_services().telemetry.load_replay(p)
    return {"frames": n}


@router.get("/api/telemetry/replay/next")
def api_tel_replay_next(_user=Depends(require_permission("simulation.read"))):
    frame = get_services().telemetry.replay_next()
    return {"frame": frame, "status": get_services().telemetry.replay_status()}


# ---------- Analysis ----------

@router.get("/api/analysis/full")
def api_analysis_full(_user=Depends(require_permission("simulation.read"))):
    return get_services().build_full_analysis()


@router.post("/api/analysis/controllers")
def api_analysis_ctrl(
    req: CompareControllersRequest,
    _user=Depends(require_permission("simulation.run")),
):
    return get_services().compare_controllers_run(req.names, req.time_span, req.target_z)
