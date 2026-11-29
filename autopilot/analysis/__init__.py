"""
Data analysis and comparison reports (Phase 10).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

import numpy as np

from autopilot.controllers import PerformanceMetrics, compute_step_metrics


@dataclass
class AnalysisReport:
    title: str
    metrics: Dict[str, float]
    notes: List[str] = field(default_factory=list)
    series: Dict[str, List[float]] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "title": self.title,
            "metrics": self.metrics,
            "notes": self.notes,
            "series": self.series,
        }


class AnalysisEngine:
    """Generate controller / sensor / estimation / energy reports."""

    def controller_performance(
        self,
        time: List[float],
        z_true: List[float],
        u: List[List[float]],
        reference: float,
        name: str = "controller",
    ) -> AnalysisReport:
        m = compute_step_metrics(time, z_true, u, reference)
        return AnalysisReport(
            title=f"Controller performance: {name}",
            metrics=m.to_dict(),
            notes=[
                "Overshoot in % of reference",
                "Settling within ±5% band",
                "Energy ≈ Σ||u||² Δt",
            ],
            series={"time": time, "z": z_true},
        )

    def estimation_accuracy(
        self,
        time: List[float],
        x_true: List[List[float]],
        x_hat: List[List[float]],
    ) -> AnalysisReport:
        if not x_true or not x_hat:
            return AnalysisReport(title="Estimation accuracy", metrics={})
        t = np.asarray(x_true, dtype=float)
        h = np.asarray(x_hat, dtype=float)
        n = min(len(t), len(h))
        err = t[:n] - h[:n]
        rmse = np.sqrt(np.mean(err**2, axis=0))
        labels = ["x", "y", "z", "vx", "vy", "vz", "roll", "pitch", "yaw", "p", "q", "r"]
        metrics = {f"rmse_{labels[i]}": float(rmse[i]) for i in range(min(12, len(rmse)))}
        metrics["rmse_position"] = float(np.sqrt(np.mean(err[:n, 0:3] ** 2)))
        metrics["rmse_attitude"] = float(np.sqrt(np.mean(err[:n, 6:9] ** 2))) if err.shape[1] >= 9 else 0.0
        return AnalysisReport(
            title="Estimation accuracy",
            metrics=metrics,
            series={
                "time": time[:n],
                "err_z": err[:n, 2].tolist() if err.shape[1] > 2 else [],
            },
        )

    def tracking_accuracy(
        self,
        time: List[float],
        x_true: List[List[float]],
        x_ref: List[float],
    ) -> AnalysisReport:
        if not x_true:
            return AnalysisReport(title="Tracking accuracy", metrics={})
        t = np.asarray(x_true, dtype=float)
        ref = np.asarray(x_ref, dtype=float)
        err = t - ref
        return AnalysisReport(
            title="Tracking accuracy",
            metrics={
                "mae_xyz": float(np.mean(np.abs(err[:, 0:3]))),
                "mae_z": float(np.mean(np.abs(err[:, 2]))),
                "final_z_error": float(abs(err[-1, 2])),
                "max_z_error": float(np.max(np.abs(err[:, 2]))),
            },
            series={"time": time, "z": t[:, 2].tolist(), "z_ref": [float(ref[2])] * len(time)},
        )

    def energy_analysis(self, time: List[float], u: List[List[float]]) -> AnalysisReport:
        if not u:
            return AnalysisReport(title="Energy analysis", metrics={})
        uu = np.asarray(u, dtype=float)
        dt = float(time[1] - time[0]) if len(time) > 1 else 0.01
        power = np.sum(uu**2, axis=1)
        return AnalysisReport(
            title="Energy analysis",
            metrics={
                "total_energy": float(np.sum(power) * dt),
                "mean_power": float(np.mean(power)),
                "peak_power": float(np.max(power)),
            },
            series={"time": time, "power": power.tolist()},
        )

    def compare_controllers(self, reports: Dict[str, AnalysisReport]) -> Dict[str, Any]:
        table = {name: r.metrics for name, r in reports.items()}
        best_sse = None
        best_name = None
        for name, m in table.items():
            sse = m.get("steady_state_error", m.get("mae_z", 1e9))
            if best_sse is None or sse < best_sse:
                best_sse = sse
                best_name = name
        return {"controllers": table, "best_by_sse": best_name}

    def sensor_comparison(self, snapshots: List[Dict[str, Any]]) -> AnalysisReport:
        """Compare update rates / packet loss across sensors from diagnostics list."""
        metrics: Dict[str, float] = {}
        notes: List[str] = []
        for s in snapshots:
            name = s.get("name", "?")
            hz = float((s.get("health") or {}).get("update_hz", 0.0))
            loss = float((s.get("health") or {}).get("packet_loss_rate", 0.0))
            metrics[f"{name}_hz"] = hz
            metrics[f"{name}_loss"] = loss
            if loss > 0.1:
                notes.append(f"{name}: high packet loss ({loss:.2f})")
        return AnalysisReport(title="Sensor comparison", metrics=metrics, notes=notes)
