from fastapi import FastAPI, HTTPException, Depends
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse, RedirectResponse
from pydantic import BaseModel, Field
from typing import List, Optional, Dict, Any
from pathlib import Path
import json
import numpy as np

from drone_model import QuadcopterModel
from lqg_controller import LQGController
from db import (
    init_db,
    save_simulation_run,
    list_simulation_runs,
    get_simulation_run,
    authenticate_user,
    get_dashboard_stats,
    list_aircraft_models,
    create_aircraft_model,
    create_aircraft_version,
    update_aircraft_version,
    get_aircraft_version,
    list_controller_settings,
    get_controller_setting,
    create_controller_setting,
    list_reports,
    compare_experiments,
    update_user_profile,
    list_users,
    list_audit_logs,
    create_experiment_comparison,
    write_audit_log,
    create_user_account,
    list_roles,
    user_can_access_experiment,
)
from authz import (
    SESSION_TTL_SECONDS,
    issue_session_token,
    require_authenticated_user,
    require_permission,
)
from webots_bridge import bridge
from autopilot_services import get_services
from autopilot_api import router as autopilot_router


FRONTEND_DIR = Path(__file__).resolve().parent.parent / "frontend"

app = FastAPI(
    title="Quadcopter LQG Autopilot API",
    description="خادم النموذج الرياضي ومتحكم LQG والمحاكاة وقاعدة بيانات ERD + منصة الطيار الآلي Phases 3–10",
    version="3.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://127.0.0.1:8000", "http://localhost:8000"],
    allow_credentials=False,
    allow_methods=["GET", "POST", "PUT"],
    allow_headers=["Authorization", "Content-Type"],
)


@app.on_event("startup")
def on_startup():
    init_db()
    services = get_services()

    def _on_webots_telemetry(msg: dict) -> None:
        # Webots = مصدر الفيزياء الحقيقي للمجسم 3D
        services.apply_webots_telemetry(msg)

    def _on_controller_hello(_msg: dict) -> None:
        # ادفع إعدادات البيئة الحالية فور اتصال المتحكم (TCP + ملف)
        try:
            from autopilot_api import _push_environment_to_webots

            _push_environment_to_webots({"teleport": False})
        except Exception:
            try:
                st = services.environment.state.to_dict()
                bridge.send_command({"type": "environment", "teleport": False, **st})
            except Exception:
                pass

    bridge.on_telemetry = _on_webots_telemetry
    bridge.on_controller_hello = _on_controller_hello
    # افتح منفذ 9001 دائماً منذ إقلاع السيرفر (قبل Webots)
    ok = bridge.ensure_server()
    print(f"[startup] Webots bridge :9001 listening={ok}")


# ---------- Schemas ----------

class DroneParameters(BaseModel):
    mass: float = Field(default=1.2)
    ixx: float = Field(default=0.015)
    iyy: float = Field(default=0.015)
    izz: float = Field(default=0.030)
    g: float = Field(default=9.81)


class LQGParameters(BaseModel):
    drone: DroneParameters = Field(default_factory=DroneParameters)
    q_diag: List[float] = Field(default=[10.0] * 12)
    r_diag: List[float] = Field(default=[1.0] * 4)
    w_diag: List[float] = Field(default=[0.01] * 12)
    v_diag: List[float] = Field(default=[0.1] * 12)


class SimulationRequest(BaseModel):
    drone: DroneParameters
    lqg: LQGParameters
    time_span: float = Field(default=5.0)
    dt: float = Field(default=0.01)
    x_ref: List[float] = Field(default=[0.0] * 12)
    save: bool = Field(default=True)
    experiment_name: Optional[str] = None
    aircraft_version_id: Optional[int] = None
    controller_setting_id: Optional[int] = None
    user_name: str = "researcher"
    wind: List[float] = Field(default_factory=lambda: [0.0, 0.0, 0.0])
    wind_start: float = 0.0
    wind_end: Optional[float] = None
    inject_random_disturbance: bool = False
    disturbance_scale: float = 1.0


class LoginRequest(BaseModel):
    username: str
    password: str


class RegisterRequest(BaseModel):
    username: str
    password: str
    full_name: str
    email: str = ""
    role_name: str = "Researcher"
    institution: str = ""
    affiliation: str = ""
    department: str = ""
    study_level: str = ""
    license_no: str = ""


class AdminCreateUserRequest(BaseModel):
    username: str
    password: str
    full_name: str
    email: str = ""
    role_name: str = "Researcher"
    institution: str = ""
    affiliation: str = ""
    department: str = ""
    study_level: str = ""
    license_no: str = ""


def _viewer_scope(user=Depends(require_authenticated_user)):
    return {
        "username": user["UserName"],
        "as_admin": user.get("RoleName") == "Admin",
        "user": user,
    }


