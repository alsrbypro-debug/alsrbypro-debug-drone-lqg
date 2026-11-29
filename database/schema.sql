-- ============================================================
-- مخطط قاعدة البيانات v3 وفق ERD التفصيلي للمشروع
-- Autopilot LQG Lab — Users/RBAC + Aircraft + LQG + Simulation
-- مرجع PostgreSQL/SQL Server؛ التطبيق التشغيلي SQLite عبر backend/db.py
-- ============================================================

-- -------------------- 1) المستخدمون والصلاحيات (RBAC) --------------------

CREATE TABLE IF NOT EXISTS Roles (
    RoleID          SERIAL PRIMARY KEY,
    RoleName        VARCHAR(100) NOT NULL UNIQUE,
    Description     VARCHAR(255)
);

CREATE TABLE IF NOT EXISTS Permissions (
    PermissionID    SERIAL PRIMARY KEY,
    PermissionCode  VARCHAR(100) NOT NULL UNIQUE,
    Description     VARCHAR(255)
);

CREATE TABLE IF NOT EXISTS RolePermissions (
    RoleID          INT NOT NULL REFERENCES Roles(RoleID) ON DELETE CASCADE,
    PermissionID    INT NOT NULL REFERENCES Permissions(PermissionID) ON DELETE CASCADE,
    PRIMARY KEY (RoleID, PermissionID)
);

CREATE TABLE IF NOT EXISTS Users (
    UserID          SERIAL PRIMARY KEY,
    RoleID          INT NOT NULL REFERENCES Roles(RoleID),
    UserName        VARCHAR(100) NOT NULL UNIQUE,
    PasswordHash    VARCHAR(255) NOT NULL,
    FullName        VARCHAR(150),
    Email           VARCHAR(150),
    IsActive        BOOLEAN DEFAULT TRUE,
    CreatedDate     TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS UserRoles (
    UserID          INT NOT NULL REFERENCES Users(UserID) ON DELETE CASCADE,
    RoleID          INT NOT NULL REFERENCES Roles(RoleID) ON DELETE CASCADE,
    PRIMARY KEY (UserID, RoleID)
);

-- ملفات المستفيدين (Specialization)
CREATE TABLE IF NOT EXISTS Administrators (
    UserID          INT PRIMARY KEY REFERENCES Users(UserID) ON DELETE CASCADE,
    AdminLevel      VARCHAR(50) DEFAULT 'system'
);

CREATE TABLE IF NOT EXISTS Researchers (
    UserID          INT PRIMARY KEY REFERENCES Users(UserID) ON DELETE CASCADE,
    Institution     VARCHAR(150),
    Affiliation     VARCHAR(150)
);

CREATE TABLE IF NOT EXISTS Students (
    UserID          INT PRIMARY KEY REFERENCES Users(UserID) ON DELETE CASCADE,
    Department      VARCHAR(150),
    StudyLevel      VARCHAR(50)
);

CREATE TABLE IF NOT EXISTS Operators (
    UserID          INT PRIMARY KEY REFERENCES Users(UserID) ON DELETE CASCADE,
    LicenseNo       VARCHAR(100)
);

CREATE TABLE IF NOT EXISTS Supervisors (
    UserID          INT PRIMARY KEY REFERENCES Users(UserID) ON DELETE CASCADE,
    Department      VARCHAR(150)
);

CREATE TABLE IF NOT EXISTS AuditLogs (
    LogID           SERIAL PRIMARY KEY,
    UserID          INT REFERENCES Users(UserID),
    Action          VARCHAR(100) NOT NULL,
    EntityName      VARCHAR(100),
    EntityID        VARCHAR(50),
    Status          VARCHAR(50),
    IpAddress       VARCHAR(64),
    ActionDate      TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    Details         TEXT
);

-- -------------------- 2) نماذج وإصدارات الطائرة --------------------

CREATE TABLE IF NOT EXISTS AircraftModels (
    AircraftModelID SERIAL PRIMARY KEY,
    ModelName       VARCHAR(100) NOT NULL,
    Description     VARCHAR(255),
    Developer       VARCHAR(150)
);

CREATE TABLE IF NOT EXISTS AircraftVersions (
    AircraftVersionID SERIAL PRIMARY KEY,
    AircraftModelID INT NOT NULL REFERENCES AircraftModels(AircraftModelID) ON DELETE CASCADE,
    VersionName     VARCHAR(100) NOT NULL,
    VersionTag      VARCHAR(50),
    Mass            DECIMAL(18,4) NOT NULL,
    InertiaX        DECIMAL(18,4) NOT NULL,
    InertiaY        DECIMAL(18,4) NOT NULL,
    InertiaZ        DECIMAL(18,4) NOT NULL,
    Length          DECIMAL(18,4),
    Width           DECIMAL(18,4),
    Height          DECIMAL(18,4),
    CreatedDate     TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- -------------------- 3) إعدادات متحكم LQG وكالمان --------------------

