"""
طبقة قاعدة البيانات وفق مخطط ERD v3:
RBAC (Roles/Permissions/UserRoles) + ملفات المستفيدين + AuditLogs
AircraftModels/Versions + LQG/Kalman + SimulationExperiments
Disturbances + SimulationStates/Results + Metrics + Reports + Comparisons

التخزين المحلي: SQLite في database/lqg_lab.db
"""
from __future__ import annotations

import hashlib
import json
import math
import sqlite3
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

DB_PATH = Path(__file__).resolve().parent.parent / "database" / "lqg_lab.db"
SCHEMA_VERSION = 3


def _normalize_user_text(
    value: Optional[str],
    label: str,
    *,
    required: bool = False,
    max_length: int = 120,
) -> str:
    cleaned = (value or "").strip()
    if required and not cleaned:
        raise ValueError(f"يجب إدخال {label}")
    if len(cleaned) > max_length:
        raise ValueError(f"{label} طويل جدًا (الحد الأقصى {max_length} حرفًا)")
    if any(ord(ch) < 32 or ord(ch) == 127 or ch in "<>" for ch in cleaned):
        raise ValueError(f"{label} يحتوي على رموز غير مسموحة")
    return cleaned


def _connect() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(DB_PATH))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def init_db() -> None:
    """إنشاء الجداول وفق ERD مع ترقية تلقائية عند تغيّر الإصدار."""
    with _connect() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS AppMeta (
                Key TEXT PRIMARY KEY,
                Value TEXT NOT NULL
            )
            """
        )
        row = conn.execute(
            "SELECT Value FROM AppMeta WHERE Key = 'schema_version'"
        ).fetchone()
        current = int(row["Value"]) if row else 0

        if current < SCHEMA_VERSION:
            # إعادة بناء كاملة عند ترقية المخطط (بيئة تطوير)
            _drop_legacy_tables(conn)
            _create_erd_tables(conn)
            _seed_data(conn)
            conn.execute(
                "INSERT OR REPLACE INTO AppMeta(Key, Value) VALUES ('schema_version', ?)",
                (str(SCHEMA_VERSION),),
            )
        elif conn.execute("SELECT COUNT(*) AS c FROM Roles").fetchone()["c"] == 0:
            _seed_data(conn)


def _drop_legacy_tables(conn: sqlite3.Connection) -> None:
    legacy = [
        "ExperimentComparisonItems",
        "ExperimentComparisons",
        "AuditLogs",
        "Reports",
        "PerformanceMetrics",
        "SimulationResults",
        "SimulationStates",
        "Disturbances",
        "SimulationExperiments",
        "KalmanNoiseParameters",
        "ControllerMatrices",
        "LQGControllerSettings",
        "AircraftVersions",
        "AircraftModels",
        "Administrators",
        "Researchers",
        "Students",
        "Operators",
        "Supervisors",
        "UserRoles",
        "RolePermissions",
        "Permissions",
        "Users",
        "Roles",
        "simulation_runs",
        "lqg_settings",
        "drone_models",
    ]
    for table in legacy:
        conn.execute(f"DROP TABLE IF EXISTS {table}")


def _create_erd_tables(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS Roles (
            RoleID INTEGER PRIMARY KEY AUTOINCREMENT,
            RoleName TEXT NOT NULL UNIQUE,
            Description TEXT
        );

        CREATE TABLE IF NOT EXISTS Permissions (
            PermissionID INTEGER PRIMARY KEY AUTOINCREMENT,
            PermissionCode TEXT NOT NULL UNIQUE,
            Description TEXT
        );

        CREATE TABLE IF NOT EXISTS RolePermissions (
            RoleID INTEGER NOT NULL REFERENCES Roles(RoleID) ON DELETE CASCADE,
            PermissionID INTEGER NOT NULL REFERENCES Permissions(PermissionID) ON DELETE CASCADE,
            PRIMARY KEY (RoleID, PermissionID)
        );

        CREATE TABLE IF NOT EXISTS Users (
            UserID INTEGER PRIMARY KEY AUTOINCREMENT,
            RoleID INTEGER NOT NULL REFERENCES Roles(RoleID),
            UserName TEXT NOT NULL UNIQUE,
            PasswordHash TEXT NOT NULL,
            FullName TEXT,
            Email TEXT,
            IsActive INTEGER NOT NULL DEFAULT 1,
            CreatedDate TEXT DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS UserRoles (
            UserID INTEGER NOT NULL REFERENCES Users(UserID) ON DELETE CASCADE,
            RoleID INTEGER NOT NULL REFERENCES Roles(RoleID) ON DELETE CASCADE,
            PRIMARY KEY (UserID, RoleID)
        );

        CREATE TABLE IF NOT EXISTS Administrators (
            UserID INTEGER PRIMARY KEY REFERENCES Users(UserID) ON DELETE CASCADE,
            AdminLevel TEXT DEFAULT 'system'
        );

        CREATE TABLE IF NOT EXISTS Researchers (
            UserID INTEGER PRIMARY KEY REFERENCES Users(UserID) ON DELETE CASCADE,
            Institution TEXT,
            Affiliation TEXT
        );

        CREATE TABLE IF NOT EXISTS Students (
            UserID INTEGER PRIMARY KEY REFERENCES Users(UserID) ON DELETE CASCADE,
            Department TEXT,
            StudyLevel TEXT
        );

        CREATE TABLE IF NOT EXISTS Operators (
            UserID INTEGER PRIMARY KEY REFERENCES Users(UserID) ON DELETE CASCADE,
            LicenseNo TEXT
        );

        CREATE TABLE IF NOT EXISTS Supervisors (
            UserID INTEGER PRIMARY KEY REFERENCES Users(UserID) ON DELETE CASCADE,
            Department TEXT
        );

        CREATE TABLE IF NOT EXISTS AuditLogs (
            LogID INTEGER PRIMARY KEY AUTOINCREMENT,
            UserID INTEGER REFERENCES Users(UserID),
            Action TEXT NOT NULL,
            EntityName TEXT,
            EntityID TEXT,
            Status TEXT,
            IpAddress TEXT,
            ActionDate TEXT DEFAULT CURRENT_TIMESTAMP,
            Details TEXT
        );

        CREATE TABLE IF NOT EXISTS AircraftModels (
            AircraftModelID INTEGER PRIMARY KEY AUTOINCREMENT,
            ModelName TEXT NOT NULL,
            Description TEXT,
            Developer TEXT
        );

        CREATE TABLE IF NOT EXISTS AircraftVersions (
            AircraftVersionID INTEGER PRIMARY KEY AUTOINCREMENT,
            AircraftModelID INTEGER NOT NULL REFERENCES AircraftModels(AircraftModelID) ON DELETE CASCADE,
            VersionName TEXT NOT NULL,
            VersionTag TEXT,
            Mass REAL NOT NULL,
            InertiaX REAL NOT NULL,
            InertiaY REAL NOT NULL,
            InertiaZ REAL NOT NULL,
            Length REAL,
            Width REAL,
            Height REAL,
            CreatedDate TEXT DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS LQGControllerSettings (
            ControllerSettingID INTEGER PRIMARY KEY AUTOINCREMENT,
            SettingName TEXT NOT NULL,
            Description TEXT,
            Version TEXT,
            CreatedDate TEXT DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS ControllerMatrices (
            MatrixID INTEGER PRIMARY KEY AUTOINCREMENT,
            ControllerSettingID INTEGER NOT NULL
                REFERENCES LQGControllerSettings(ControllerSettingID) ON DELETE CASCADE,
            MatrixType TEXT NOT NULL,
            RowIndex INTEGER NOT NULL,
            ColumnIndex INTEGER NOT NULL,
            Value REAL NOT NULL
        );

        CREATE TABLE IF NOT EXISTS KalmanNoiseParameters (
            NoiseParameterID INTEGER PRIMARY KEY AUTOINCREMENT,
            ControllerSettingID INTEGER NOT NULL
                REFERENCES LQGControllerSettings(ControllerSettingID) ON DELETE CASCADE,
            NoiseType TEXT NOT NULL,
            RowIndex INTEGER NOT NULL,
            ColumnIndex INTEGER NOT NULL,
            Value REAL NOT NULL
        );

        CREATE TABLE IF NOT EXISTS SimulationExperiments (
            ExperimentID INTEGER PRIMARY KEY AUTOINCREMENT,
            UserID INTEGER NOT NULL REFERENCES Users(UserID),
            AircraftVersionID INTEGER NOT NULL REFERENCES AircraftVersions(AircraftVersionID),
            ControllerSettingID INTEGER NOT NULL REFERENCES LQGControllerSettings(ControllerSettingID),
            ExperimentName TEXT NOT NULL,
            SimulationTime REAL NOT NULL,
            TimeStep REAL NOT NULL,
            ExperimentDate TEXT DEFAULT CURRENT_TIMESTAMP,
            Description TEXT
        );

        CREATE TABLE IF NOT EXISTS Disturbances (
            DisturbanceID INTEGER PRIMARY KEY AUTOINCREMENT,
            ExperimentID INTEGER NOT NULL
                REFERENCES SimulationExperiments(ExperimentID) ON DELETE CASCADE,
            DisturbanceType TEXT NOT NULL,
            Magnitude REAL,
            StartTime REAL,
            EndTime REAL,
            DirectionX REAL,
            DirectionY REAL,
            DirectionZ REAL,
            Description TEXT
        );

        CREATE TABLE IF NOT EXISTS SimulationStates (
            StateID INTEGER PRIMARY KEY AUTOINCREMENT,
            ExperimentID INTEGER NOT NULL
                REFERENCES SimulationExperiments(ExperimentID) ON DELETE CASCADE,
            Time REAL NOT NULL,
            PosX REAL, PosY REAL, PosZ REAL,
            VelX REAL, VelY REAL, VelZ REAL,
            Roll REAL, Pitch REAL, Yaw REAL,
            Wx REAL, Wy REAL, Wz REAL
        );

        CREATE TABLE IF NOT EXISTS SimulationResults (
            ResultID INTEGER PRIMARY KEY AUTOINCREMENT,
            ExperimentID INTEGER NOT NULL
                REFERENCES SimulationExperiments(ExperimentID) ON DELETE CASCADE,
            Time REAL NOT NULL,
            Altitude REAL,
            Orientation TEXT,
            Velocity TEXT,
            TrueState TEXT,
            EstimatedState TEXT,
            ControlSignal TEXT,
            Error TEXT,
            Response TEXT
        );

        CREATE TABLE IF NOT EXISTS PerformanceMetrics (
            MetricID INTEGER PRIMARY KEY AUTOINCREMENT,
            ExperimentID INTEGER NOT NULL
                REFERENCES SimulationExperiments(ExperimentID) ON DELETE CASCADE,
            Stability REAL,
            ResponseTime REAL,
            ErrorPercentage REAL,
            NoiseEffect REAL
        );

        CREATE TABLE IF NOT EXISTS Reports (
            ReportID INTEGER PRIMARY KEY AUTOINCREMENT,
            ExperimentID INTEGER NOT NULL
                REFERENCES SimulationExperiments(ExperimentID) ON DELETE CASCADE,
            ReportName TEXT NOT NULL,
            ReportType TEXT,
            FilePath TEXT,
            GeneratedDate TEXT DEFAULT CURRENT_TIMESTAMP,
            Description TEXT
        );

        CREATE TABLE IF NOT EXISTS ExperimentComparisons (
            ComparisonID INTEGER PRIMARY KEY AUTOINCREMENT,
            UserID INTEGER NOT NULL REFERENCES Users(UserID),
            ComparisonName TEXT NOT NULL,
            CreatedDate TEXT DEFAULT CURRENT_TIMESTAMP,
            Notes TEXT
        );

        CREATE TABLE IF NOT EXISTS ExperimentComparisonItems (
            ComparisonID INTEGER NOT NULL
                REFERENCES ExperimentComparisons(ComparisonID) ON DELETE CASCADE,
            ExperimentID INTEGER NOT NULL
                REFERENCES SimulationExperiments(ExperimentID) ON DELETE CASCADE,
            PRIMARY KEY (ComparisonID, ExperimentID)
        );

        CREATE INDEX IF NOT EXISTS idx_sim_results_exp ON SimulationResults(ExperimentID);
        CREATE INDEX IF NOT EXISTS idx_sim_states_exp ON SimulationStates(ExperimentID);
        CREATE INDEX IF NOT EXISTS idx_ctrl_matrices_setting
            ON ControllerMatrices(ControllerSettingID, MatrixType);
        CREATE INDEX IF NOT EXISTS idx_kalman_noise_setting
            ON KalmanNoiseParameters(ControllerSettingID, NoiseType);
        CREATE INDEX IF NOT EXISTS idx_audit_user ON AuditLogs(UserID);
        """
    )