class AircraftModelCreate(BaseModel):
    model_name: str
    description: str = ""
    developer: str = ""


class AircraftVersionCreate(BaseModel):
    aircraft_model_id: int
    version_name: str
    mass: float = 1.2
    ixx: float = 0.015
    iyy: float = 0.015
    izz: float = 0.03
    length: float = 0.45
    width: float = 0.45
    height: float = 0.12
    version_tag: str = ""


class AircraftVersionUpdate(BaseModel):
    version_name: Optional[str] = None
    mass: Optional[float] = None
    ixx: Optional[float] = None
    iyy: Optional[float] = None
    izz: Optional[float] = None
    length: Optional[float] = None
    width: Optional[float] = None
    height: Optional[float] = None
    version_tag: Optional[str] = None


class ControllerSettingCreate(BaseModel):
    setting_name: str
    description: str = ""
    q_diag: List[float] = Field(default=[10.0] * 12)
    r_diag: List[float] = Field(default=[1.0] * 4)
    w_diag: List[float] = Field(default=[0.01] * 12)
    v_diag: List[float] = Field(default=[0.1] * 12)
    drone: DroneParameters = Field(default_factory=DroneParameters)
    compute_gains: bool = True


class CompareRequest(BaseModel):
    experiment_ids: List[int]
    save: bool = True
    comparison_name: str = "مقارنة تجارب"
    user_name: str = "researcher"
    notes: str = ""


class ProfileUpdate(BaseModel):
    user_id: int
    full_name: Optional[str] = None
    email: Optional[str] = None
    password: Optional[str] = None
    current_password: Optional[str] = None


class WebotsStartRequest(BaseModel):
    target_z: float = 3.0
    experiment_name: Optional[str] = "Webots LQG Hover"
    save_on_stop: bool = True
    user_name: str = "researcher"
    aircraft_version_id: Optional[int] = None
    controller_setting_id: Optional[int] = None


class WebotsCommandRequest(BaseModel):
    target_z: Optional[float] = None
    target_x: Optional[float] = None
    target_y: Optional[float] = None
    action: Optional[str] = None  # start | stop


class WebotsCameraRequest(BaseModel):
    camera: str = "front"  # front|down|oblique|left|right|rear


def _build_drone(params: DroneParameters) -> QuadcopterModel:
    return QuadcopterModel(
        mass=params.mass, ixx=params.ixx, iyy=params.iyy, izz=params.izz, g=params.g
    )


def _validate_diag_lengths(lqg: LQGParameters) -> None:
    if len(lqg.q_diag) != 12:
        raise ValueError("q_diag يجب أن يحتوي على 12 عنصراً")
    if len(lqg.r_diag) != 4:
        raise ValueError("r_diag يجب أن يحتوي على 4 عناصر")
    if len(lqg.w_diag) != 12:
        raise ValueError("w_diag يجب أن يحتوي على 12 عنصراً")
    if len(lqg.v_diag) != 12:
        raise ValueError("v_diag يجب أن يحتوي على 12 عنصراً")


# ---------- Core ----------

@app.get("/")
def root():
    """توجيه المتصفح إلى واجهة الدخول"""
    login_page = FRONTEND_DIR / "login.html"
    if login_page.exists():
        return RedirectResponse(url="/login.html")
    return {"status": "online", "message": "خادم Autopilot LQG يعمل", "version": "3.0.0"}


@app.get("/api/health")
def health():
    return {
        "status": "online",
        "message": "خادم Autopilot LQG يعمل",
        "version": "3.0.0",
        "features": [
            "sensors",
            "estimators",
            "dynamics",
            "controllers",
            "mission",
            "navigation",
            "environment",
            "telemetry",
            "analysis",
            "gcs",
            "soft_sim",
            "webots",
        ],
    }


@app.post("/api/auth/login")
def login(req: LoginRequest):
    user = authenticate_user(req.username, req.password)
    if not user:
        raise HTTPException(status_code=401, detail="اسم المستخدم أو كلمة المرور غير صحيحة")
    return {
        "status": "ok",
        "user": user,
        "access_token": issue_session_token(user),
        "token_type": "bearer",
        "expires_in": SESSION_TTL_SECONDS,
    }


@app.get("/api/auth/roles")
def api_public_roles():
    """أدوار التسجيل العام (بدون Admin)."""
    return {"roles": list_roles(include_admin=False)}


@app.post("/api/auth/register")
def api_register(req: RegisterRequest):
    try:
        created = create_user_account(
            username=req.username,
            password=req.password,
            full_name=req.full_name,
            email=req.email,
            role_name=req.role_name,
            allow_admin_role=False,
            institution=req.institution,
            affiliation=req.affiliation,
            department=req.department,
            study_level=req.study_level,
            license_no=req.license_no,
        )
        return {"status": "created", "user": created}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.get("/api/dashboard/stats")
