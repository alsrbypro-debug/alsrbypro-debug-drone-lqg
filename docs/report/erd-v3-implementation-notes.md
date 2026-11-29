# مواءمة ERD v3 — ما تم تنفيذه

تم ترقية قاعدة البيانات إلى **schema_version = 3** وفق مخططات ER المرسلة، مع إكمال نواقص المتطلبات.

## قاعدة البيانات
- RBAC: `Roles`, `Permissions`, `RolePermissions`, `UserRoles`
- ملفات المستفيدين: `Administrators`, `Researchers`, `Students`, `Operators`, `Supervisors`
- `AuditLogs`
- نماذج: `AircraftModels` (+Developer) / `AircraftVersions` (+VersionTag + الأبعاد)
- LQG / Kalman كما سبق
- محاكاة: `SimulationExperiments`, `Disturbances` (+اتجاه), `SimulationStates`, `SimulationResults`, `PerformanceMetrics`, `Reports`
- `ExperimentComparisons` + `ExperimentComparisonItems`

## مستخدمون تجريبيون (كلمة المرور: `admin`)
| مستخدم | الدور |
|--------|-------|
| admin | Admin |
| researcher | Researcher |
| student | Student |
| operator | Operator |
| supervisor | Supervisor |
| guest | Guest (قراءة فقط) |

## واجهات
- أبعاد الطائرة + تعديل إصدار
- رياح/اضطراب في صفحة المحاكاة الرقمية
- رأس `X-User-Name` لفرض الصلاحيات على الكتابة/التشغيل
- حفظ المقارنات في DB + عرض Audit للمشرف/المدير

> ملاحظة: عند أول تشغيل بعد الترقية تُعاد تهيئة SQLite (بيئة مختبر). سجّل الدخول من جديد.
