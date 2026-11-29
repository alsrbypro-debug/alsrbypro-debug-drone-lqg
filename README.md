# Workflow الدقيق — drone_lqg_project

مختبر **Autopilot LQG v3**: واجهة GCS (ويب/سطح مكتب) + FastAPI + محركان فيزياء متنافيان (Soft-Sim الرقمي أو Webots 3D).

توثيق إضافي:

- [docs/report/](docs/report/) — تقرير التخرج (الفصل الأول: المقدمة)
- [autopilot/README.md](autopilot/README.md) — مراحل 3–10 وComposition root
- [webots/README.md](webots/README.md) — ربط Webots والجسر

---

## 1) خريطة المكونات

```mermaid
flowchart TB
  subgraph operator [Operator]
    Bat[start_gcs.bat]
    Desktop[desktop/gcs_launcher.py]
    UI[frontend GCS HTML/JS]
  end

  subgraph backend [Backend FastAPI :8000]
    Main[backend/main.py]
    Services[backend/autopilot_services.py]
    API[backend/autopilot_api.py]
    LQG[backend/lqg_controller.py]
    Bridge[backend/webots_bridge.py]
    DB[(database/lqg_lab.db)]
  end

  subgraph physics [Physics sources exclusive]
    Soft[Soft-Sim thread step_once]
    Webots[Webots + lqg_quad_controller PID]
  end

  Bat --> Desktop
  Desktop -->|uvicorn if needed| Main
  Desktop --> UI
  UI -->|HTTP REST| Main
  Main --> Services
  Main --> API
  Main --> Bridge
  Main --> DB
  Services --> Soft
  Soft --> LQG
  Bridge -->|TCP :9001 + file bus| Webots
  Webots -->|telemetry/camera| Bridge
  Bridge --> Services
```

| المجلد / الملف | الدور |
|---|---|
| [start_gcs.bat](start_gcs.bat) | نقطة الدخول الرئيسية للمشغّل |
| [desktop/gcs_launcher.py](desktop/gcs_launcher.py) | غلاف PySide6 + تشغيل Backend تلقائيًا |
| [backend/main.py](backend/main.py) | FastAPI: auth، LQG، محاكاة batch، Webots، static frontend |
| [backend/autopilot_services.py](backend/autopilot_services.py) | Composition root / DI — كل الحلقات تمر من هنا |
| [backend/autopilot_api.py](backend/autopilot_api.py) | REST للمراحل 3–10 (GCS، sim، mission، nav…) |
| [autopilot/](autopilot/) | Sensors → Estimators → Dynamics → Controllers → Mission → Nav → Env → Telemetry → Analysis |
| [webots/](webots/) | عالم Mavic + controller + `runtime/*.json` |
| [frontend/](frontend/) | واجهات المشغّل (`gcs.html`, `login.html`, …) |
| [database/lqg_lab.db](database/lqg_lab.db) | SQLite للتجارب والإعدادات والمستخدمين |

---

## 2) تسلسل الإقلاع (Startup)

### المسار الموصى به: Desktop GCS

1. تشغيل [start_gcs.bat](start_gcs.bat)
2. تعطيل الـ proxy على localhost (`NO_PROXY`, تفريغ `HTTP_PROXY`، `QTWEBENGINE_CHROMIUM_FLAGS=--proxy-server=direct://`)
3. استدعاء [desktop/start_gcs.bat](desktop/start_gcs.bat) → [desktop/gcs_launcher.py](desktop/gcs_launcher.py)
4. اختيار Python من `.venv\Scripts\python.exe` إن وُجد
5. فحص المنفذ `127.0.0.1:8000`:
   - إن وُجدت API غير v3 → قتل المستمع على المنفذ
   - إن المنفذ مغلق → تشغيل `uvicorn main:app --host 127.0.0.1 --port 8000` من مجلد `backend/` (سجل: `downloads/backend_launch.log`)
6. عند `on_startup` في [backend/main.py](backend/main.py):
   - `init_db()` → SQLite
   - ربط callbacks: `bridge.on_telemetry` → `services.apply_webots_telemetry`
   - `bridge.on_controller_hello` → دفع إعدادات البيئة إلى Webots
   - `bridge.ensure_server()` → الاستماع دائمًا على **TCP :9001**