def dashboard_stats(
    scope=Depends(_viewer_scope),
    _user=Depends(require_permission("simulation.read")),
):
    return get_dashboard_stats(
        owner_username=scope.get("username"),
        as_admin=bool(scope.get("as_admin")),
    )


@app.post("/api/drone/matrices")
def get_drone_matrices(
    params: DroneParameters,
    _user=Depends(require_permission("controller.read")),
):
    try:
        drone = _build_drone(params)
        A, B, C, D = drone.get_state_space()
        return {"A": A.tolist(), "B": B.tolist(), "C": C.tolist(), "D": D.tolist(), "info": drone.to_dict()}
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/api/lqg/compute")
def compute_lqg_gains(
    params: LQGParameters,
    _user=Depends(require_permission("controller.write")),
):
    try:
        _validate_diag_lengths(params)
        drone = _build_drone(params.drone)
        controller = LQGController(
            drone_model=drone,
            Q=np.diag(params.q_diag),
            R=np.diag(params.r_diag),
            W=np.diag(params.w_diag),
            V=np.diag(params.v_diag),
        )
        return {
            "K_gain": controller.K.tolist(),
            "L_gain": controller.L.tolist(),
            "K": controller.K.tolist(),
            "L": controller.L.tolist(),
            "status": "تم حساب مصفوفات الكسب K و L بنجاح",
        }
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"خطأ في حساب المخرجات: {str(e)}")