def _seed_data(conn: sqlite3.Connection) -> None:
    if conn.execute("SELECT COUNT(*) AS c FROM Roles").fetchone()["c"] > 0:
        return

    roles = [
        ("Admin", "مدير النظام / Administrator"),
        ("Researcher", "باحث — دراسات وتحكم"),
        ("Student", "طالب تحكم/ذكاء اصطناعي"),
        ("Operator", "مشغّل طائرات تصوير"),
        ("Supervisor", "مشرف قسم هندسي"),
        ("Guest", "زائر للقراءة فقط"),
    ]
    conn.executemany(
        "INSERT INTO Roles (RoleName, Description) VALUES (?, ?)",
        roles,
    )

    perms = [
        ("models.read", "عرض نماذج الطائرة"),
        ("models.write", "إضافة/تعديل نماذج وإصدارات"),
        ("controller.read", "عرض إعدادات LQG"),
        ("controller.write", "حساب وحفظ إعدادات LQG"),
        ("simulation.run", "تشغيل المحاكاة"),
        ("simulation.read", "عرض تجارب ونتائج"),
        ("environment.write", "تعديل البيئة والاضطرابات"),
        ("reports.read", "عرض التقارير"),
        ("reports.write", "توليد تقارير"),
        ("compare.run", "مقارنة التجارب"),
        ("users.manage", "إدارة المستخدمين والصلاحيات"),
        ("audit.read", "عرض سجل التدقيق"),
    ]
    conn.executemany(
        "INSERT INTO Permissions (PermissionCode, Description) VALUES (?, ?)",
        perms,
    )

    role_map = {
        r["RoleName"]: r["RoleID"]
        for r in conn.execute("SELECT RoleID, RoleName FROM Roles").fetchall()
    }
    perm_map = {
        p["PermissionCode"]: p["PermissionID"]
        for p in conn.execute("SELECT PermissionID, PermissionCode FROM Permissions").fetchall()
    }

    role_perms = {
        "Admin": list(perm_map.keys()),
        "Researcher": [
            "models.read", "models.write",
            "controller.read", "controller.write",
            "simulation.run", "simulation.read",
            "environment.write", "reports.read", "reports.write",
            "compare.run",
        ],
        "Student": [
            "models.read", "controller.read", "controller.write",
            "simulation.run", "simulation.read",
            "reports.read", "compare.run",
        ],
        "Operator": [
            "models.read", "controller.read",
            "simulation.run", "simulation.read",
            "environment.write", "reports.read",
        ],
        "Supervisor": [
            "models.read", "controller.read",
            "simulation.read", "reports.read", "reports.write",
            "compare.run", "audit.read",
        ],
        "Guest": [
            "models.read", "controller.read",
            "simulation.read", "reports.read",
        ],
    }
    rp_rows = []
    for role_name, codes in role_perms.items():
        rid = role_map[role_name]
        for code in codes:
            rp_rows.append((rid, perm_map[code]))
    conn.executemany(
        "INSERT INTO RolePermissions (RoleID, PermissionID) VALUES (?, ?)",
        rp_rows,
    )

    def _add_user(username, password, full_name, email, role_name, profile=None, **profile_kw):
        rid = role_map[role_name]
        cur = conn.execute(
            """
            INSERT INTO Users (RoleID, UserName, PasswordHash, FullName, Email, IsActive)
            VALUES (?, ?, ?, ?, ?, 1)
            """,
            (rid, username, _sha256(password), full_name, email),
        )
        uid = int(cur.lastrowid)
        conn.execute(
            "INSERT INTO UserRoles (UserID, RoleID) VALUES (?, ?)",
            (uid, rid),
        )
        if profile == "admin":
            conn.execute(
                "INSERT INTO Administrators (UserID, AdminLevel) VALUES (?, ?)",
                (uid, profile_kw.get("level", "system")),
            )
        elif profile == "researcher":
            conn.execute(
                "INSERT INTO Researchers (UserID, Institution, Affiliation) VALUES (?, ?, ?)",
                (uid, profile_kw.get("institution", ""), profile_kw.get("affiliation", "")),
            )
        elif profile == "student":
            conn.execute(
                "INSERT INTO Students (UserID, Department, StudyLevel) VALUES (?, ?, ?)",
                (uid, profile_kw.get("department", ""), profile_kw.get("level", "")),
            )
        elif profile == "operator":
            conn.execute(
                "INSERT INTO Operators (UserID, LicenseNo) VALUES (?, ?)",
                (uid, profile_kw.get("license", "")),
            )
        elif profile == "supervisor":
            conn.execute(
                "INSERT INTO Supervisors (UserID, Department) VALUES (?, ?)",
                (uid, profile_kw.get("department", "")),
            )
        return uid

    # كلمة المرور الموحدة للمختبر: admin
    _add_user("admin", "admin", "مدير النظام", "admin@lqg.local", "Admin", profile="admin", level="system")
    _add_user(
        "researcher", "admin", "باحث النظام الافتراضي", "researcher@lqg.local",
        "Researcher", profile="researcher", institution="LQG Lab", affiliation="Control Group",
    )
    _add_user(
        "student", "admin", "طالب تحكم", "student@lqg.local",
        "Student", profile="student", department="ميكاترونكس", level="بكالوريوس",
    )
    _add_user(
        "operator", "admin", "مشغّل تصوير", "operator@lqg.local",
        "Operator", profile="operator", license="OP-001",
    )
    _add_user(
        "supervisor", "admin", "مشرف القسم", "supervisor@lqg.local",
        "Supervisor", profile="supervisor", department="هندسة الحاسوب",
    )
    _add_user("guest", "admin", "زائر", "guest@lqg.local", "Guest")

    cur = conn.execute(
        """
        INSERT INTO AircraftModels (ModelName, Description, Developer)
        VALUES (?, ?, ?)
        """,
        ("Quadcopter", "طائرة رباعية خطية حول وضع التحويم", "LQG Lab"),
    )
    model_id = cur.lastrowid

    conn.execute(
        """
        INSERT INTO AircraftVersions (
            AircraftModelID, VersionName, VersionTag, Mass, InertiaX, InertiaY, InertiaZ,
            Length, Width, Height
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (model_id, "Standard Quadcopter v1", "v1", 1.2, 0.015, 0.015, 0.03, 0.45, 0.45, 0.12),
    )

    cur = conn.execute(
        """
        INSERT INTO LQGControllerSettings (SettingName, Description, Version)
        VALUES (?, ?, ?)
        """,
        ("Default LQG Hover", "إعدادات افتراضية للتحويم مع LQR + Kalman", "1.0"),
    )
    setting_id = cur.lastrowid

    q_diag = [10, 10, 25, 10, 10, 10, 1, 1, 1, 1, 1, 1]
    r_diag = [1, 1, 1, 1]
    w_diag = [0.01] * 12
    v_diag = [0.1] * 12
    _insert_diag_matrix(conn, setting_id, "Q", q_diag)
    _insert_diag_matrix(conn, setting_id, "R", r_diag)
    _insert_diag_noise(conn, setting_id, "W", w_diag)
    _insert_diag_noise(conn, setting_id, "V", v_diag)


def _insert_diag_matrix(
    conn: sqlite3.Connection, setting_id: int, matrix_type: str, diag: Sequence[float]
) -> None:
    rows = [
        (setting_id, matrix_type, i, i, float(v)) for i, v in enumerate(diag)
    ]
    conn.executemany(
        """
        INSERT INTO ControllerMatrices
            (ControllerSettingID, MatrixType, RowIndex, ColumnIndex, Value)
        VALUES (?, ?, ?, ?, ?)
        """,
        rows,
    )


def _insert_full_matrix(
    conn: sqlite3.Connection,
    setting_id: int,
    matrix_type: str,
    matrix: Sequence[Sequence[float]],
) -> None:
    rows = []
    for r, row in enumerate(matrix):
        for c, val in enumerate(row):
            rows.append((setting_id, matrix_type, r, c, float(val)))
    if rows:
        conn.executemany(
            """
            INSERT INTO ControllerMatrices
                (ControllerSettingID, MatrixType, RowIndex, ColumnIndex, Value)
            VALUES (?, ?, ?, ?, ?)
            """,
            rows,
        )


def _insert_diag_noise(
    conn: sqlite3.Connection, setting_id: int, noise_type: str, diag: Sequence[float]
) -> None:
    rows = [(setting_id, noise_type, i, i, float(v)) for i, v in enumerate(diag)]
    conn.executemany(
        """
        INSERT INTO KalmanNoiseParameters
            (ControllerSettingID, NoiseType, RowIndex, ColumnIndex, Value)
        VALUES (?, ?, ?, ?, ?)
        """,
        rows,
    )


def _vec_to_str(vec: Sequence[float], decimals: int = 6) -> str:
    return ",".join(f"{float(v):.{decimals}f}" for v in vec)


def _compute_metrics(
    time_vector: Sequence[float],
    states_true: Sequence[Sequence[float]],
    states_estimated: Sequence[Sequence[float]],
    target_z: float,
) -> Dict[str, float]:
    if not states_true:
        return {
            "Stability": 0.0,
            "ResponseTime": 0.0,
            "ErrorPercentage": 100.0,
            "NoiseEffect": 0.0,
        }

    n = len(states_true)
    z_true = [s[2] for s in states_true]
    z_est = [s[2] for s in states_estimated]

    # خطأ التتبع النهائي (آخر 10%)
    tail_n = max(1, n // 10)
    final_err = sum(abs(z_true[i] - target_z) for i in range(n - tail_n, n)) / tail_n
    denom = abs(target_z) if abs(target_z) > 1e-6 else 1.0
    error_pct = min(100.0, (final_err / denom) * 100.0)

    # زمن الاستجابة: أول عبور لـ 90% من الهدف
    response_time = float(time_vector[-1]) if time_vector else 0.0
    threshold = 0.9 * target_z if target_z >= 0 else 1.1 * target_z
    for t, z in zip(time_vector, z_true):
        if (target_z >= 0 and z >= threshold) or (target_z < 0 and z <= threshold):
            response_time = float(t)
            break

    # تأثير الضوضاء: متوسط |Z - Z_hat|
    noise_effect = sum(abs(a - b) for a, b in zip(z_true, z_est)) / n

    # مؤشر استقرار 0..1 (كلما اقترب من 1 كان أفضل)
    stability = max(0.0, min(1.0, 1.0 - (final_err / max(1.0, abs(target_z) + 0.5))))

    return {
        "Stability": round(stability, 6),
        "ResponseTime": round(response_time, 6),
        "ErrorPercentage": round(error_pct, 6),
        "NoiseEffect": round(noise_effect, 6),
    }


def _stability_label(stability: float, error_pct: float) -> str:
    if stability >= 0.85 and error_pct < 10:
        return "مستقر (Stable)"
    if stability >= 0.5:
        return "تقارب (Converging)"
    return "غير مستقر (Unstable)"


def save_simulation_run(
    *,
    mass: float,
    ixx: float,
    iyy: float,
    izz: float,
    g: float,
    q_diag: List[float],
    r_diag: List[float],
    w_diag: List[float],
    v_diag: List[float],
    simulation_time: float,
    dt: float,
    x_ref: List[float],
    states_true: List[List[float]],
    states_estimated: List[List[float]],
    control_inputs: List[List[float]],
    time_vector: Optional[List[float]] = None,
    experiment_name: Optional[str] = None,
    description: Optional[str] = None,
    user_name: str = "researcher",
    k_gain: Optional[List[List[float]]] = None,
    l_gain: Optional[List[List[float]]] = None,
    aircraft_version_id: Optional[int] = None,
    controller_setting_id: Optional[int] = None,
    disturbances: Optional[List[Dict[str, Any]]] = None,
) -> int:
    """حفظ تجربة كاملة وفق علاقات ERD v3."""
    init_db()
    target_z = float(x_ref[2]) if len(x_ref) > 2 else 0.0
    if time_vector is None:
        time_vector = [round(i * dt, 6) for i in range(len(states_true))]

    metrics = _compute_metrics(time_vector, states_true, states_estimated, target_z)
    name = _normalize_user_text(experiment_name, "اسم التجربة", max_length=200)
    if not name:
        name = f"Hover Z={target_z:.2f}m T={simulation_time:.1f}s"

    with _connect() as conn:
        user = conn.execute(
            "SELECT UserID FROM Users WHERE UserName = ?", (user_name,)
        ).fetchone()
        if user is None:
            user = conn.execute("SELECT UserID FROM Users ORDER BY UserID LIMIT 1").fetchone()
        if user is None:
            raise RuntimeError("لا يوجد مستخدم في قاعدة البيانات")
        user_id = user["UserID"]

        if aircraft_version_id:
            ver = conn.execute(
                "SELECT AircraftVersionID FROM AircraftVersions WHERE AircraftVersionID = ?",
                (aircraft_version_id,),
            ).fetchone()
            if not ver:
                raise ValueError("AircraftVersionID غير موجود")
            version_id = aircraft_version_id
        else:
            model = conn.execute(
                "SELECT AircraftModelID FROM AircraftModels ORDER BY AircraftModelID LIMIT 1"
            ).fetchone()
            if model is None:
                cur = conn.execute(
                    "INSERT INTO AircraftModels (ModelName, Description) VALUES (?, ?)",
                    ("Quadcopter", "نموذج افتراضي"),
                )
                model_id = cur.lastrowid
            else:
                model_id = model["AircraftModelID"]

            cur = conn.execute(
                """
                INSERT INTO AircraftVersions (
                    AircraftModelID, VersionName, VersionTag, Mass, InertiaX, InertiaY, InertiaZ,
                    Length, Width, Height
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (model_id, f"Auto v mass={mass}", "auto", mass, ixx, iyy, izz, 0.45, 0.45, 0.12),
            )
            version_id = cur.lastrowid

        if controller_setting_id:
            st = conn.execute(
                "SELECT ControllerSettingID FROM LQGControllerSettings WHERE ControllerSettingID = ?",
                (controller_setting_id,),
            ).fetchone()
            if not st:
                raise ValueError("ControllerSettingID غير موجود")
            setting_id = controller_setting_id
        else:
            cur = conn.execute(
                """
                INSERT INTO LQGControllerSettings (SettingName, Description, Version)
                VALUES (?, ?, ?)
                """,
                (f"LQG for {name}", f"g={g}, auto-saved from simulation", "auto"),
            )
            setting_id = cur.lastrowid
            _insert_diag_matrix(conn, setting_id, "Q", q_diag)
            _insert_diag_matrix(conn, setting_id, "R", r_diag)
            if k_gain:
                _insert_full_matrix(conn, setting_id, "K", k_gain)
            if l_gain:
                _insert_full_matrix(conn, setting_id, "L", l_gain)
            _insert_diag_noise(conn, setting_id, "W", w_diag)
            _insert_diag_noise(conn, setting_id, "V", v_diag)

        cur = conn.execute(
            """
            INSERT INTO SimulationExperiments (
                UserID, AircraftVersionID, ControllerSettingID,
                ExperimentName, SimulationTime, TimeStep, Description
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                user_id,
                version_id,
                setting_id,
                name,
                simulation_time,
                dt,
                description or f"x_ref_z={target_z}",
            ),
        )
        experiment_id = int(cur.lastrowid)

        dist_list = list(disturbances or [])
        if not any(d.get("disturbance_type") == "ProcessNoise" for d in dist_list):
            dist_list.append(
                {
                    "disturbance_type": "ProcessNoise",
                    "magnitude": float(sum(w_diag) / len(w_diag)) if w_diag else 0.01,
                    "start_time": 0.0,
                    "end_time": simulation_time,
                    "direction": [0.0, 0.0, 0.0],
                    "description": "ضوضاء عملية غاوسية خلال المحاكاة",
                }
            )
        if not any(d.get("disturbance_type") == "MeasurementNoise" for d in dist_list):
            dist_list.append(
                {
                    "disturbance_type": "MeasurementNoise",
                    "magnitude": float(sum(v_diag) / len(v_diag)) if v_diag else 0.1,
                    "start_time": 0.0,
                    "end_time": simulation_time,
                    "direction": [0.0, 0.0, 0.0],
                    "description": "ضوضاء قياس غاوسية (Kalman V)",
                }
            )
        for d in dist_list:
            direction = list(d.get("direction") or [0.0, 0.0, 0.0])
            while len(direction) < 3:
                direction.append(0.0)
            conn.execute(
                """
                INSERT INTO Disturbances (
                    ExperimentID, DisturbanceType, Magnitude, StartTime, EndTime,
                    DirectionX, DirectionY, DirectionZ, Description
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    experiment_id,
                    str(d.get("disturbance_type", "Unknown")),
                    float(d.get("magnitude") or 0.0),
                    float(d.get("start_time") or 0.0),
                    float(d.get("end_time") if d.get("end_time") is not None else simulation_time),
                    float(direction[0]),
                    float(direction[1]),
                    float(direction[2]),
                    str(d.get("description") or ""),
                ),
            )

        # حفظ نتائج زمنية + SimulationStates (أخذ عينات ~500 نقطة)
        stride = max(1, len(states_true) // 500)
        result_rows = []
        state_rows = []
        for i in range(0, len(states_true), stride):
            xt = states_true[i]
            xh = states_estimated[i]
            u = control_inputs[i]
            err = [xt[j] - xh[j] for j in range(min(len(xt), len(xh)))]
            t = float(time_vector[i])
            result_rows.append(
                (
                    experiment_id,
                    t,
                    float(xt[2]),
                    _vec_to_str(xt[6:9]),
                    _vec_to_str(xt[3:6]),
                    _vec_to_str(xt),
                    _vec_to_str(xh),
                    _vec_to_str(u),
                    _vec_to_str(err),
                    f"z_err={xt[2] - target_z:.6f}",
                )
            )
            state_rows.append(
                (
                    experiment_id, t,
                    float(xt[0]), float(xt[1]), float(xt[2]),
                    float(xt[3]), float(xt[4]), float(xt[5]),
                    float(xt[6]), float(xt[7]), float(xt[8]),
                    float(xt[9]), float(xt[10]), float(xt[11]),
                )
            )

        conn.executemany(
            """
            INSERT INTO SimulationResults (
                ExperimentID, Time, Altitude, Orientation, Velocity,
                TrueState, EstimatedState, ControlSignal, Error, Response
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            result_rows,
        )
        conn.executemany(
            """
            INSERT INTO SimulationStates (
                ExperimentID, Time,
                PosX, PosY, PosZ, VelX, VelY, VelZ,
                Roll, Pitch, Yaw, Wx, Wy, Wz
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            state_rows,
        )

        conn.execute(
            """
            INSERT INTO PerformanceMetrics (
                ExperimentID, Stability, ResponseTime, ErrorPercentage, NoiseEffect
            ) VALUES (?, ?, ?, ?, ?)
            """,
            (
                experiment_id,
                metrics["Stability"],
                metrics["ResponseTime"],
                metrics["ErrorPercentage"],
                metrics["NoiseEffect"],
            ),
        )

        conn.execute(
            """
            INSERT INTO Reports (
                ExperimentID, ReportName, ReportType, FilePath, Description
            ) VALUES (?, ?, ?, ?, ?)
            """,
            (
                experiment_id,
                f"Report-{experiment_id}",
                "Summary",
                None,
                _stability_label(metrics["Stability"], metrics["ErrorPercentage"]),
            ),
        )

        _write_audit(
            conn,
            user_id=user_id,
            action="simulation.save",
            entity_name="SimulationExperiments",
            entity_id=str(experiment_id),
            status="ok",
            details=name,
        )

        return experiment_id


def _write_audit(
    conn: sqlite3.Connection,
    *,
    user_id: Optional[int],
    action: str,
    entity_name: str = "",
    entity_id: str = "",
    status: str = "ok",
    ip_address: str = "",
    details: str = "",
) -> None:
    conn.execute(
        """
        INSERT INTO AuditLogs (UserID, Action, EntityName, EntityID, Status, IpAddress, Details)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (user_id, action, entity_name, entity_id, status, ip_address, details),
    )


def list_simulation_runs(
    limit: int = 50,
    *,
    owner_username: Optional[str] = None,
    as_admin: bool = False,
) -> List[Dict[str, Any]]:
    init_db()
    if not as_admin and not owner_username:
        return []
    with _connect() as conn:
        if as_admin:
            rows = conn.execute(
                """
                SELECT
                    e.ExperimentID, e.ExperimentName, e.SimulationTime, e.TimeStep,
                    e.ExperimentDate, e.Description, u.UserName, u.FullName,
                    av.Mass, av.InertiaX, av.InertiaY, av.InertiaZ, av.VersionName,
                    am.ModelName, pm.Stability, pm.ResponseTime, pm.ErrorPercentage,
                    pm.NoiseEffect, r.Description AS ReportStatus
                FROM SimulationExperiments e
                JOIN Users u ON u.UserID = e.UserID
                JOIN AircraftVersions av ON av.AircraftVersionID = e.AircraftVersionID
                JOIN AircraftModels am ON am.AircraftModelID = av.AircraftModelID
                LEFT JOIN PerformanceMetrics pm ON pm.ExperimentID = e.ExperimentID
                LEFT JOIN Reports r ON r.ExperimentID = e.ExperimentID
                ORDER BY e.ExperimentID DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT
                    e.ExperimentID, e.ExperimentName, e.SimulationTime, e.TimeStep,
                    e.ExperimentDate, e.Description, u.UserName, u.FullName,
                    av.Mass, av.InertiaX, av.InertiaY, av.InertiaZ, av.VersionName,
                    am.ModelName, pm.Stability, pm.ResponseTime, pm.ErrorPercentage,
                    pm.NoiseEffect, r.Description AS ReportStatus
                FROM SimulationExperiments e
                JOIN Users u ON u.UserID = e.UserID
                JOIN AircraftVersions av ON av.AircraftVersionID = e.AircraftVersionID
                JOIN AircraftModels am ON am.AircraftModelID = av.AircraftModelID
                LEFT JOIN PerformanceMetrics pm ON pm.ExperimentID = e.ExperimentID
                LEFT JOIN Reports r ON r.ExperimentID = e.ExperimentID
                WHERE u.UserName = ?
                ORDER BY e.ExperimentID DESC
                LIMIT ?
                """,
                (owner_username, limit),
            ).fetchall()

    results: List[Dict[str, Any]] = []
    for row in rows:
        stability = float(row["Stability"] or 0.0)
        error_pct = float(row["ErrorPercentage"] or 100.0)
        target_z = 0.0
        desc = row["Description"] or ""
        if "x_ref_z=" in desc:
            try:
                target_z = float(desc.split("x_ref_z=")[1].split()[0])
            except (ValueError, IndexError):
                target_z = 0.0

        results.append(
            {
                "id": row["ExperimentID"],
                "experiment_name": row["ExperimentName"],
                "user_name": row["UserName"],
                "full_name": row["FullName"],
                "model_name": row["ModelName"],
                "version_name": row["VersionName"],
                "mass": row["Mass"],
                "inertia": {
                    "ixx": row["InertiaX"],
                    "iyy": row["InertiaY"],
                    "izz": row["InertiaZ"],
                },
                "target_z": target_z,
                "simulation_time": row["SimulationTime"],
                "dt": row["TimeStep"],
                "stability_score": stability,
                "response_time": row["ResponseTime"],
                "error_percentage": error_pct,
                "noise_effect": row["NoiseEffect"],
                "status": row["ReportStatus"]
                or _stability_label(stability, error_pct),
                "created_at": row["ExperimentDate"],
            }
        )
    return results


def get_simulation_run(run_id: int) -> Optional[Dict[str, Any]]:
    init_db()
    with _connect() as conn:
        row = conn.execute(
            """
            SELECT
                e.*,
                u.UserName, u.FullName, u.Email,
                av.Mass, av.InertiaX, av.InertiaY, av.InertiaZ,
                av.Length, av.Width, av.Height, av.VersionName,
                am.ModelName,
                cs.SettingName, cs.Description AS SettingDescription,
                pm.Stability, pm.ResponseTime, pm.ErrorPercentage, pm.NoiseEffect
            FROM SimulationExperiments e
            JOIN Users u ON u.UserID = e.UserID
            JOIN AircraftVersions av ON av.AircraftVersionID = e.AircraftVersionID
            JOIN AircraftModels am ON am.AircraftModelID = av.AircraftModelID
            JOIN LQGControllerSettings cs ON cs.ControllerSettingID = e.ControllerSettingID
            LEFT JOIN PerformanceMetrics pm ON pm.ExperimentID = e.ExperimentID
            WHERE e.ExperimentID = ?
            """,
            (run_id,),
        ).fetchone()

        if row is None:
            return None

        setting_id = row["ControllerSettingID"]

        q_diag = _load_diag(conn, "ControllerMatrices", setting_id, "Q", "MatrixType")
        r_diag = _load_diag(conn, "ControllerMatrices", setting_id, "R", "MatrixType")
        w_diag = _load_diag(conn, "KalmanNoiseParameters", setting_id, "W", "NoiseType")
        v_diag = _load_diag(conn, "KalmanNoiseParameters", setting_id, "V", "NoiseType")

        results = conn.execute(
            """
            SELECT Time, Altitude, Orientation, Velocity, TrueState,
                   EstimatedState, ControlSignal, Error, Response
            FROM SimulationResults
            WHERE ExperimentID = ?
            ORDER BY Time ASC
            """,
            (run_id,),
        ).fetchall()

        disturbances = conn.execute(
            """
            SELECT DisturbanceType, Magnitude, StartTime, EndTime, Description
            FROM Disturbances WHERE ExperimentID = ?
            """,
            (run_id,),
        ).fetchall()

        reports = conn.execute(
            """
            SELECT ReportName, ReportType, FilePath, GeneratedDate, Description
            FROM Reports WHERE ExperimentID = ?
            """,
            (run_id,),
        ).fetchall()

    time_list = [r["Time"] for r in results]
    states_true = [_parse_vec(r["TrueState"]) for r in results]
    states_est = [_parse_vec(r["EstimatedState"]) for r in results]
    controls = [_parse_vec(r["ControlSignal"]) for r in results]
    altitudes = [r["Altitude"] for r in results]

    stability = float(row["Stability"] or 0.0)
    error_pct = float(row["ErrorPercentage"] or 100.0)

    return {
        "id": row["ExperimentID"],
        "experiment_name": row["ExperimentName"],
        "user": {
            "user_name": row["UserName"],
            "full_name": row["FullName"],
            "email": row["Email"],
        },
        "aircraft": {
            "model_name": row["ModelName"],
            "version_name": row["VersionName"],
            "mass": row["Mass"],
            "ixx": row["InertiaX"],
            "iyy": row["InertiaY"],
            "izz": row["InertiaZ"],
            "length": row["Length"],
            "width": row["Width"],
            "height": row["Height"],
        },
        "drone": {
            "mass": row["Mass"],
            "ixx": row["InertiaX"],
            "iyy": row["InertiaY"],
            "izz": row["InertiaZ"],
            "g": 9.81,
        },
        "controller_setting": {
            "name": row["SettingName"],
            "description": row["SettingDescription"],
        },
        "lqg": {
            "q_diag": q_diag,
            "r_diag": r_diag,
            "w_diag": w_diag,
            "v_diag": v_diag,
        },
        "simulation_time": row["SimulationTime"],
        "dt": row["TimeStep"],
        "description": row["Description"],
        "created_at": row["ExperimentDate"],
        "metrics": {
            "stability": stability,
            "response_time": row["ResponseTime"],
            "error_percentage": error_pct,
            "noise_effect": row["NoiseEffect"],
            "status": _stability_label(stability, error_pct),
        },
        "disturbances": [dict(d) for d in disturbances],
        "reports": [dict(r) for r in reports],
        "time": time_list,
        "altitude": altitudes,
        "states_true": states_true,
        "states_estimated": states_est,
        "control_inputs": controls,
    }


def _load_diag(
    conn: sqlite3.Connection,
    table: str,
    setting_id: int,
    type_value: str,
    type_column: str,
) -> List[float]:
    id_col = "ControllerSettingID"
    rows = conn.execute(
        f"""
        SELECT RowIndex, Value FROM {table}
        WHERE {id_col} = ? AND {type_column} = ? AND RowIndex = ColumnIndex
        ORDER BY RowIndex ASC
        """,
        (setting_id, type_value),
    ).fetchall()
    return [float(r["Value"]) for r in rows]


def _parse_vec(text: Optional[str]) -> List[float]:
    if not text:
        return []
    parts = [p.strip() for p in text.split(",") if p.strip()]
    out = []
    for p in parts:
        try:
            out.append(float(p))
        except ValueError:
            out.append(math.nan)
    return out


# توافق خلفي مع الاستيرادات القديمة
list_experiments = list_simulation_runs
get_experiment = get_simulation_run
save_experiment = save_simulation_run


# ==================== واجهات CRUD وفق ERD ====================

def authenticate_user(username: str, password: str) -> Optional[Dict[str, Any]]:
    init_db()
    with _connect() as conn:
        row = conn.execute(
            """
            SELECT u.UserID, u.UserName, u.FullName, u.Email, u.IsActive,
                   r.RoleName, r.RoleID
            FROM Users u
            JOIN Roles r ON r.RoleID = u.RoleID
            WHERE u.UserName = ? AND u.PasswordHash = ?
            """,
            (username, _sha256(password)),
        ).fetchone()
        if row is None:
            return None
        if not int(row["IsActive"] or 0):
            return None
        user = dict(row)
        perms = conn.execute(
            """
            SELECT DISTINCT p.PermissionCode
            FROM Permissions p
            JOIN RolePermissions rp ON rp.PermissionID = p.PermissionID
            JOIN UserRoles ur ON ur.RoleID = rp.RoleID
            WHERE ur.UserID = ?
            UNION
            SELECT DISTINCT p.PermissionCode
            FROM Permissions p
            JOIN RolePermissions rp ON rp.PermissionID = p.PermissionID
            WHERE rp.RoleID = ?
            """,
            (user["UserID"], user["RoleID"]),
        ).fetchall()
        user["permissions"] = [p["PermissionCode"] for p in perms]
        user["profile"] = _load_user_profile(conn, user["UserID"], user["RoleName"])
        _write_audit(
            conn,
            user_id=user["UserID"],
            action="auth.login",
            entity_name="Users",
            entity_id=str(user["UserID"]),
            status="ok",
            details=username,
        )
    return user


def _load_user_profile(conn: sqlite3.Connection, user_id: int, role_name: str) -> Dict[str, Any]:
    if role_name == "Admin":
        r = conn.execute("SELECT AdminLevel FROM Administrators WHERE UserID=?", (user_id,)).fetchone()
        return {"type": "Administrator", "admin_level": r["AdminLevel"] if r else None}
    if role_name == "Researcher":
        r = conn.execute(
            "SELECT Institution, Affiliation FROM Researchers WHERE UserID=?", (user_id,)
        ).fetchone()
        return {
            "type": "Researcher",
            "institution": r["Institution"] if r else None,
            "affiliation": r["Affiliation"] if r else None,
        }
    if role_name == "Student":
        r = conn.execute(
            "SELECT Department, StudyLevel FROM Students WHERE UserID=?", (user_id,)
        ).fetchone()
        return {
            "type": "Student",
            "department": r["Department"] if r else None,
            "study_level": r["StudyLevel"] if r else None,
        }
    if role_name == "Operator":
        r = conn.execute("SELECT LicenseNo FROM Operators WHERE UserID=?", (user_id,)).fetchone()
        return {"type": "Operator", "license_no": r["LicenseNo"] if r else None}
    if role_name == "Supervisor":
        r = conn.execute("SELECT Department FROM Supervisors WHERE UserID=?", (user_id,)).fetchone()
        return {"type": "Supervisor", "department": r["Department"] if r else None}
    return {"type": role_name}


def get_user_by_username(username: str) -> Optional[Dict[str, Any]]:
    init_db()
    with _connect() as conn:
        row = conn.execute(
            """
            SELECT u.UserID, u.UserName, u.FullName, u.Email, u.IsActive, r.RoleName, r.RoleID
            FROM Users u JOIN Roles r ON r.RoleID = u.RoleID
            WHERE u.UserName = ?
            """,
            (username,),
        ).fetchone()
        if not row:
            return None
        user = dict(row)
        perms = conn.execute(
            """
            SELECT DISTINCT p.PermissionCode
            FROM Permissions p
            JOIN RolePermissions rp ON rp.PermissionID = p.PermissionID
            WHERE rp.RoleID = ?
            """,
            (user["RoleID"],),
        ).fetchall()
        user["permissions"] = [p["PermissionCode"] for p in perms]
        return user


def user_has_permission(username: str, permission_code: str) -> bool:
    user = get_user_by_username(username)
    if not user or not user.get("IsActive", 1):
        return False
    return permission_code in (user.get("permissions") or [])


def write_audit_log(
    *,
    user_name: Optional[str] = None,
    user_id: Optional[int] = None,
    action: str,
    entity_name: str = "",
    entity_id: str = "",
    status: str = "ok",
    details: str = "",
) -> None:
    init_db()
    with _connect() as conn:
        uid = user_id
        if uid is None and user_name:
            row = conn.execute(
                "SELECT UserID FROM Users WHERE UserName=?", (user_name,)
            ).fetchone()
            uid = row["UserID"] if row else None
        _write_audit(
            conn,
            user_id=uid,
            action=action,
            entity_name=entity_name,
            entity_id=entity_id,
            status=status,
            details=details,
        )


def list_audit_logs(limit: int = 100) -> List[Dict[str, Any]]:
    init_db()
    with _connect() as conn:
        rows = conn.execute(
            """
            SELECT a.LogID, a.Action, a.EntityName, a.EntityID, a.Status,
                   a.ActionDate, a.Details, u.UserName
            FROM AuditLogs a
            LEFT JOIN Users u ON u.UserID = a.UserID
            ORDER BY a.LogID DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
    return [dict(r) for r in rows]


def list_permissions_catalog() -> List[Dict[str, Any]]:
    init_db()
    with _connect() as conn:
        return [
            dict(r)
            for r in conn.execute(
                "SELECT PermissionID, PermissionCode, Description FROM Permissions ORDER BY PermissionCode"
            ).fetchall()
        ]


def create_experiment_comparison(
    *,
    user_name: str,
    comparison_name: str,
    experiment_ids: Sequence[int],
    notes: str = "",
) -> int:
    init_db()
    with _connect() as conn:
        user = conn.execute(
            "SELECT UserID FROM Users WHERE UserName=?", (user_name,)
        ).fetchone()
        if not user:
            raise ValueError("المستخدم غير موجود")
        cur = conn.execute(
            """
            INSERT INTO ExperimentComparisons (UserID, ComparisonName, Notes)
            VALUES (?, ?, ?)
            """,
            (user["UserID"], comparison_name, notes),
        )
        cid = int(cur.lastrowid)
        for eid in experiment_ids:
            conn.execute(
                """
                INSERT OR IGNORE INTO ExperimentComparisonItems (ComparisonID, ExperimentID)
                VALUES (?, ?)
                """,
                (cid, int(eid)),
            )
        _write_audit(
            conn,
            user_id=user["UserID"],
            action="compare.save",
            entity_name="ExperimentComparisons",
            entity_id=str(cid),
            status="ok",
            details=comparison_name,
        )
        return cid


def update_aircraft_version(
    *,
    version_id: int,
    version_name: Optional[str] = None,
    mass: Optional[float] = None,
    ixx: Optional[float] = None,
    iyy: Optional[float] = None,
    izz: Optional[float] = None,
    length: Optional[float] = None,
    width: Optional[float] = None,
    height: Optional[float] = None,
    version_tag: Optional[str] = None,
) -> None:
    init_db()
    with _connect() as conn:
        row = conn.execute(
            "SELECT * FROM AircraftVersions WHERE AircraftVersionID=?", (version_id,)
        ).fetchone()
        if not row:
            raise ValueError("الإصدار غير موجود")
        conn.execute(
            """
            UPDATE AircraftVersions SET
                VersionName=?, VersionTag=?, Mass=?, InertiaX=?, InertiaY=?, InertiaZ=?,
                Length=?, Width=?, Height=?
            WHERE AircraftVersionID=?
            """,
            (
                version_name if version_name is not None else row["VersionName"],
                version_tag if version_tag is not None else row["VersionTag"],
                mass if mass is not None else row["Mass"],
                ixx if ixx is not None else row["InertiaX"],
                iyy if iyy is not None else row["InertiaY"],
                izz if izz is not None else row["InertiaZ"],
                length if length is not None else row["Length"],
                width if width is not None else row["Width"],
                height if height is not None else row["Height"],
                version_id,
            ),
        )


def get_dashboard_stats(
    *,
    owner_username: Optional[str] = None,
    as_admin: bool = False,
) -> Dict[str, Any]:
    init_db()
    if not as_admin and not owner_username:
        return {
            "experiments_count": 0,
            "aircraft_versions_count": 0,
            "controller_settings_count": 0,
            "reports_count": 0,
            "avg_stability": 0.0,
            "recent_experiments": [],
            "scope": "none",
        }
    with _connect() as conn:
        if as_admin:
            experiments = conn.execute("SELECT COUNT(*) c FROM SimulationExperiments").fetchone()["c"]
            reports = conn.execute("SELECT COUNT(*) c FROM Reports").fetchone()["c"]
            avg_stability = conn.execute(
                "SELECT AVG(Stability) a FROM PerformanceMetrics"
            ).fetchone()["a"]
        else:
            experiments = conn.execute(
                """
                SELECT COUNT(*) c FROM SimulationExperiments e
                JOIN Users u ON u.UserID = e.UserID WHERE u.UserName = ?
                """,
                (owner_username,),
            ).fetchone()["c"]
            reports = conn.execute(
                """
                SELECT COUNT(*) c FROM Reports r
                JOIN SimulationExperiments e ON e.ExperimentID = r.ExperimentID
                JOIN Users u ON u.UserID = e.UserID WHERE u.UserName = ?
                """,
                (owner_username,),
            ).fetchone()["c"]
            avg_stability = conn.execute(
                """
                SELECT AVG(pm.Stability) a FROM PerformanceMetrics pm
                JOIN SimulationExperiments e ON e.ExperimentID = pm.ExperimentID
                JOIN Users u ON u.UserID = e.UserID WHERE u.UserName = ?
                """,
                (owner_username,),
            ).fetchone()["a"]
        versions = conn.execute("SELECT COUNT(*) c FROM AircraftVersions").fetchone()["c"]
        settings = conn.execute("SELECT COUNT(*) c FROM LQGControllerSettings").fetchone()["c"]
        recent = list_simulation_runs(
            limit=5, owner_username=owner_username, as_admin=as_admin
        )
    return {
        "experiments_count": experiments,
        "aircraft_versions_count": versions,
        "controller_settings_count": settings,
        "reports_count": reports,
        "avg_stability": round(float(avg_stability or 0), 4),
        "recent_experiments": recent,
        "scope": "all" if as_admin or not owner_username else "mine",
    }


def list_aircraft_models() -> List[Dict[str, Any]]:
    init_db()
    with _connect() as conn:
        models = conn.execute(
            "SELECT AircraftModelID, ModelName, Description FROM AircraftModels ORDER BY AircraftModelID"
        ).fetchall()
        result = []
        for m in models:
            versions = conn.execute(
                """
                SELECT AircraftVersionID, VersionName, Mass, InertiaX, InertiaY, InertiaZ,
                       Length, Width, Height, CreatedDate
                FROM AircraftVersions
                WHERE AircraftModelID = ?
                ORDER BY AircraftVersionID DESC
                """,
                (m["AircraftModelID"],),
            ).fetchall()
            result.append(
                {
                    "aircraft_model_id": m["AircraftModelID"],
                    "model_name": m["ModelName"],
                    "description": m["Description"],
                    "versions": [
                        {
                            "aircraft_version_id": v["AircraftVersionID"],
                            "version_name": v["VersionName"],
                            "mass": v["Mass"],
                            "ixx": v["InertiaX"],
                            "iyy": v["InertiaY"],
                            "izz": v["InertiaZ"],
                            "length": v["Length"],
                            "width": v["Width"],
                            "height": v["Height"],
                            "created_date": v["CreatedDate"],
                        }
                        for v in versions
                    ],
                }
            )
    return result


def create_aircraft_model(model_name: str, description: str = "", developer: str = "") -> int:
    init_db()
    with _connect() as conn:
        cur = conn.execute(
            "INSERT INTO AircraftModels (ModelName, Description, Developer) VALUES (?, ?, ?)",
            (model_name, description, developer or None),
        )
        return int(cur.lastrowid)


def create_aircraft_version(
    *,
    aircraft_model_id: int,
    version_name: str,
    mass: float,
    ixx: float,
    iyy: float,
    izz: float,
    length: float = 0.45,
    width: float = 0.45,
    height: float = 0.12,
    version_tag: str = "",
) -> int:
    init_db()
    with _connect() as conn:
        exists = conn.execute(
            "SELECT 1 FROM AircraftModels WHERE AircraftModelID = ?",
            (aircraft_model_id,),
        ).fetchone()
        if not exists:
            raise ValueError("AircraftModelID غير موجود")
        cur = conn.execute(
            """
            INSERT INTO AircraftVersions (
                AircraftModelID, VersionName, VersionTag, Mass, InertiaX, InertiaY, InertiaZ,
                Length, Width, Height
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                aircraft_model_id,
                version_name,
                version_tag or None,
                mass,
                ixx,
                iyy,
                izz,
                length,
                width,
                height,
            ),
        )
        return int(cur.lastrowid)


def get_aircraft_version(version_id: int) -> Optional[Dict[str, Any]]:
    init_db()
    with _connect() as conn:
        v = conn.execute(
            """
            SELECT av.*, am.ModelName
            FROM AircraftVersions av
            JOIN AircraftModels am ON am.AircraftModelID = av.AircraftModelID
            WHERE av.AircraftVersionID = ?
            """,
            (version_id,),
        ).fetchone()
    if v is None:
        return None
    return {
        "aircraft_version_id": v["AircraftVersionID"],
        "aircraft_model_id": v["AircraftModelID"],
        "model_name": v["ModelName"],
        "version_name": v["VersionName"],
        "mass": v["Mass"],
        "ixx": v["InertiaX"],
        "iyy": v["InertiaY"],
        "izz": v["InertiaZ"],
        "length": v["Length"],
        "width": v["Width"],
        "height": v["Height"],
        "drone": {
            "mass": v["Mass"],
            "ixx": v["InertiaX"],
            "iyy": v["InertiaY"],
            "izz": v["InertiaZ"],
            "g": 9.81,
        },
    }


def list_controller_settings() -> List[Dict[str, Any]]:
    init_db()
    with _connect() as conn:
        rows = conn.execute(
            """
            SELECT ControllerSettingID, SettingName, Description, CreatedDate
            FROM LQGControllerSettings
            ORDER BY ControllerSettingID DESC
            """
        ).fetchall()
        out = []
        for r in rows:
            sid = r["ControllerSettingID"]
            out.append(
                {
                    "controller_setting_id": sid,
                    "setting_name": r["SettingName"],
                    "description": r["Description"],
                    "created_date": r["CreatedDate"],
                    "q_diag": _load_diag(conn, "ControllerMatrices", sid, "Q", "MatrixType"),
                    "r_diag": _load_diag(conn, "ControllerMatrices", sid, "R", "MatrixType"),
                    "w_diag": _load_diag(conn, "KalmanNoiseParameters", sid, "W", "NoiseType"),
                    "v_diag": _load_diag(conn, "KalmanNoiseParameters", sid, "V", "NoiseType"),
                }
            )
    return out


def get_controller_setting(setting_id: int) -> Optional[Dict[str, Any]]:
    items = list_controller_settings()
    for item in items:
        if item["controller_setting_id"] == setting_id:
            return item
    return None


def create_controller_setting(
    *,
    setting_name: str,
    description: str,
    q_diag: Sequence[float],
    r_diag: Sequence[float],
    w_diag: Sequence[float],
    v_diag: Sequence[float],
    k_gain: Optional[Sequence[Sequence[float]]] = None,
    l_gain: Optional[Sequence[Sequence[float]]] = None,
) -> int:
    init_db()
    with _connect() as conn:
        cur = conn.execute(
            "INSERT INTO LQGControllerSettings (SettingName, Description) VALUES (?, ?)",
            (setting_name, description),
        )
        sid = int(cur.lastrowid)
        _insert_diag_matrix(conn, sid, "Q", q_diag)
        _insert_diag_matrix(conn, sid, "R", r_diag)
        _insert_diag_noise(conn, sid, "W", w_diag)
        _insert_diag_noise(conn, sid, "V", v_diag)
        if k_gain:
            _insert_full_matrix(conn, sid, "K", k_gain)
        if l_gain:
            _insert_full_matrix(conn, sid, "L", l_gain)
        return sid


def list_reports(
    limit: int = 50,
    *,
    owner_username: Optional[str] = None,
    as_admin: bool = False,
) -> List[Dict[str, Any]]:
    init_db()
    if not as_admin and not owner_username:
        return []
    with _connect() as conn:
        if as_admin:
            rows = conn.execute(
                """
                SELECT
                    r.ReportID, r.ReportName, r.ReportType, r.FilePath,
                    r.GeneratedDate, r.Description,
                    e.ExperimentID, e.ExperimentName, e.SimulationTime,
                    u.FullName, u.UserName,
                    pm.Stability, pm.ErrorPercentage, pm.ResponseTime, pm.NoiseEffect
                FROM Reports r
                JOIN SimulationExperiments e ON e.ExperimentID = r.ExperimentID
                JOIN Users u ON u.UserID = e.UserID
                LEFT JOIN PerformanceMetrics pm ON pm.ExperimentID = e.ExperimentID
                ORDER BY r.ReportID DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT
                    r.ReportID, r.ReportName, r.ReportType, r.FilePath,
                    r.GeneratedDate, r.Description,
                    e.ExperimentID, e.ExperimentName, e.SimulationTime,
                    u.FullName, u.UserName,
                    pm.Stability, pm.ErrorPercentage, pm.ResponseTime, pm.NoiseEffect
                FROM Reports r
                JOIN SimulationExperiments e ON e.ExperimentID = r.ExperimentID
                JOIN Users u ON u.UserID = e.UserID
                LEFT JOIN PerformanceMetrics pm ON pm.ExperimentID = e.ExperimentID
                WHERE u.UserName = ?
                ORDER BY r.ReportID DESC
                LIMIT ?
                """,
                (owner_username, limit),
            ).fetchall()
    return [
        {
            "report_id": row["ReportID"],
            "report_name": row["ReportName"],
            "report_type": row["ReportType"],
            "file_path": row["FilePath"],
            "generated_date": row["GeneratedDate"],
            "description": row["Description"],
            "experiment_id": row["ExperimentID"],
            "experiment_name": row["ExperimentName"],
            "simulation_time": row["SimulationTime"],
            "user_name": row["UserName"],
            "full_name": row["FullName"],
            "stability": row["Stability"],
            "error_percentage": row["ErrorPercentage"],
            "response_time": row["ResponseTime"],
            "noise_effect": row["NoiseEffect"],
        }
        for row in rows
    ]


def compare_experiments(experiment_ids: Sequence[int]) -> Dict[str, Any]:
    details = []
    for eid in experiment_ids:
        item = get_simulation_run(int(eid))
        if item:
            details.append(item)
    return {"count": len(details), "experiments": details}


def update_user_profile(
    user_id: int,
    *,
    full_name: Optional[str] = None,
    email: Optional[str] = None,
    password: Optional[str] = None,
) -> bool:
    if full_name is not None:
        full_name = _normalize_user_text(full_name, "الاسم الكامل", required=True, max_length=120)
    if email is not None:
        email = _normalize_user_text(email, "البريد الإلكتروني", max_length=254)
    init_db()
    with _connect() as conn:
        row = conn.execute("SELECT UserID FROM Users WHERE UserID = ?", (user_id,)).fetchone()
        if row is None:
            return False
        if full_name is not None:
            conn.execute("UPDATE Users SET FullName = ? WHERE UserID = ?", (full_name, user_id))
        if email is not None:
            conn.execute("UPDATE Users SET Email = ? WHERE UserID = ?", (email, user_id))
        if password:
            conn.execute(
                "UPDATE Users SET PasswordHash = ? WHERE UserID = ?",
                (_sha256(password), user_id),
            )
    return True


def list_users() -> List[Dict[str, Any]]:
    init_db()
    with _connect() as conn:
        rows = conn.execute(
            """
            SELECT u.UserID, u.UserName, u.FullName, u.Email, u.CreatedDate, u.IsActive, r.RoleName
            FROM Users u JOIN Roles r ON r.RoleID = u.RoleID
            ORDER BY u.UserID
            """
        ).fetchall()
    return [dict(r) for r in rows]


PUBLIC_REGISTER_ROLES = ("Researcher", "Student", "Operator", "Supervisor", "Guest")
ALL_MANAGEABLE_ROLES = ("Admin", "Researcher", "Student", "Operator", "Supervisor", "Guest")


def list_roles(*, include_admin: bool = False) -> List[Dict[str, Any]]:
    init_db()
    with _connect() as conn:
        rows = conn.execute(
            "SELECT RoleID, RoleName, Description FROM Roles ORDER BY RoleID"
        ).fetchall()
    out = [dict(r) for r in rows]
    if not include_admin:
        out = [r for r in out if r["RoleName"] != "Admin"]
    return out


def _attach_profile_for_role(
    conn: sqlite3.Connection,
    user_id: int,
    role_name: str,
    *,
    institution: str = "",
    affiliation: str = "",
    department: str = "",
    study_level: str = "",
    license_no: str = "",
    admin_level: str = "system",
) -> None:
    if role_name == "Admin":
        conn.execute(
            "INSERT OR REPLACE INTO Administrators (UserID, AdminLevel) VALUES (?, ?)",
            (user_id, admin_level or "system"),
        )
    elif role_name == "Researcher":
        conn.execute(
            "INSERT OR REPLACE INTO Researchers (UserID, Institution, Affiliation) VALUES (?, ?, ?)",
            (user_id, institution, affiliation),
        )
    elif role_name == "Student":
        conn.execute(
            "INSERT OR REPLACE INTO Students (UserID, Department, StudyLevel) VALUES (?, ?, ?)",
            (user_id, department, study_level),
        )
    elif role_name == "Operator":
        conn.execute(
            "INSERT OR REPLACE INTO Operators (UserID, LicenseNo) VALUES (?, ?)",
            (user_id, license_no),
        )
    elif role_name == "Supervisor":
        conn.execute(
            "INSERT OR REPLACE INTO Supervisors (UserID, Department) VALUES (?, ?)",
            (user_id, department),
        )


def create_user_account(
    *,
    username: str,
    password: str,
    full_name: str,
    email: str = "",
    role_name: str,
    allow_admin_role: bool = False,
    institution: str = "",
    affiliation: str = "",
    department: str = "",
    study_level: str = "",
    license_no: str = "",
    created_by_user_id: Optional[int] = None,
) -> Dict[str, Any]:
    """إنشاء مستخدم جديد مع ملف المستفيد والصلاحيات."""
    username = _normalize_user_text(username, "اسم المستخدم", max_length=64)
    full_name = _normalize_user_text(full_name, "الاسم الكامل", max_length=120)
    email = _normalize_user_text(email, "البريد الإلكتروني", max_length=254)
    institution = _normalize_user_text(institution, "المؤسسة", max_length=160)
    affiliation = _normalize_user_text(affiliation, "الانتماء", max_length=160)
    department = _normalize_user_text(department, "القسم", max_length=160)
    study_level = _normalize_user_text(study_level, "المستوى الدراسي", max_length=80)
    license_no = _normalize_user_text(license_no, "رقم الترخيص", max_length=80)
    role_name = (role_name or "").strip()
    if not username or not password or not full_name:
        raise ValueError("يجب إدخال الاسم الكامل واسم المستخدم وكلمة المرور")
    if len(password) < 4:
        raise ValueError("كلمة المرور قصيرة جدًا (4 أحرف على الأقل)")
    if role_name == "Admin" and not allow_admin_role:
        raise ValueError("لا يمكن إنشاء حساب مدير من التسجيل العام — المدير فقط ينشئ Admin")
    allowed = ALL_MANAGEABLE_ROLES if allow_admin_role else PUBLIC_REGISTER_ROLES
    if role_name not in allowed:
        raise ValueError(f"الدور غير مسموح: {role_name}")

    init_db()
    with _connect() as conn:
        exists = conn.execute(
            "SELECT 1 FROM Users WHERE UserName = ?", (username,)
        ).fetchone()
        if exists:
            raise ValueError("اسم المستخدم مستخدم مسبقًا")
        role = conn.execute(
            "SELECT RoleID FROM Roles WHERE RoleName = ?", (role_name,)
        ).fetchone()
        if not role:
            raise ValueError("الدور غير موجود في النظام")
        cur = conn.execute(
            """
            INSERT INTO Users (RoleID, UserName, PasswordHash, FullName, Email, IsActive)
            VALUES (?, ?, ?, ?, ?, 1)
            """,
            (role["RoleID"], username, _sha256(password), full_name, email or None),
        )
        uid = int(cur.lastrowid)
        conn.execute(
            "INSERT INTO UserRoles (UserID, RoleID) VALUES (?, ?)",
            (uid, role["RoleID"]),
        )
        _attach_profile_for_role(
            conn,
            uid,
            role_name,
            institution=institution,
            affiliation=affiliation,
            department=department,
            study_level=study_level,
            license_no=license_no,
        )
        _write_audit(
            conn,
            user_id=created_by_user_id or uid,
            action="user.register" if not allow_admin_role else "user.create_by_admin",
            entity_name="Users",
            entity_id=str(uid),
            status="ok",
            details=f"{username}/{role_name}",
        )
        return {
            "user_id": uid,
            "username": username,
            "full_name": full_name,
            "role_name": role_name,
        }


def user_can_access_experiment(
    experiment_id: int,
    *,
    requester_username: Optional[str],
    as_admin: bool = False,
) -> bool:
    if as_admin:
        return True
    if not requester_username:
        return False
    init_db()
    with _connect() as conn:
        row = conn.execute(
            """
            SELECT u.UserName
            FROM SimulationExperiments e
            JOIN Users u ON u.UserID = e.UserID
            WHERE e.ExperimentID = ?
            """,
            (experiment_id,),
        ).fetchone()
    return bool(row and row["UserName"] == requester_username)
