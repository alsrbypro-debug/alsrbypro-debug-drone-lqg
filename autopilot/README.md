# Autopilot Core — Phases 3 to Final

This package **extends** the existing FastAPI + Webots LQG lab. It does not replace
`backend/`, `frontend/`, or `webots/`.

End-to-end project workflow (startup, Soft-Sim, Webots, APIs): see [../README.md](../README.md).

## Phase map

| Phase | Module | Status |
|------|--------|--------|
| 3 Sensors | `autopilot/sensors/` | Complete + dashboard |
| 4 Estimation | `autopilot/estimators/` | KF / EKF / UKF + fusion |
| 5 Dynamics | `autopilot/dynamics/` | Linear + nonlinear |
| 6 Controllers | `autopilot/controllers/` | PID/LQR/LQG/cascade/holds |
| 7 Mission | `autopilot/mission/` + `mission.html` | Planner + click-to-fly |
| 8 Navigation | `autopilot/navigation/` | Path, avoidance, geofence, RTL |
| 9 Environment | `autopilot/environment/` | Wind/weather/time |
| 10 GCS + Telemetry + Analysis | `frontend/gcs.html`, `telemetry/`, `analysis/` | Complete |

## Composition root

`backend/autopilot_services.py` — singleton DI container used by:

- Webots telemetry callback
- Numeric `/api/simulation/run`
- Soft-sim loop (`/api/sim/start`)
- All `/api/*` routes in `backend/autopilot_api.py`

## Operator UI (application is the GCS)

Open after starting the backend:

- http://127.0.0.1:8000/gcs.html
- http://127.0.0.1:8000/sensors.html
- http://127.0.0.1:8000/estimation.html
- http://127.0.0.1:8000/mission.html
- http://127.0.0.1:8000/environment.html
- http://127.0.0.1:8000/analysis.html

Webots remains physics-only; the operator never needs to control the drone from Webots UI.

## Tests

```bash
python -m pytest tests/ -q
```