@app.post("/api/simulation/run")
def run_simulation(
    req: SimulationRequest,
    _user=Depends(require_permission("simulation.run")),
):
    try:
        if len(req.x_ref) != 12:
            raise ValueError("x_ref يجب أن يحتوي على 12 عنصراً")
        if req.dt <= 0 or req.time_span <= 0:
            raise ValueError("time_span و dt يجب أن يكونا موجبين")

        drone_params = req.drone
        if req.aircraft_version_id:
            ver = get_aircraft_version(req.aircraft_version_id)
            if not ver:
                raise ValueError("إصدار الطائرة غير موجود")
            drone_params = DroneParameters(**ver["drone"])

        lqg_params = req.lqg
        if req.controller_setting_id:
            st = get_controller_setting(req.controller_setting_id)
            if not st:
                raise ValueError("إعداد المتحكم غير موجود")
            lqg_params = LQGParameters(
                drone=drone_params,
                q_diag=st["q_diag"] or [10.0] * 12,
                r_diag=st["r_diag"] or [1.0] * 4,
                w_diag=st["w_diag"] or [0.01] * 12,
                v_diag=st["v_diag"] or [0.1] * 12,
            )

        _validate_diag_lengths(lqg_params)
        drone = _build_drone(drone_params)
        controller = LQGController(
            drone_model=drone,
            Q=np.diag(lqg_params.q_diag),
            R=np.diag(lqg_params.r_diag),
            W=np.diag(lqg_params.w_diag),
            V=np.diag(lqg_params.v_diag),
        )

        num_steps = int(req.time_span / req.dt)
        if num_steps < 1:
            raise ValueError("عدد خطوات المحاكاة صغير جداً")

        time_vector = [round(i * req.dt, 3) for i in range(num_steps)]
        x_true = np.zeros(12)
        x_hat = np.zeros(12)
        x_ref = np.array(req.x_ref, dtype=float)
        history_true, history_hat, history_u = [], [], []

        process_cov = np.diag(lqg_params.w_diag) * req.dt
        process_cov = 0.5 * (process_cov + process_cov.T) + np.eye(12) * 1e-12
        V = np.diag(lqg_params.v_diag)
        wind = list(req.wind or [0.0, 0.0, 0.0])
        while len(wind) < 3:
            wind.append(0.0)
        wind_end = req.wind_end if req.wind_end is not None else req.time_span
        extra_dist = [0.0, 0.0, 0.0]
        if req.inject_random_disturbance:
            scale = float(req.disturbance_scale or 1.0)
            extra_dist = [
                float(np.random.randn() * 0.2 * scale),
                float(np.random.randn() * 0.2 * scale),
                float(np.random.randn() * 0.05 * scale),
            ]

        for step_i in range(num_steps):
            t_now = step_i * req.dt
            u = controller.compute_control_input(x_hat, x_ref)
            dx_true = controller.A @ x_true + controller.B @ u
            if req.wind_start <= t_now <= wind_end:
                dx_true[3] += wind[0] + extra_dist[0]
                dx_true[4] += wind[1] + extra_dist[1]
                dx_true[5] += wind[2] + extra_dist[2]
            process_noise = np.random.multivariate_normal(np.zeros(12), process_cov)
            x_true = x_true + dx_true * req.dt + process_noise
            sensor_noise = np.random.multivariate_normal(np.zeros(12), V)
            y_meas = controller.C @ x_true + sensor_noise
            x_hat = controller.kalman_filter_step(x_hat, u, y_meas, req.dt)
            history_true.append(x_true.tolist())
            history_hat.append(x_hat.tolist())
            history_u.append(u.tolist())
            # Feed Phase-3 sensor layer periodically (every ~10 steps) + final sample
            if step_i % 10 == 0:
                get_services().ingest_telemetry(
                    x_true=x_true.tolist(),
                    x_hat=x_hat.tolist(),
                    u=u.tolist(),
                )

        # Final sensor ingest from numeric run
        if history_true:
            get_services().ingest_telemetry(
                x_true=history_true[-1],
                x_hat=history_hat[-1],
                u=history_u[-1] if history_u else None,
            )

        run_id = None
        if req.save:
            dist_payload: List[Dict[str, Any]] = []
            if any(abs(float(w)) > 1e-12 for w in wind):
                dist_payload.append(
                    {
                        "disturbance_type": "Wind",
                        "magnitude": float(np.linalg.norm(wind)),
                        "start_time": float(req.wind_start),
                        "end_time": float(wind_end),
                        "direction": wind[:3],
                        "description": "رياح مطبّقة أثناء المحاكاة الرقمية",
                    }
                )
            if req.inject_random_disturbance:
                dist_payload.append(
                    {
                        "disturbance_type": "RandomBurst",
                        "magnitude": float(req.disturbance_scale),
                        "start_time": 0.0,
                        "end_time": float(req.time_span),
                        "direction": extra_dist,
                        "description": "اضطراب عشوائي إضافي",
                    }
                )
            run_id = save_simulation_run(
                mass=drone_params.mass,
                ixx=drone_params.ixx,
                iyy=drone_params.iyy,
                izz=drone_params.izz,
                g=drone_params.g,
                q_diag=lqg_params.q_diag,
                r_diag=lqg_params.r_diag,
                w_diag=lqg_params.w_diag,
                v_diag=lqg_params.v_diag,
                simulation_time=req.time_span,
                dt=req.dt,
                x_ref=req.x_ref,
                states_true=history_true,
                states_estimated=history_hat,
                control_inputs=history_u,
                time_vector=time_vector,
                k_gain=controller.K.tolist(),
                l_gain=controller.L.tolist(),
                experiment_name=req.experiment_name or f"LQG Hover Z={req.x_ref[2]:.2f}m",
                description=f"x_ref_z={req.x_ref[2]} wind={wind}",
                user_name=_user["UserName"],
                aircraft_version_id=req.aircraft_version_id,
                controller_setting_id=req.controller_setting_id,
                disturbances=dist_payload,
            )

        return {
            "time": time_vector,
            "states_true": history_true,
            "states_estimated": history_hat,
            "control_inputs": history_u,
            "run_id": run_id,
            "experiment_id": run_id,
            "sensors": get_services().sensors.list_sensors(),
        }
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"خطأ أثناء المحاكاة: {str(e)}")


# ---------- Aircraft ----------

@app.get("/api/aircraft/models")
def api_list_aircraft(_user=Depends(require_permission("models.read"))):
    return {"models": list_aircraft_models()}


@app.post("/api/aircraft/models")
def api_create_aircraft_model(
    req: AircraftModelCreate,
    _user=Depends(require_permission("models.write")),
):
    try:
        mid = create_aircraft_model(req.model_name, req.description, req.developer)
        return {"aircraft_model_id": mid, "status": "created"}
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/api/aircraft/versions")
def api_create_aircraft_version(
    req: AircraftVersionCreate,
    _user=Depends(require_permission("models.write")),
):
    try:
        vid = create_aircraft_version(
            aircraft_model_id=req.aircraft_model_id,
            version_name=req.version_name,
            mass=req.mass,
            ixx=req.ixx,
            iyy=req.iyy,
            izz=req.izz,
            length=req.length,
            width=req.width,
            height=req.height,
            version_tag=req.version_tag,
        )
        return {"aircraft_version_id": vid, "status": "created"}
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.put("/api/aircraft/versions/{version_id}")
def api_update_aircraft_version(
    version_id: int,
    req: AircraftVersionUpdate,
    _user=Depends(require_permission("models.write")),
):
    try:
        update_aircraft_version(
            version_id=version_id,
            version_name=req.version_name,
            mass=req.mass,
            ixx=req.ixx,
            iyy=req.iyy,
            izz=req.izz,
            length=req.length,
            width=req.width,
            height=req.height,
            version_tag=req.version_tag,
        )
        return {"status": "updated", "aircraft_version_id": version_id}
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.get("/api/aircraft/versions/{version_id}")
def api_get_version(
    version_id: int,
    _user=Depends(require_permission("models.read")),
):
    ver = get_aircraft_version(version_id)
    if not ver:
        raise HTTPException(status_code=404, detail="الإصدار غير موجود")
    return ver