7. نافذة Qt تفتح `/login.html` → بعد الدخول تنتقل إلى GCS والصفحات الأخرى

### مسار بديل: سيرفر فقط

[start_server.bat](start_server.bat) → uvicorn على :8000 → فتح المتصفح على login.

الحساب الافتراضي (من السكربت): **researcher / admin**.

---

## 3) مسار المشغّل بعد الدخول

```mermaid
sequenceDiagram
  participant Op as Operator
  participant GCS as GCS_UI
  participant API as FastAPI
  participant Svc as AutopilotServices
  participant Phys as SoftOrWebots

  Op->>GCS: login
  GCS->>API: POST /api/auth/login
  Op->>GCS: اختيار Soft أو Webots ثم Start
  alt Soft-Sim
    GCS->>API: POST /api/sim/start
    API->>Svc: start_soft_sim
    Svc->>Phys: soft thread step_once loop
  else Webots 3D
    GCS->>API: POST /api/webots/start
    API->>Svc: stop_soft_sim physics_source=webots
    API->>Phys: launch Webots + set_reference
  end
  loop HUD refresh
    GCS->>API: GET /api/gcs/snapshot
    API->>Svc: gcs_snapshot
  end
  Op->>GCS: goto / mission / RTL / env
  GCS->>API: /api/goto أو missions أو environment
```

صفحات GCS الرئيسية (بعد Backend):

- `/gcs.html` — محطة التحكم
- `/sensors.html`, `/estimation.html`, `/mission.html`, `/environment.html`, `/analysis.html`
- `/simulation.html`, `/controller.html` — مختبر LQG الرقمي (batch)

---

## 4) حلقة Soft-Sim (التحكم LQG في Python)

**تشغيل:** `POST /api/sim/start` → `AutopilotServices.start_soft_sim` → خيط `_soft_loop` يستدعي `step_once` باستمرار.

ترتيب خطوة واحدة داخل `step_once` في [backend/autopilot_services.py](backend/autopilot_services.py):

1. تحديث المرجع `x_ref` من Mission / Navigation (carrot-limited)
2. اختيار حالة التغذية الراجعة: غالبًا `x_true`، مع مزج جزئي بـ `x_hat` إن كان التقدير موثوقًا
3. `u = controllers.compute(x_fb, x_ref)` — الافتراضي **LQG** عبر `ControllerManager`
4. تطبيق رياح البيئة → `dynamics.step(x_true, u, dt)`
5. حماية عددية (NaN، حدود موضع/سرعة/اتجاه، الأرض)
6. `ingest_telemetry` → Sensors → Fusion → KF/EKF/UKF → تحديث `x_hat`
7. تسجيل إطار في `TelemetryRecorder` + تاريخ قصير للـ HUD

**متجه الحالة (12):** `[x, y, z, vx, vy, vz, φ, θ, ψ, p, q, r]`  
**التحكم (4):** `[thrust, roll, pitch, yaw]`

---

## 5) حلقة Webots 3D (فيزياء منفصلة + PID داخل Webots)

**تشغيل:** `POST /api/webots/start` في [backend/main.py](backend/main.py):

1. إيقاف Soft-Sim فورًا (`stop_soft_sim`) — المصدران متنافيان
2. `physics_source = "webots"`
3. قراءة home المنطقة من `environment.current_zone()`
4. `bridge.start(...)` يطلق Webots على [webots/worlds/lqg_mavic_lab.wbt](webots/worlds/lqg_mavic_lab.wbt)
5. دفع البيئة + أمر `set_reference` (هدف الإقلاع فوق home)

**قناتان للربط مع الـ controller:**

- TCP JSON lines على `127.0.0.1:9001`
- File bus تحت [webots/runtime/](webots/runtime/): `flight_command.json`, `camera_command.json`, `env_command.json`, `controller_status.json`, `bridge_ready.json`

