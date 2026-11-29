# مخططات النظام الاحترافية (UML / ER / Workflow)  
# Professional System Diagrams — Autopilot LQG Lab

**المشروع:** تطوير البرمجيات المستخدمة في أنظمة الطيار الآلي لطائرة تصوير رباعية باستخدام LQG  
**الغرض:** مرجع رسومي عالي الدقة للفصل الثالث (التحليل) والرابع (التصميم)، قابل للتصدير إلى Word/PowerPoint عبر عارض Mermaid.

> **ملاحظة عرض.** جميع المخططات مكتوبة بصيغة **Mermaid**. تُعرض مباشرة في GitHub / VS Code / Cursor، ويمكن تصديرها كصور PNG/SVG عبر [Mermaid Live Editor](https://mermaid.live).

---

## فهرس المخططات

| الرمز | المخطط | القسم |
|------|--------|-------|
| Fig-UC | Use Case Diagram | §1 |
| Fig-ACT | Activity Diagrams | §2 |
| Fig-SEQ | Sequence Diagrams | §3 |
| Fig-CLS | Class Diagram | §4 |
| Fig-CMP | Component Diagram | §5 |
| Fig-DEP | Deployment Diagram | §6 |
| Fig-ER | Entity–Relationship Diagram | §7 |
| Fig-WF | Workflow الشامل للمشروع | §8 |

---

## 1) مخطط حالات الاستخدام  
### Use Case Diagram — Fig-UC

### 1.1 المخطط الإجمالي (النظام كامل)

```mermaid
flowchart TB
  %% ===== Actors =====
  Researcher((الباحث<br/>Researcher))
  Admin((المدير<br/>Admin))
  SoftSim[[محرك Soft-Sim<br/>«system»]]
  WebotsExt[[Webots + Extern Controller<br/>«external system»]]
  DB[(قاعدة البيانات<br/>SQLite)]

  subgraph SYS["نظام Autopilot LQG Laboratory"]
    direction TB

    subgraph AUTH["حزمة المصادقة"]
      UC01([UC01 تسجيل الدخول])
      UC11([UC11 إدارة المستخدمين])
    end

    subgraph MODEL["حزمة النماذج والتحكم"]
      UC02([UC02 إدارة نماذج الطائرة])
      UC03([UC03 ضبط وحساب LQG])
      UC12([UC12 اختيار المقدر KF/EKF/UKF])
      UC13([UC13 مقارنة المتحكمات])
    end

    subgraph SIM["حزمة المحاكاة"]
      UC04([UC04 محاكاة دفعية Batch])
      UC05([UC05 تشغيل Soft-Sim])
      UC06([UC06 تشغيل Webots 3D])
      UC14([UC14 إيقاف/إعادة اتصال المحاكاة])
    end

    subgraph OPS["حزمة التشغيل والملاحة"]
      UC07([UC07 goto من الخريطة])
      UC08([UC08 إدارة مهمة Waypoints])
      UC09([UC09 تغيير التضاريس/البيئة])
      UC15([UC15 اختيار كاميرا/جيمبال])
      UC16([UC16 مراقبة تيليمتری GCS])
    end

    subgraph ANAL["حزمة التحليل"]
      UC10([UC10 عرض تحليل وتقرير])
      UC17([UC17 مقارنة تجارب])
      UC18([UC18 عرض الحساسات والتقدير])
    end
  end

  %% ===== Researcher associations =====
  Researcher --> UC01
  Researcher --> UC02
  Researcher --> UC03
  Researcher --> UC04
  Researcher --> UC05
  Researcher --> UC06
  Researcher --> UC07
  Researcher --> UC08
  Researcher --> UC09
  Researcher --> UC10
  Researcher --> UC12
  Researcher --> UC13
  Researcher --> UC14
  Researcher --> UC15
  Researcher --> UC16
  Researcher --> UC17
  Researcher --> UC18

  %% ===== Admin =====
  Admin --> UC01
  Admin --> UC11

  %% ===== Include / Extend (logical) =====
  UC04 -.->|«include»| UC03
  UC05 -.->|«include»| UC03
  UC07 -.->|«include»| UC16
  UC09 -.->|«extend»| UC06
  UC15 -.->|«extend»| UC06
  UC10 -.->|«include»| UC04

  %% ===== External systems =====
  UC05 --> SoftSim
  UC06 --> WebotsExt
  UC04 --> DB
  UC10 --> DB
  UC01 --> DB
  UC11 --> DB
```

### 1.2 حدود النظام والصلاحيات

| الفاعل | النوع | الصلاحيات الرئيسة |
|--------|-------|-------------------|
| Researcher | بشري أساسي | كل العمليات التعليمية/التجريبية ما عدا إدارة المستخدمين |
| Admin | بشري | تسجيل الدخول + إدارة المستخدمين/الأدوار |
| Soft-Sim | نظام داخلي | تكامل ديناميكي + LQG في Python |
| Webots | نظام خارجي | فيزياء 3D + كاميرات + متحكّم extern |
| Database | نظام داخلي | تخزين المستخدمين/النماذج/التجارب/التقارير |

### 1.3 جدول حالات الاستخدام المختصر

| ID | الاسم | فاعل رئيس | متطلبات |
|----|-------|-----------|----------|
| UC01 | تسجيل الدخول | Researcher/Admin | FR-10 |
| UC02 | إدارة نماذج الطائرة | Researcher | FR-1 |
| UC03 | ضبط وحساب LQG | Researcher | FR-2 |
| UC04 | محاكاة دفعية | Researcher | FR-3 |
| UC05 | Soft-Sim | Researcher | FR-3.7, FR-5 |
| UC06 | Webots 3D | Researcher | FR-6 |
| UC07 | goto من الخريطة | Researcher | FR-7 |
| UC08 | مهمة Waypoints | Researcher | FR-7 |
| UC09 | تغيير التضاريس | Researcher | FR-8 |
| UC10 | تحليل وتقرير | Researcher | FR-4 |
| UC11 | إدارة مستخدمين | Admin | FR-10 |
| UC12 | اختيار المقدر | Researcher | FR-9 |
| UC13 | مقارنة متحكمات | Researcher | FR-2, FR-4 |
| UC14 | إيقاف/إعادة اتصال | Researcher | FR-5, FR-6 |
| UC15 | كاميرا/جيمبال | Researcher | FR-6 |
| UC16 | تيليمتری GCS | Researcher | FR-5 |
| UC17 | مقارنة تجارب | Researcher | FR-4 |
| UC18 | حساسات وتقدير | Researcher | FR-9 |

---

## 2) مخططات النشاط  
### Activity Diagrams — Fig-ACT

### 2.1 نشاط شامل: دورة تجربة تعليمية كاملة

```mermaid
flowchart TD
  Start([بداية الجلسة]) --> OpenUI[فتح الواجهة / GCS]
  OpenUI --> Login{تسجيل الدخول؟}
  Login -->|فشل| LoginErr[عرض خطأ مصادقة]
  LoginErr --> Login
  Login -->|نجاح| Home[لوحة التحكم Dashboard]

  Home --> Prep[تحضير التجربة]
  Prep --> SelModel[اختيار/إنشاء AircraftVersion]
  SelModel --> Tune[ضبط Q,R,W,V]
  Tune --> Comp[POST /api/lqg/compute]
  Comp --> GainsOK{CARE ناجح؟}
  GainsOK -->|لا| Tune
  GainsOK -->|نعم| SaveSet[حفظ ControllerSetting]
  SaveSet --> Engine{اختيار مصدر الفيزياء}

  Engine -->|Batch| Batch[محاكاة دفعية T,dt,xref]
  Engine -->|Soft-Sim| Soft[تشغيل Soft-Sim]
  Engine -->|Webots| WStart[إيقاف Soft-Sim ثم تشغيل Webots]

  Batch --> Store[حفظ Experiment + Results + Metrics]
  Soft --> OpsLoop
  WStart --> WaitLive{متحكّم متصل + إطار كاميرا؟}
  WaitLive -->|لا| Diag[تشخيص bridge/controller]
  Diag --> WaitLive
  WaitLive -->|نعم| OpsLoop[حلقة تشغيل GCS]

  OpsLoop --> Action{إجراء المستخدم}
  Action -->|goto| Goto[قص الهدف داخل Geofence]
  Action -->|مهمة| Mission[تخطيط Waypoints]
  Action -->|تضاريس| Terrain[تحديث Zone + teleport إن Webots]
  Action -->|كاميرا| Cam[set_camera / gimbal]
  Action -->|تحليل| Analyze
  Goto --> OpsLoop
  Mission --> OpsLoop
  Terrain --> OpsLoop
  Cam --> OpsLoop

  Store --> Analyze[رسوم بيانية + مؤشرات أداء]
  Analyze --> Report[توليد/عرض تقرير]
  Report --> More{تجربة أخرى؟}
  More -->|نعم| Prep
  More -->|لا| Logout[إنهاء الجلسة]
  Logout --> End([نهاية])
```

### 2.2 نشاط: سلامة مصدر الفيزياء (BR-1)

```mermaid
flowchart TD
  A([طلب تشغيل/goto]) --> B{physics_source الحالي؟}
  B -->|soft| C[مسار Soft-Sim LQG]
  B -->|webots| D{Webots live؟}
  D -->|نعم| E[إرسال أمر عبر Bridge/ملف flight_command]
  D -->|لا| F[رفض أو بدء Webots أولاً]
  C --> G[تحديث تيليمتری من الديناميكا الداخلية]
  E --> H[تحديث تيليمتری من Webots فقط]
  G --> I([عرض GCS snapshot])
  H --> I
  F --> I
```

### 2.3 نشاط: حساب مكاسب LQG

```mermaid
flowchart TD
  S([طلب حساب LQG]) --> V1[التحقق من أبعاد Q,R,W,V]
  V1 --> Ok1{أبعاد صحيحة؟}
  Ok1 -->|لا| E1[HTTP 400 + رسالة عربية]
  E1 --> End1([فشل])
  Ok1 -->|نعم| Build[بناء A,B,C,D من m,Ixx,Iyy,Izz,g]
  Build --> CARE1[حل CARE للمتحكم → K]
  CARE1 --> CARE2[حل CARE للمراقب → L]
  CARE2 --> Ok2{حلول مستقرة رقمياً؟}
  Ok2 -->|لا| E2[خطأ حسابي واضح]
  E2 --> End1
  Ok2 -->|نعم| Ret[إرجاع K,L + أبعاد]
  Ret --> End2([نجاح])
```

### 2.4 نشاط: تغيير التضاريس مع Webots

```mermaid
flowchart TD
  T0([اختيار تضاريس flat/hilly/urban/desert]) --> T1[تحديث EnvironmentState]
  T1 --> T2[تحديث Geofence + Zone Home]
  T2 --> T3[مرجع ارتفاع آمن ≥ 3m]
  T3 --> T4{مصدر الفيزياء Webots؟}
  T4 -->|لا| T5[تحديث خريطة Soft-Sim فقط بدون تزوير قفزة وهمية إن كان Webots لاحقاً]
  T4 -->|نعم| T6[كتابة flight_command: terrain + teleport + seq++]
  T6 --> T7[المتحكّم يقرأ seq ويطبّق الإزاحة]
  T7 --> T8[تيليمتری جديدة قرب Home]
  T5 --> T9([انتهاء])
  T8 --> T9
```

---

## 3) مخططات التسلسل  
### Sequence Diagrams — Fig-SEQ

### 3.1 تسلسل: تسجيل الدخول وإحضار لوحة التحكم

```mermaid
sequenceDiagram
  autonumber
  actor U as Researcher
  participant UI as Frontend login.html
  participant API as FastAPI main.py
  participant DB as SQLite lqg_lab.db

  U->>UI: إدخال username/password
  UI->>API: POST /api/auth/login
  API->>DB: SELECT user + role + verify hash
  alt بيانات صحيحة
    DB-->>API: User row
    API-->>UI: {ok, role, full_name}
    UI->>API: GET /api/dashboard/stats
    API->>DB: counts models/experiments
    DB-->>API: stats
    API-->>UI: إحصاءات اللوحة
  else فشل
    API-->>UI: 401 Unauthorized
    UI-->>U: رسالة خطأ
  end
```

### 3.2 تسلسل: حساب LQG + محاكاة دفعية + حفظ

```mermaid
sequenceDiagram
  autonumber
  actor U as Researcher
  participant UI as controller/simulation UI
  participant API as FastAPI
  participant DM as QuadcopterModel
  participant LQG as LQGController
  participant DB as Database

  U->>UI: m,I,Q,R,W,V + T,dt,x_ref
  UI->>API: POST /api/lqg/compute
  API->>DM: build A,B,C,D
  DM-->>API: matrices
  API->>LQG: design(Q,R,W,V)
  LQG-->>API: K, L
  API-->>UI: gains preview

  U->>UI: تشغيل المحاكاة
  UI->>API: POST /api/simulation/run
  loop لكل خطوة dt حتى T
    API->>LQG: Kalman predict/update → x̂
    API->>LQG: u = -K(x̂ - x_ref)
    API->>DM: integrate ẋ = Ax+Bu + w
    Note over API: y = Cx + v
  end
  API->>API: compute PerformanceMetrics
  API->>DB: INSERT Experiment + Results + Metrics
  DB-->>API: ExperimentID
  API-->>UI: time series + metrics + id
  UI-->>U: رسوم وتحليل
```

### 3.3 تسلسل: GCS Soft-Sim + goto

```mermaid
sequenceDiagram
  autonumber
  actor U as Researcher
  participant GCS as gcs.html / Desktop GCS
  participant API as autopilot_api
  participant Svc as AutopilotServices
  participant Dyn as FlightDynamics
  participant Nav as NavigationStack
  participant Ctrl as ControllerManager

  U->>GCS: Start Soft-Sim
  GCS->>API: POST /api/sim/start
  API->>Svc: start_soft_sim()
  Svc->>Dyn: reset + hover init
  Svc-->>API: running=true, physics_source=soft

  loop دورة المحاكاة
    Svc->>Dyn: step(dt)
    Svc->>Ctrl: compute u from estimate
    Dyn-->>Svc: state
    GCS->>API: GET /api/gcs/snapshot
    API-->>GCS: pose, mission, env, logs
  end

  U->>GCS: نقر خريطة → هدف (x,y,z)
  GCS->>API: POST /api/mission/goto
  API->>Nav: clamp to Geofence
  API->>Svc: set goto waypoint mission
  Svc-->>GCS: progress updates via snapshot
```

### 3.4 تسلسل: Webots كمصدر فيزياء + كاميرا + تضاريس

```mermaid
sequenceDiagram
  autonumber
  actor U as Researcher
  participant GCS as GCS / simulation.html
  participant API as FastAPI
  participant BR as WebotsBridge
  participant WB as Webots App
  participant EC as lqg_quad_controller.py
  participant FS as runtime files<br/>flight_command.json / latest.jpg

  U->>GCS: اختيار Webots 3D + Start
  GCS->>API: POST /api/webots/start
  API->>API: stop Soft-Sim (BR-1)
  API->>BR: launch Webots world + extern controller
  BR->>WB: start process (world .wbt)
  BR->>EC: spawn Python extern controller
  EC->>BR: TCP :9001 hello / telemetry
  EC->>FS: write latest.jpg periodically

  loop أثناء التشغيل
    EC-->>BR: telemetry JSON
    BR-->>API: on_telemetry / cache frame
    GCS->>API: GET /api/gcs/snapshot
    GCS->>API: GET /api/webots/frame.jpg
    API-->>GCS: state + JPEG
  end

  U->>GCS: كاميرا down
  GCS->>API: POST /api/webots/camera
  API->>BR: set_camera command
  BR->>FS: flight_command seq++
  EC->>FS: poll seq → apply gimbal/camera

  U->>GCS: تضاريس urban
  GCS->>API: POST /api/environment
  API->>BR: terrain+teleport+home
  BR->>FS: command seq++
  EC->>FS: teleport to zone home
  EC-->>BR: new pose near home
```

### 3.5 تسلسل: مقارنة متحكمات / تجارب

```mermaid
sequenceDiagram
  autonumber
  actor U as Researcher
  participant UI as compare.html
  participant API as FastAPI / autopilot_api
  participant Svc as AutopilotServices
  participant DB as Database

  U->>UI: اختيار تجربتين أو متحكمين
  UI->>API: POST /api/experiments/compare
  API->>DB: load Experiment A/B results
  DB-->>API: series + metrics
  API-->>UI: overlay data
  opt مقارنة متحكمات حية
    UI->>API: POST /api/controllers/compare
    API->>Svc: run scenarios PID/LQR/LQG
    Svc-->>API: metrics table
    API-->>UI: جدول مقارنة
  end
```

---

## 4) مخطط الأصناف  
### Class Diagram — Fig-CLS

### 4.1 نموذج المجال التحليلي + نواة الطيار الآلي

```mermaid
classDiagram
  direction TB

  class User {
    +int userId
    +string userName
    +string passwordHash
    +string fullName
    +string email
    +login() bool
  }
  class Role {
    +int roleId
    +string roleName
    +string description
  }

  class AircraftModel {
    +int modelId
    +string modelName
    +string description
  }
  class AircraftVersion {
    +int versionId
    +float mass
    +float ixx
    +float iyy
    +float izz
    +float length
    +float width
    +float height
    +buildStateSpace() A,B,C,D
  }

  class QuadcopterModel {
    +ndarray A
    +ndarray B
    +ndarray C
    +ndarray D
    +fromParams(m,I,g)
    +step(x,u,dt) x
  }

  class LQGControllerSetting {
    +int settingId
    +string settingName
    +diag Q,R,W,V
  }
  class LQGController {
    +ndarray K
    +ndarray L
    +computeGains(A,B,Q,R,W,V)
    +estimateStep(y,u,dt) xHat
    +control(xHat,xRef) u
  }
  class Gains {
    +ndarray K
    +ndarray L
  }

  class SimulationExperiment {
    +int experimentId
    +float T
    +float dt
    +ndarray xRef
    +datetime date
    +run()
  }
  class SimulationResult {
    +float time
    +ndarray xTrue
    +ndarray xHat
    +ndarray u
    +ndarray error
  }
  class PerformanceMetrics {
    +float stability
    +float responseTime
    +float errorPercentage
    +float noiseEffect
  }
  class Report {
    +int reportId
    +string reportType
    +string filePath
  }
  class Disturbance {
    +string type
    +float magnitude
    +float start
    +float end
  }

  class AutopilotServices {
    +string physicsSource
    +startSoftSim()
    +stopSoftSim()
    +goto(x,y,z,yaw)
    +setEnvironment(...)
    +snapshot() dict
  }
  class FlightDynamics {
    +DynamicsMode mode
    +DynamicsParams params
    +step(u,dt) DynamicsSnapshot
    +reset()
  }
  class ControllerManager {
    +ControllerKind active
    +select(kind)
    +compute(est,ref) u
  }
  class ControllerBase {
    <<abstract>>
    +compute(xHat,xRef)* u
  }
  class LqgAdapter
  class LqrAdapter
  class PidHoverController
  class WaypointController

  class EstimatorManager {
    +EstimatorKind active
    +select(kind)
    +update(y,u,dt) Estimate
  }
  class EstimatorBase {
    <<abstract>>
    +predict()*
    +update()*
  }
  class ClassicalKalmanFilter
  class ExtendedKalmanFilter
  class UnscentedKalmanFilter
  class SensorFusion

  class SensorManager {
    +list sensors
    +toggle(name,on)
    +calibrate(name)
    +snapshot()
  }
  class SensorBase {
    <<abstract>>
    +read(truth)* SensorData
  }

  class MissionPlanner {
    +Mission active
    +create(waypoints)
    +start()
    +pause()
    +abort()
  }
  class Mission {
    +MissionStatus status
    +float progress
  }
  class Waypoint {
    +float x
    +float y
    +float z
    +float yaw
  }
  class NavigationStack {
    +Geofence fence
    +plan(start,goal) Trajectory
    +clamp(pose)
  }
  class Geofence {
    +bounds
    +contains(x,y) bool
  }
  class EnvironmentManager {
    +EnvironmentState state
    +setTerrain(zone)
    +setWind(...)
  }
  class TerrainZone {
    +string name
    +home Pose3D
    +bounds
  }
  class WebotsBridge {
    +start()
    +stop()
    +sendCommand(cmd)
    +latestFrame() bytes
    +telemetry() dict
  }
  class AnalysisEngine {
    +buildReport(experiment) AnalysisReport
  }
  class TelemetryRecorder {
    +record(frame)
    +export()
  }

  Role "1" --> "*" User : assigns
  User "1" --> "*" SimulationExperiment : runs
  AircraftModel "1" --> "*" AircraftVersion : versions
  AircraftVersion --> QuadcopterModel : materializes
  AircraftVersion --> SimulationExperiment
  LQGControllerSetting --> Gains
  LQGControllerSetting --> LQGController
  LQGControllerSetting --> SimulationExperiment
  SimulationExperiment "1" --> "*" SimulationResult
  SimulationExperiment "1" --> "*" PerformanceMetrics
  SimulationExperiment "1" --> "*" Disturbance
  SimulationExperiment "1" --> "*" Report

  AutopilotServices --> FlightDynamics
  AutopilotServices --> ControllerManager
  AutopilotServices --> EstimatorManager
  AutopilotServices --> SensorManager
  AutopilotServices --> MissionPlanner
  AutopilotServices --> NavigationStack
  AutopilotServices --> EnvironmentManager
  AutopilotServices --> WebotsBridge
  AutopilotServices --> TelemetryRecorder
  AutopilotServices --> AnalysisEngine

  ControllerManager --> ControllerBase
  ControllerBase <|-- LqgAdapter
  ControllerBase <|-- LqrAdapter
  ControllerBase <|-- PidHoverController
  ControllerBase <|-- WaypointController
  LqgAdapter --> LQGController

  EstimatorManager --> EstimatorBase
  EstimatorBase <|-- ClassicalKalmanFilter
  EstimatorBase <|-- ExtendedKalmanFilter
  EstimatorBase <|-- UnscentedKalmanFilter
  EstimatorManager --> SensorFusion
  SensorManager --> SensorBase

  MissionPlanner "1" --> "0..1" Mission
  Mission "1" --> "*" Waypoint
  NavigationStack --> Geofence
  EnvironmentManager --> TerrainZone
  EnvironmentManager --> EnvironmentState
```

### 4.2 ملاحظات تصميم الأصناف

| مبدأ | التطبيق في المشروع |
|------|---------------------|
| Separation of Concerns | UI ↔ API ↔ Services ↔ Core scientific modules |
| Strategy | ControllerBase / EstimatorBase قابلان للاستبدال |
| Facade | `AutopilotServices` واجهة موحّدة لـ GCS |
| Adapter | `LqgAdapter` يربط نواة CARE بالمدير |
| Single Physics Source | `physicsSource ∈ {soft, webots}` |

---

## 5) مخطط المكوّنات  
### Component Diagram — Fig-CMP

```mermaid
flowchart TB
  subgraph Presentation["طبقة العرض Presentation"]
    WEB["«component» Web Frontend<br/>HTML/JS/CSS<br/>login, models, controller,<br/>simulation, gcs, analysis,..."]
    DESK["«component» Desktop GCS Launcher<br/>desktop/gcs_launcher.py<br/>Qt WebEngine"]
  end

  subgraph Application["طبقة التطبيق Application / API"]
    MAIN["«component» FastAPI App<br/>backend/main.py<br/>Auth, LQG, Simulation, Webots HTTP"]
    APAPI["«component» Autopilot Router<br/>backend/autopilot_api.py<br/>GCS, Mission, Env, Sensors"]
  end

  subgraph Domain["طبقة المجال Domain Services"]
    SVC["«component» AutopilotServices<br/>backend/autopilot_services.py"]
    BR["«component» WebotsBridge<br/>backend/webots_bridge.py<br/>TCP:9001 + file bus"]
    DBMOD["«component» DB Access<br/>backend/db.py"]
  end

  subgraph Scientific["النواة العلمية Scientific Core"]
    DM["«component» QuadcopterModel<br/>backend/drone_model.py"]
    LQG["«component» LQGController<br/>backend/lqg_controller.py"]
    DYN["«component» FlightDynamics<br/>autopilot/dynamics"]
    EST["«component» Estimators<br/>KF/EKF/UKF"]
    CTRL["«component» Controllers<br/>LQG/LQR/PID/..."]
    NAV["«component» Navigation + Mission"]
    SEN["«component» Sensors + Fusion"]
    ENV["«component» Environment + Zones"]
    AN["«component» Analysis + Telemetry"]
  end

  subgraph External["عناصر خارجية External"]
    SQLITE[("«database» SQLite<br/>database/lqg_lab.db")]
    WEBOTS["«executable» Webots R2023+/R2025<br/>lqg_mavic_lab.wbt"]
    ECC["«component» Extern Controller<br/>lqg_quad_controller.py"]
    RT["«artifact» runtime/<br/>flight_command.json<br/>latest.jpg<br/>controller_boot.log"]
  end

  WEB -->|HTTP REST JSON| MAIN
  WEB -->|HTTP REST JSON| APAPI
  DESK -->|HTTP REST JSON| MAIN
  DESK -->|HTTP REST JSON| APAPI

  MAIN --> SVC
  MAIN --> BR
  MAIN --> DBMOD
  MAIN --> DM
  MAIN --> LQG
  APAPI --> SVC

  SVC --> DYN
  SVC --> EST
  SVC --> CTRL
  SVC --> NAV
  SVC --> SEN
  SVC --> ENV
  SVC --> AN
  SVC --> DM
  SVC --> LQG
  SVC --> BR
  SVC --> DBMOD

  DBMOD --> SQLITE
  BR -->|launch/process| WEBOTS
  BR -->|TCP 9001| ECC
  BR <-->|file poll seq| RT
  ECC --> WEBOTS
  ECC <--> RT
```

### 5.1 واجهات المكوّنات (Interfaces)

| المكوّن | يوفّر | يعتمد على |
|---------|-------|-----------|
| FastAPI App | `/api/auth`, `/api/lqg`, `/api/simulation`, `/api/webots/*` | DB, Model, LQG, Bridge |
| Autopilot Router | `/api/gcs/*`, `/api/sim/*`, `/api/mission/*`, `/api/environment` | AutopilotServices |
| WebotsBridge | telemetry, frames, commands | Webots process, runtime files, TCP |
| AutopilotServices | snapshot موحّد لـ GCS | كل وحدات autopilot/* |
| LQGController | K, L, estimate, control | python-control / CARE |
| Extern Controller | تطبيق أوامر الطيران/الكاميرا/التضاريس | Webots API |

---

## 6) مخطط النشر  
### Deployment Diagram — Fig-DEP

```mermaid
flowchart TB
  subgraph Host["جهاز المختبر المحلي — Windows 10/11"]
    direction TB

    subgraph BrowserNode["«device» مستعرض / Qt WebEngine"]
      UI["«artifact» frontend/*.html"]
    end

    subgraph AppNode["«execution environment» Python venv (.venv)"]
      UVICORN["«artifact» Uvicorn ASGI<br/>127.0.0.1:8000"]
      BE["«artifact» backend/*.py + autopilot/*"]
      UVICORN --> BE
    end

    subgraph DataNode["«device» تخزين محلي"]
      DBFILE["«artifact» database/lqg_lab.db"]
      RUNTIME["«artifact» webots/runtime/*"]
      LOGS["«artifact» controller_boot.log / bridge logs"]
    end

    subgraph SimNode["«execution environment» Webots"]
      WPROC["«process» Webots World<br/>lqg_mavic_lab.wbt"]
      ECPROC["«process» Extern Controller<br/>Python controller"]
      WPROC --- ECPROC
    end

    subgraph Optional["«device» Desktop Shell اختياري"]
      GCSLAUNCH["«artifact» start_gcs.bat / gcs_launcher.py"]
    end
  end

  UI -->|HTTP :8000| UVICORN
  GCSLAUNCH --> UVICORN
  GCSLAUNCH --> UI
  BE --> DBFILE
  BE <-->|TCP :9001| ECPROC
  BE <-->|file bus| RUNTIME
  ECPROC --> RUNTIME
  ECPROC --> LOGS
  BE --> LOGS
  BE -->|spawn| WPROC
  BE -->|spawn extern| ECPROC
```

### 6.1 منافذ وملفات التشغيل الحرجة

| العنصر | القيمة الافتراضية | الدور |
|--------|-------------------|------|
| HTTP API | `127.0.0.1:8000` | واجهة REST للواجهة وGCS |
| Webots TCP | `:9001` | تيليمتری/أوامر ثانوية |
| File bus | `webots/runtime/flight_command.json` | أوامر موثوقة (seq) |
| Frame cache | `webots/runtime/latest.jpg` | كاميرا للطرفية |
| DB | `database/lqg_lab.db` | تخزين دائم للتجارب |
| World | `webots/worlds/lqg_mavic_lab.wbt` | 4 مناطق تضاريس |

### 6.2 قيود النشر (Deployment Constraints)

1. مسار Webots والـ venv يجب أن يكونا متسقين (`runtime.ini` / bridge).  
2. لا يُقتل الخادم عند إغلاق نافذة GCS إذا كان Webots يعتمد عليه.  
3. مصدر فيزياء واحد معتمد للقطة GCS في أي لحظة.  
4. على Windows يُفضَّل تتبّع أوامر الملف بـ `seq` لا بـ `mtime` فقط.

---

## 7) مخطط الكيان–العلاقة  
### ER Diagram — Fig-ER

### 7.1 ERD منطقي كامل مع السمات

```mermaid
erDiagram
  Roles ||--o{ Users : "RoleID"
  Users ||--o{ SimulationExperiments : "UserID"
  AircraftModels ||--o{ AircraftVersions : "AircraftModelID"
  AircraftVersions ||--o{ SimulationExperiments : "AircraftVersionID"
  LQGControllerSettings ||--o{ ControllerMatrices : "ControllerSettingID"
  LQGControllerSettings ||--o{ KalmanNoiseParameters : "ControllerSettingID"
  LQGControllerSettings ||--o{ SimulationExperiments : "ControllerSettingID"
  SimulationExperiments ||--o{ Disturbances : "ExperimentID"
  SimulationExperiments ||--o{ SimulationResults : "ExperimentID"
  SimulationExperiments ||--o{ PerformanceMetrics : "ExperimentID"
  SimulationExperiments ||--o{ Reports : "ExperimentID"

  Roles {
    int RoleID PK
    string RoleName
    string Description
  }
  Users {
    int UserID PK
    int RoleID FK
    string UserName UK
    string PasswordHash
    string FullName
    string Email
    datetime CreatedDate
  }
  AircraftModels {
    int AircraftModelID PK
    string ModelName
    string Description
  }
  AircraftVersions {
    int AircraftVersionID PK
    int AircraftModelID FK
    string VersionName
    decimal Mass
    decimal InertiaX
    decimal InertiaY
    decimal InertiaZ
    decimal Length
    decimal Width
    decimal Height
    datetime CreatedDate
  }
  LQGControllerSettings {
    int ControllerSettingID PK
    string SettingName
    string Description
    datetime CreatedDate
  }
  ControllerMatrices {
    int MatrixID PK
    int ControllerSettingID FK
    string MatrixType
    int RowIndex
    int ColumnIndex
    decimal Value
  }
  KalmanNoiseParameters {
    int NoiseParameterID PK
    int ControllerSettingID FK
    string NoiseType
    int RowIndex
    int ColumnIndex
    decimal Value
  }
  SimulationExperiments {
    int ExperimentID PK
    int UserID FK
    int AircraftVersionID FK
    int ControllerSettingID FK
    string ExperimentName
    decimal SimulationTime
    decimal TimeStep
    datetime ExperimentDate
    string Description
  }
  Disturbances {
    int DisturbanceID PK
    int ExperimentID FK
    string DisturbanceType
    decimal Magnitude
    decimal StartTime
    decimal EndTime
    string Description
  }
  SimulationResults {
    bigint ResultID PK
    int ExperimentID FK
    decimal Time
    decimal Altitude
    string Orientation
    string Velocity
    string TrueState
    string EstimatedState
    string ControlSignal
    string Error
    string Response
  }
  PerformanceMetrics {
    int MetricID PK
    int ExperimentID FK
    decimal Stability
    decimal ResponseTime
    decimal ErrorPercentage
    decimal NoiseEffect
  }
  Reports {
    int ReportID PK
    int ExperimentID FK
    string ReportName
    string ReportType
    string FilePath
    datetime GeneratedDate
    string Description
  }
```

### 7.2 كيانات زمن التشغيل (ليست جداول دائمة بالضرورة)

| كيان منطقي | التخزين | ملاحظات |
|------------|---------|---------|
| Mission / Waypoint | ذاكرة خدمات + اختياريًا لاحقًا DB | حالة مهمة GCS |
| EnvironmentState / TerrainZone | ذاكرة + zones.py | flat/hilly/urban/desert |
| TelemetryFrame | ذاكرة / recorder | لقطات حيّة |
| flight_command / latest.jpg | ملفات runtime | حافلة Webots |

### 7.3 قيود التكامل المرجعي

- حذف `AircraftModels` يCascade إلى الإصدارات.  
- حذف تجربة يCascade إلى Results/Metrics/Disturbances/Reports.  
- إعداد المتحكم مستقل منطقيًا ويمكن إعادة استخدامه عبر تجارب متعددة.  
- `SimulationExperiments` هو الكيان المركزي الرابط User ↔ Version ↔ Setting.

---

## 8) مخطط سير العمل الشامل للمشروع  
### End-to-End Project Workflow — Fig-WF

### 8.1 Workflow المعماري الكامل (من المستخدم إلى الفيزياء)

```mermaid
flowchart LR
  subgraph L1["1. تفاعل المستخدم"]
    A1[Login]
    A2[إعداد نموذج]
    A3[ضبط LQG]
    A4[اختيار محرك]
    A5[تشغيل/مهمة/بيئة]
    A6[تحليل وتقرير]
  end

  subgraph L2["2. واجهات"]
    B1[Web UI]
    B2[Desktop GCS]
  end

  subgraph L3["3. خدمات API"]
    C1[Auth API]
    C2[LQG/Simulation API]
    C3[GCS/Mission/Env API]
    C4[Webots API]
  end

  subgraph L4["4. منطق الطيار الآلي"]
    D1[AutopilotServices]
    D2[Dynamics]
    D3[Estimators]
    D4[Controllers]
    D5[Navigation/Mission]
    D6[Sensors/Env]
  end

  subgraph L5["5. نواة علمية"]
    E1[QuadcopterModel A,B,C,D]
    E2[LQG CARE → K,L]
  end

  subgraph L6["6. مصادر الفيزياء"]
    F1[Soft-Sim داخلي]
    F2[Webots Bridge]
    F3[Extern Controller]
  end

  subgraph L7["7. بيانات ومخرجات"]
    G1[(SQLite)]
    G2[Metrics/Charts]
    G3[Reports]
    G4[Camera Frames]
  end

  A1 --> B1
  A2 --> B1
  A3 --> B1
  A4 --> B1
  A4 --> B2
  A5 --> B2
  A6 --> B1

  B1 --> C1
  B1 --> C2
  B1 --> C3
  B2 --> C3
  B2 --> C4

  C1 --> G1
  C2 --> E1
  C2 --> E2
  C2 --> G1
  C3 --> D1
  C4 --> F2

  D1 --> D2
  D1 --> D3
  D1 --> D4
  D1 --> D5
  D1 --> D6
  D2 --> E1
  D4 --> E2
  D1 --> F1
  D1 --> F2
  F2 --> F3
  F3 --> G4
  D1 --> G1
  C2 --> G2
  G1 --> G3
```

### 8.2 Workflow زمني تشغيلي (Swimlanes)

```mermaid
flowchart TB
  subgraph UserLane["مسار الباحث"]
    U1[دخول النظام]
    U2[تهيئة نموذج + LQG]
    U3[اختيار Soft أو Webots]
    U4[أوامر طيران/بيئة/كاميرا]
    U5[قراءة نتائج وحفظ تقرير]
  end

  subgraph ApiLane["مسار الخادم FastAPI"]
    S1[مصادقة]
    S2[compute gains + validate]
    S3[إدارة physics_source]
    S4[توزيع أوامر mission/env]
    S5[persist experiments]
  end

  subgraph SoftLane["مسار Soft-Sim"]
    P1[تكامل ديناميكي]
    P2[تقدير + تحكم LQG]
    P3[تحديث snapshot]
  end

  subgraph WebotsLane["مسار Webots"]
    W1[إطلاق العالم + extern]
    W2[TCP/file bus]
    W3[فيزياء + كاميرا]
    W4[teleport عند التضاريس]
  end

  subgraph DataLane["مسار البيانات"]
    D1[Users/Models/Settings]
    D2[Experiments/Results]
    D3[Reports/Metrics]
  end

  U1 --> S1 --> D1
  U2 --> S2 --> D1
  U3 --> S3
  S3 -->|soft| P1 --> P2 --> P3
  S3 -->|webots| W1 --> W2 --> W3
  U4 --> S4
  S4 -->|soft| P2
  S4 -->|webots| W2
  S4 -->|terrain| W4
  P3 --> U4
  W3 --> U4
  U5 --> S5 --> D2 --> D3 --> U5
```

### 8.3 Workflow علمي للتحكم LQG داخل حلقة المحاكاة

```mermaid
flowchart LR
  XREF[x_ref مرجع] --> ERR[e = x̂ - x_ref]
  ERR --> LQR[u = -K e]
  LQR --> PLANT[النبات: ẋ = Ax + Bu + w]
  PLANT --> X[x حالة حقيقية]
  X --> OUT[y = Cx + v]
  OUT --> KF[Kalman: x̂]
  KF --> ERR
  X --> MET[حساب الخطأ والمؤشرات]
  KF --> MET
  LQR --> MET
  MET --> STORE[(حفظ النتائج)]
```

### 8.4 Workflow قرار المحرك (Soft-Sim vs Webots)

```mermaid
flowchart TD
  Q([طلب تشغيل طيران حي]) --> C1{هل Webots مطلوب؟}
  C1 -->|لا| SOFT[physics_source = soft]
  C1 -->|نعم| STOP[إيقاف Soft-Sim إن كان يعمل]
  STOP --> START[start Webots + extern]
  START --> LIVE{hello/telemetry؟}
  LIVE -->|فشل| RETRY[reconnect / reload world / logs]
  RETRY --> LIVE
  LIVE -->|نجاح| WT[physics_source = webots]
  SOFT --> RUN[حلقات أوامر GCS]
  WT --> RUN
  RUN --> RULE{طلب goto؟}
  RULE -->|soft| GS[تنفيذ في Soft-Sim]
  RULE -->|webots| GW[أمر ملف/TCP دون إعادة Soft-Sim]
  GS --> SNAP[snapshot موحّد]
  GW --> SNAP
```

---

## 9) خريطة تتبّع المخططات ↔ المتطلبات

| المخطط | يغطي أساسًا |
|--------|-------------|
| Use Case | FR-1…FR-10, UI-*, Actors |
| Activity | سيناريوهات S1–S5, BR-1…BR-7 |
| Sequence | عقود API وWebots bridge |
| Class | نموذج المجال + autopilot/* |
| Component | طبقات النظام الفعلية |
| Deployment | منافذ 8000/9001 وملفات runtime |
| ER | schema.sql كاملًا |
| Workflow | دورة حياة التجربة من الدخول حتى التقرير |

---

## 10) إرشادات التصدير للتقرير الورقي

1. افتح كل كتلة Mermaid في [https://mermaid.live](https://mermaid.live).  
2. صدّر **SVG** (مفضّل للطباعة) أو PNG بخلفية بيضاء.  
3. سمِّ الأشكال: `Fig-UC`, `Fig-ACT-1`, `Fig-SEQ-2`, …  
4. أدرجها في الفصل الثالث تحت §3.6–§3.11 أو في ملحق رسومي مستقل.  
5. للحفاظ على وضوح الطباعة: Use Case وClass وER يُفضَّل عرضهم بعرض صفحة كاملة أفقية (Landscape).

---

*نهاية وثيقة المخططات الاحترافية — Autopilot LQG Lab.*