# ---------- Controller settings ----------

@app.get("/api/controller/settings")
def api_list_settings(_user=Depends(require_permission("controller.read"))):
    return {"settings": list_controller_settings()}


@app.get("/api/controller/settings/{setting_id}")
def api_get_setting(
    setting_id: int,
    _user=Depends(require_permission("controller.read")),
):
    st = get_controller_setting(setting_id)
    if not st:
        raise HTTPException(status_code=404, detail="الإعداد غير موجود")
    return st


@app.post("/api/controller/settings")
def api_create_setting(
    req: ControllerSettingCreate,
    _user=Depends(require_permission("controller.write")),
):
    try:
        if len(req.q_diag) != 12 or len(req.r_diag) != 4 or len(req.w_diag) != 12 or len(req.v_diag) != 12:
            raise ValueError("أبعاد مصفوفات الأوزان غير صحيحة")
        k_gain = l_gain = None
        if req.compute_gains:
            drone = _build_drone(req.drone)
            controller = LQGController(
                drone_model=drone,
                Q=np.diag(req.q_diag),
                R=np.diag(req.r_diag),
                W=np.diag(req.w_diag),
                V=np.diag(req.v_diag),
            )
            k_gain = controller.K.tolist()
            l_gain = controller.L.tolist()
        sid = create_controller_setting(
            setting_name=req.setting_name,
            description=req.description,
            q_diag=req.q_diag,
            r_diag=req.r_diag,
            w_diag=req.w_diag,
            v_diag=req.v_diag,
            k_gain=k_gain,
            l_gain=l_gain,
        )
        return {
            "controller_setting_id": sid,
            "K_gain": k_gain,
            "L_gain": l_gain,
            "status": "created",
        }
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


# ---------- Experiments / Reports / Compare ----------