داخل [webots/controllers/lqg_quad_controller/lqg_quad_controller.py](webots/controllers/lqg_quad_controller/lqg_quad_controller.py): قراءة GPS/IMU → **PID/ملاحة** (ليس LQG Python) → محركات → إرسال telemetry (+ كاميرا JPEG).  
Backend يستقبلها عبر `apply_webots_telemetry` ويغذي sensors/estimators للواجهة فقط.

**ملاحظة جوهرية:** LQG في Python هو متحكم مختبر Soft-Sim / batch؛ طيران Webots يتحكم فيه PID داخل عملية Webots، بينما GCS تعرض الحالة المدمجة.

---

## 6) تدفق الأوامر من المشغّل

| فعل المشغّل | API النموذجي | الأثر |
|---|---|---|
| بدء Soft-Sim | `POST /api/sim/start` | خيط LQG + dynamics رقمي |
| بدء Webots | `POST /api/webots/start` | إيقاف soft + إطلاق 3D |
| Click-to-fly | `POST /api/goto` | مسار soft أو أمر Webots `goto` (بدون خلط) |
| مهمة waypoints | `/api/missions/*` | تحديث `x_ref` عبر MissionManager |
| RTL | `POST /api/rtl` | العودة للـ home |
| Emergency stop | `POST /api/emergency_stop` | تصفير التحكم / إيقاف آمن |
| بيئة (رياح…) | `POST /api/environment` | Soft wind + دفع لـ Webots |
| كاميرا | `POST /api/webots/camera` + MJPEG `/api/webots/stream` | أوامر + بث |
| تصدير قياس | `/api/telemetry/export/*` | إلى `telemetry_logs/` |
| تحليل | `/api/analysis/*` | تقارير مقارنة |

---

## 7) مسار مختبر LQG دون حلقات الزمن الحقيقي

من صفحات `controller.html` / `simulation.html`:

1. `POST /api/drone/matrices` — بناء نموذج الحالة الخطية [backend/drone_model.py](backend/drone_model.py)
2. `POST /api/lqg/compute` — حساب مكاسب LQR `K` ومراقب Kalman `L` في [backend/lqg_controller.py](backend/lqg_controller.py)
3. `POST /api/simulation/run` — محاكاة batch أوفلاين (تكامل A,B + ضوضاء + قياس + Kalman) مع خيار حفظ في DB

هذا المسار مستقل عن Webots؛ يمكنه أيضًا تغذية طبقة الحساسات دوريًا عبر نفس `AutopilotServices`.

---

## 8) طبقات Autopilot (Phases 3–10) كما تُركَّب في DI

الترتيب المنطقي داخل [backend/autopilot_services.py](backend/autopilot_services.py):

```text
Mission / Navigation  →  x_ref
Controllers (LQG/PID/…) →  u
Environment wind       →  Dynamics.step → x_true
Sensors + Fusion       →  Estimators → x_hat
TelemetryRecorder      →  GCS snapshot / export / analysis
```

- Soft-Sim: كل السلسلة تعمل داخل Python
- Webots: Dynamics/Control الحقيقيان داخل Webots؛ Python يستهلك telemetry ويعرض التقديرات

---

## 9) الإيقاف والحفظ

- Soft: `POST /api/sim/stop` → إيقاف الخيط والتليمتري
- Webots: `POST /api/webots/stop` → إيقاف/حفظ التجربة في DB حسب مسار الواجهة
- التجارب والنتائج: جداول SQLite عبر [backend/db.py](backend/db.py)
- سجلات التشغيل التشخيصية: `downloads/backend_launch.log`, `downloads/webots_launch.log`

---

## خلاصة قاعدة التشغيل

1. المشغّل يدخل دائمًا من GCS (سطح مكتب أو متصفح)، وليس من واجهة Webots.
2. مصدر فيزياء واحد فقط في اللحظة: `soft` أو `webots`.
3. كل منطق Autopilot يمر عبر singleton في `autopilot_services.py`.
4. LQG Python = Soft-Sim + مختبر batch؛ Webots = فيزياء 3D + PID داخلي + جسر :9001/ملفات.

---

## تشغيل سريع

```bat
start_gcs.bat
```

أو Backend فقط:

```bat
start_server.bat
```

ثم افتح: http://127.0.0.1:8000/login.html