CREATE TABLE IF NOT EXISTS LQGControllerSettings (
    ControllerSettingID SERIAL PRIMARY KEY,
    SettingName     VARCHAR(100) NOT NULL,
    Description     VARCHAR(255),
    Version         VARCHAR(50),
    CreatedDate     TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS ControllerMatrices (
    MatrixID        SERIAL PRIMARY KEY,
    ControllerSettingID INT NOT NULL REFERENCES LQGControllerSettings(ControllerSettingID) ON DELETE CASCADE,
    MatrixType      VARCHAR(50) NOT NULL,
    RowIndex        INT NOT NULL,
    ColumnIndex     INT NOT NULL,
    Value           DECIMAL(18,10) NOT NULL
);

CREATE TABLE IF NOT EXISTS KalmanNoiseParameters (
    NoiseParameterID SERIAL PRIMARY KEY,
    ControllerSettingID INT NOT NULL REFERENCES LQGControllerSettings(ControllerSettingID) ON DELETE CASCADE,
    NoiseType       VARCHAR(50) NOT NULL,
    RowIndex        INT NOT NULL,
    ColumnIndex     INT NOT NULL,
    Value           DECIMAL(18,10) NOT NULL
);

-- -------------------- 4) تجارب المحاكاة --------------------

CREATE TABLE IF NOT EXISTS SimulationExperiments (
    ExperimentID        SERIAL PRIMARY KEY,
    UserID              INT NOT NULL REFERENCES Users(UserID),
    AircraftVersionID   INT NOT NULL REFERENCES AircraftVersions(AircraftVersionID),
    ControllerSettingID INT NOT NULL REFERENCES LQGControllerSettings(ControllerSettingID),
    ExperimentName      VARCHAR(150) NOT NULL,
    SimulationTime      DECIMAL(18,4) NOT NULL,
    TimeStep            DECIMAL(18,6) NOT NULL,
    ExperimentDate      TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    Description         VARCHAR(255)
);

CREATE TABLE IF NOT EXISTS Disturbances (
    DisturbanceID   SERIAL PRIMARY KEY,
    ExperimentID    INT NOT NULL REFERENCES SimulationExperiments(ExperimentID) ON DELETE CASCADE,
    DisturbanceType VARCHAR(100) NOT NULL,
    Magnitude       DECIMAL(18,6),
    StartTime       DECIMAL(18,6),
    EndTime         DECIMAL(18,6),
    DirectionX      DECIMAL(18,6),
    DirectionY      DECIMAL(18,6),
    DirectionZ      DECIMAL(18,6),
    Description     VARCHAR(255)
);

CREATE TABLE IF NOT EXISTS SimulationStates (
    StateID         BIGSERIAL PRIMARY KEY,
    ExperimentID    INT NOT NULL REFERENCES SimulationExperiments(ExperimentID) ON DELETE CASCADE,
    Time            DECIMAL(18,6) NOT NULL,
    PosX            DECIMAL(18,6),
    PosY            DECIMAL(18,6),
    PosZ            DECIMAL(18,6),
    VelX            DECIMAL(18,6),
    VelY            DECIMAL(18,6),
    VelZ            DECIMAL(18,6),
    Roll            DECIMAL(18,6),
    Pitch           DECIMAL(18,6),
    Yaw             DECIMAL(18,6),
    Wx              DECIMAL(18,6),
    Wy              DECIMAL(18,6),
    Wz              DECIMAL(18,6)
);

CREATE TABLE IF NOT EXISTS SimulationResults (
    ResultID        BIGSERIAL PRIMARY KEY,
    ExperimentID    INT NOT NULL REFERENCES SimulationExperiments(ExperimentID) ON DELETE CASCADE,
    Time            DECIMAL(18,6) NOT NULL,
    Altitude        DECIMAL(18,6),
    Orientation     VARCHAR(255),
    Velocity        VARCHAR(255),
    TrueState       VARCHAR(255),
    EstimatedState  VARCHAR(255),
    ControlSignal   VARCHAR(255),
    Error           VARCHAR(255),
    Response        VARCHAR(255)
);

CREATE TABLE IF NOT EXISTS PerformanceMetrics (
    MetricID        SERIAL PRIMARY KEY,
    ExperimentID    INT NOT NULL REFERENCES SimulationExperiments(ExperimentID) ON DELETE CASCADE,
    Stability       DECIMAL(18,6),
    ResponseTime    DECIMAL(18,6),
    ErrorPercentage DECIMAL(18,6),
    NoiseEffect     DECIMAL(18,6)
);

CREATE TABLE IF NOT EXISTS Reports (
    ReportID        SERIAL PRIMARY KEY,
    ExperimentID    INT NOT NULL REFERENCES SimulationExperiments(ExperimentID) ON DELETE CASCADE,
    ReportName      VARCHAR(150) NOT NULL,
    ReportType      VARCHAR(100),
    FilePath        VARCHAR(255),
    GeneratedDate   TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    Description     VARCHAR(255)
);

CREATE TABLE IF NOT EXISTS ExperimentComparisons (
    ComparisonID    SERIAL PRIMARY KEY,
    UserID          INT NOT NULL REFERENCES Users(UserID),
    ComparisonName  VARCHAR(150) NOT NULL,
    CreatedDate     TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    Notes           VARCHAR(255)
);

CREATE TABLE IF NOT EXISTS ExperimentComparisonItems (
    ComparisonID    INT NOT NULL REFERENCES ExperimentComparisons(ComparisonID) ON DELETE CASCADE,
    ExperimentID    INT NOT NULL REFERENCES SimulationExperiments(ExperimentID) ON DELETE CASCADE,
    PRIMARY KEY (ComparisonID, ExperimentID)
);