@app.get("/api/simulations")
def get_simulations(
    limit: int = 50,
    scope=Depends(_viewer_scope),
    _user=Depends(require_permission("simulation.read")),
):
    try:
        return {
            "runs": list_simulation_runs(
                limit=max(1, min(limit, 200)),
                owner_username=scope.get("username"),
                as_admin=bool(scope.get("as_admin")),
            ),
            "scope": "all" if scope.get("as_admin") else "mine",
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/api/simulations/{run_id}")
def get_simulation_details(
    run_id: int,
    scope=Depends(_viewer_scope),
    _user=Depends(require_permission("simulation.read")),
):
    run = get_simulation_run(run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="السجل غير موجود")
    owner = (run.get("user") or {}).get("user_name")
    if not scope.get("as_admin") and owner != scope.get("username"):
        raise HTTPException(status_code=403, detail="هذه التجربة تخص مستخدمًا آخر")
    return run


@app.post("/api/experiments/compare")
def api_compare(
    req: CompareRequest,
    scope=Depends(_viewer_scope),
    _user=Depends(require_permission("compare.run")),
):
    if not req.experiment_ids:
        raise HTTPException(status_code=400, detail="اختر تجربتين على الأقل")
    for eid in req.experiment_ids[:5]:
        if not user_can_access_experiment(
            int(eid),
            requester_username=scope.get("username"),
            as_admin=bool(scope.get("as_admin")),
        ):
            raise HTTPException(status_code=403, detail=f"لا يمكن مقارنة التجربة #{eid}")
    data = compare_experiments(req.experiment_ids[:5])
    comparison_id = None
    if req.save and len(req.experiment_ids) >= 2:
        try:
            comparison_id = create_experiment_comparison(
                user_name=scope["username"],
                comparison_name=req.comparison_name,
                experiment_ids=req.experiment_ids[:5],
                notes=req.notes,
            )
        except Exception as e:
            raise HTTPException(status_code=400, detail=str(e))
    data["comparison_id"] = comparison_id
    return data


@app.get("/api/reports")
def api_reports(
    limit: int = 50,
    scope=Depends(_viewer_scope),
    _user=Depends(require_permission("reports.read")),
):
    return {
        "reports": list_reports(
            limit=max(1, min(limit, 200)),
            owner_username=scope.get("username"),
            as_admin=bool(scope.get("as_admin")),
        ),
        "scope": "all" if scope.get("as_admin") else "mine",
    }


@app.get("/api/users")
def api_users(scope=Depends(_viewer_scope)):
    if scope.get("as_admin"):
        return {"users": list_users(), "scope": "all"}
    # غير المدير يرى حسابه فقط
    me = scope.get("user")
    if not me:
        raise HTTPException(status_code=401, detail="يلزم تسجيل الدخول")
    return {
        "users": [
            {
                "UserID": me["UserID"],
                "UserName": me["UserName"],
                "FullName": me.get("FullName"),
                "Email": me.get("Email"),
                "RoleName": me.get("RoleName"),
            }
        ],
        "scope": "mine",
    }


@app.get("/api/admin/roles")
def api_admin_roles(_user=Depends(require_permission("users.manage"))):
    return {"roles": list_roles(include_admin=True)}


@app.post("/api/admin/users")
def api_admin_create_user(
    req: AdminCreateUserRequest,
    admin=Depends(require_permission("users.manage")),
):
    """المدير فقط — يمكنه إنشاء Admin أو أي دور آخر."""
    try:
        created = create_user_account(
            username=req.username,
            password=req.password,
            full_name=req.full_name,
            email=req.email,
            role_name=req.role_name,
            allow_admin_role=True,
            institution=req.institution,
            affiliation=req.affiliation,
            department=req.department,
            study_level=req.study_level,
            license_no=req.license_no,
            created_by_user_id=(admin or {}).get("UserID") if isinstance(admin, dict) else None,
        )
        return {"status": "created", "user": created}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.get("/api/audit")
def api_audit(limit: int = 100, _user=Depends(require_permission("audit.read"))):
    return {"logs": list_audit_logs(limit=max(1, min(limit, 500)))}


@app.post("/api/users/profile")
def api_update_profile(req: ProfileUpdate, user=Depends(require_authenticated_user)):
    is_self = user["UserID"] == req.user_id
    if not is_self and "users.manage" not in (user.get("permissions") or []):
        raise HTTPException(status_code=403, detail="يمكنك تعديل ملفك الشخصي فقط")
    if req.password:
        if not req.current_password or not authenticate_user(user["UserName"], req.current_password):
            raise HTTPException(
                status_code=403,
                detail="يلزم تأكيد كلمة المرور الحالية لتغيير كلمة المرور",
            )
    ok = update_user_profile(
        req.user_id, full_name=req.full_name, email=req.email, password=req.password
    )
    if not ok:
        raise HTTPException(status_code=404, detail="المستخدم غير موجود")
    write_audit_log(
        user_id=user["UserID"],
        action="user.profile_update",
        entity_name="Users",
        entity_id=str(req.user_id),
        status="ok",
    )
    return {"status": "updated"}


# ---------- Webots 3D bridge ----------

@app.get("/api/webots/status")
def webots_status(_user=Depends(require_permission("simulation.read"))):
    bridge.ensure_server()
    return bridge.status()


@app.post("/api/webots/reconnect")
def webots_reconnect(_user=Depends(require_permission("simulation.run"))):
    """Ensure :9001 is listening and ask operator to Reload world in Webots."""
    ok = bridge.ensure_server()
    # نبضة للملف حتى يعيد المتحكم المحاولة
    runtime = FRONTEND_DIR.parent / "webots" / "runtime"
    runtime.mkdir(parents=True, exist_ok=True)
    ping = {"type": "ping", "t": __import__("time").time()}
    try:
        (runtime / "bridge_ping.json").write_text(json.dumps(ping), encoding="utf-8")
    except OSError:
        pass
    st = bridge.status()
    return {
        "ok": ok,
        "hint": (
            "الجسر يستمع على 9001. في Webots اضغط Reload world ثم ▶ وانتظر حتى يصبح controller_connected=true."
            if ok
            else "فشل فتح المنفذ 9001 — أعد تشغيل start_gcs.bat وأغلق نوافذ Python القديمة."
        ),
        **st,
    }


@app.post("/api/webots/start")
def webots_start(
    req: WebotsStartRequest,
    _user=Depends(require_permission("simulation.run")),
):
    try:
        # أوقف Soft-Sim حتى لا تتعارض الأرقام مع المجسم 3D
        svc = get_services()
        svc.stop_soft_sim()
        svc.physics_source = "webots"
        zone = svc.environment.current_zone()
        hx, hy, hz = zone["home"]
        tz = float(req.target_z or hz)
        st = bridge.start(target_z=tz, target_x=hx, target_y=hy)
        # ادفع البيئة الحالية + هدف الإقلاع فوق مركز المنطقة
        try:
            from autopilot_api import _push_environment_to_webots
            _push_environment_to_webots({"teleport": False})
        except Exception:
            pass
        bridge.send_command(
            {
                "type": "set_reference",
                "target_x": hx,
                "target_y": hy,
                "target_z": tz,
                "x_ref": [hx, hy, tz, 0, 0, 0, 0, 0, 0, 0, 0, 0],
                "action": "start",
            }
        )
        svc.x_ref[0], svc.x_ref[1], svc.x_ref[2] = hx, hy, tz
        svc.log("info", f"Webots 3D started home=({hx},{hy}) z={tz}")
        meta = req.model_dump()
        meta["user_name"] = _user["UserName"]
        return {"status": "started", "physics_source": "webots", "home": [hx, hy, tz], **st, "meta": meta}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"تعذر تشغيل Webots: {e}")


@app.post("/api/webots/command")
def webots_command(
    req: WebotsCommandRequest,
    _user=Depends(require_permission("simulation.run")),
):
    # لا تستبدل X/Y بـ 0 عند إرسال target_z فقط (كان هذا يسحب الطائرة لخارج المنطقة)
    tx = float(req.target_x) if req.target_x is not None else float(bridge.target_x)
    ty = float(req.target_y) if req.target_y is not None else float(bridge.target_y)
    tz = float(req.target_z) if req.target_z is not None else float(bridge.target_z)
    payload = {
        "type": "set_reference",
        "action": req.action or "start",
        "target_x": tx,
        "target_y": ty,
        "target_z": tz,
        "x_ref": [tx, ty, tz, 0, 0, 0, 0, 0, 0, 0, 0, 0],
    }
    bridge.target_x, bridge.target_y, bridge.target_z = tx, ty, tz
    ok = bridge.send_command(payload)
    return {"ok": ok, "target": {"x": tx, "y": ty, "z": tz}, "status": bridge.status()}


@app.post("/api/webots/camera")
def webots_camera(
    req: WebotsCameraRequest,
    _user=Depends(require_permission("simulation.run")),
):
    """Switch onboard gimbal camera preset via flight_command file bus (+ TCP)."""
    cam = (req.camera or "front").lower().strip()
    allowed = {"front", "down", "oblique", "left", "right", "rear"}
    if cam not in allowed:
        raise HTTPException(status_code=400, detail=f"camera must be one of {sorted(allowed)}")
    # Preserve current flight targets; only change camera (no teleport/takeoff side-effects)
    ok = bridge.send_command(
        {
            "type": "camera",
            "camera": cam,
            "enabled": True,
            "target_x": bridge.target_x,
            "target_y": bridge.target_y,
            "target_z": bridge.target_z,
            "teleport": False,
        }
    )
    get_services().log("info", f"Webots camera -> {cam}")
    return {
        "ok": ok,
        "camera": cam,
        "hint": "البث من /api/webots/frame.jpg — تأكد أن Webots على ▶",
        "status": bridge.status(),
    }


@app.get("/api/webots/frame.jpg")
def webots_frame_jpg(_user=Depends(require_permission("simulation.read"))):
    """Single JPEG frame — reliable for Qt WebEngine / polling (preferred over MJPEG)."""
    from fastapi.responses import Response

    bridge._load_frame_file()
    jpeg = bridge.latest_jpeg
    if not jpeg:
        waiting = FRONTEND_DIR.parent / "webots" / "runtime" / "waiting.jpg"
        try:
            if waiting.exists():
                jpeg = waiting.read_bytes()
        except OSError:
            jpeg = None
    if not jpeg:
        # Tiny dark pixel fallback
        jpeg = (
            b"\xff\xd8\xff\xdb\x00C\x00\x08\x06\x06\x07\x06\x05\x08\x07\x07\x07\t\t"
            b"\x08\n\x0c\x14\r\x0c\x0b\x0b\x0c\x19\x12\x13\x0f\x14\x1d\x1a\x1f\x1e"
            b"\x1d\x1a\x1c\x1c $.\' \",#\x1c\x1c(7),01444\x1f\'9=82<.342\xff\xc0"
            b"\x00\x0b\x08\x00\x01\x00\x01\x01\x01\x11\x00\xff\xc4\x00\x14\x00\x01"
            b"\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x08\xff"
            b"\xc4\x00\x14\x10\x01\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00"
            b"\x00\x00\x00\x00\xff\xda\x00\x08\x01\x01\x00\x00?\x00\x7f\x3f\xff\xd9"
        )
    return Response(
        content=jpeg,
        media_type="image/jpeg",
        headers={"Cache-Control": "no-store, no-cache, must-revalidate, max-age=0"},
    )


@app.post("/api/webots/stop")
def webots_stop(
    save: bool = True,
    user_name: str = "researcher",
    experiment_name: str = "Webots LQG Hover",
    _user=Depends(require_permission("simulation.run")),
):
    hist = bridge.get_history_for_save()
    st = bridge.stop()
    run_id = None
    if save and hist["time"]:
        z = 2.0
        if hist["states_true"]:
            # استخدم آخر هدف معروف
            z = float(bridge.target_z)
        try:
            run_id = save_simulation_run(
                mass=1.2,
                ixx=0.015,
                iyy=0.015,
                izz=0.03,
                g=9.81,
                q_diag=[10, 10, 25, 10, 10, 10, 1, 1, 1, 1, 1, 1],
                r_diag=[1, 1, 1, 1],
                w_diag=[0.01] * 12,
                v_diag=[0.1] * 12,
                simulation_time=float(hist["time"][-1]) if hist["time"] else 0.0,
                dt=0.024,
                x_ref=[0, 0, z, 0, 0, 0, 0, 0, 0, 0, 0, 0],
                states_true=hist["states_true"],
                states_estimated=hist["states_estimated"],
                control_inputs=hist["control_inputs"],
                time_vector=hist["time"],
                experiment_name=experiment_name,
                description=f"x_ref_z={z} engine=webots",
                user_name=_user["UserName"],
            )
        except Exception as e:
            raise HTTPException(status_code=500, detail=f"توقفت الجلسة لكن فشل الحفظ: {e}")
    return {"status": "stopped", "experiment_id": run_id, **st}


@app.get("/api/webots/telemetry")
def webots_telemetry(_user=Depends(require_permission("simulation.read"))):
    return bridge.status()


@app.get("/api/webots/stream")
def webots_stream(_user=Depends(require_permission("simulation.read"))):
    from fastapi.responses import StreamingResponse
    import time as _time

    def gen():
        boundary = b"--frame"
        while True:
            bridge._load_frame_file()
            jpeg = bridge.latest_jpeg
            if jpeg:
                yield boundary + b"\r\nContent-Type: image/jpeg\r\n\r\n" + jpeg + b"\r\n"
            _time.sleep(0.08)

    return StreamingResponse(
        gen(),
        media_type="multipart/x-mixed-replace; boundary=frame",
        headers={"Cache-Control": "no-store"},
    )


# ---------- Phase 3: Sensor abstraction APIs ----------

class SensorToggleRequest(BaseModel):
    name: str
    enabled: bool


class SensorCalibrateRequest(BaseModel):
    name: str


class SensorTruthRequest(BaseModel):
    truth: dict
    timestamp: Optional[float] = None


@app.get("/api/sensors")
def api_sensors_list(_user=Depends(require_permission("simulation.read"))):
    return {"sensors": get_services().sensors.list_sensors()}


@app.get("/api/sensors/snapshot")
def api_sensors_snapshot(_user=Depends(require_permission("simulation.read"))):
    # If Webots is live, also refresh from last telemetry
    tel = bridge.latest_telemetry or {}
    if tel:
        get_services().ingest_telemetry(
            x_true=tel.get("x_true"),
            x_hat=tel.get("x_hat"),
            u=tel.get("u"),
            altitude=tel.get("altitude"),
        )
    return get_services().sensors.snapshot()


@app.get("/api/sensors/{name}/history")
def api_sensor_history(
    name: str,
    n: int = 50,
    _user=Depends(require_permission("simulation.read")),
):
    return {"name": name, "history": get_services().sensors.get_history(name, n=max(1, min(n, 500)))}


@app.post("/api/sensors/toggle")
def api_sensor_toggle(
    req: SensorToggleRequest,
    _user=Depends(require_permission("environment.write")),
):
    ok = get_services().sensors.set_enabled(req.name, req.enabled)
    if not ok:
        raise HTTPException(status_code=404, detail="sensor not found")
    return {"ok": True, "sensors": get_services().sensors.list_sensors()}


@app.post("/api/sensors/calibrate")
def api_sensor_calibrate(
    req: SensorCalibrateRequest,
    _user=Depends(require_permission("environment.write")),
):
    diag = get_services().sensors.calibrate(req.name)
    if diag is None:
        raise HTTPException(status_code=404, detail="sensor not found")
    return {"ok": True, "diagnostics": diag}


@app.post("/api/sensors/feed")
def api_sensor_feed(
    req: SensorTruthRequest,
    _user=Depends(require_permission("environment.write")),
):
    published = get_services().sensors.feed_truth(req.truth, timestamp=req.timestamp)
    return {"published": len(published), "snapshot": get_services().sensors.snapshot()}


# Phase 3–10 autopilot router (estimators, dynamics, controllers, mission, nav, env, telemetry, analysis, GCS)
app.include_router(autopilot_router)


# تقديم ملفات الواجهة من نفس الخادم (يمنع خطأ Failed to fetch عند فتح file://)
if FRONTEND_DIR.exists():
    app.mount("/", StaticFiles(directory=str(FRONTEND_DIR), html=True), name="frontend")


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=8000)
