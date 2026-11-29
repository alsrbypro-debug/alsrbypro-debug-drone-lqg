"""
Telemetry logging, CSV/JSON export, mission recording, and replay (Phase 10).
"""

from __future__ import annotations

import csv
import json
import time
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional


@dataclass
class TelemetryFrame:
    timestamp: float
    x_true: List[float] = field(default_factory=list)
    x_hat: List[float] = field(default_factory=list)
    u: List[float] = field(default_factory=list)
    sensors: Dict[str, Dict[str, float]] = field(default_factory=dict)
    estimate: Dict[str, Any] = field(default_factory=dict)
    controller: str = ""
    mission_id: Optional[str] = None
    meta: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


class TelemetryRecorder:
    """In-memory ring buffer + disk export for GCS telemetry."""

    def __init__(self, storage_dir: Optional[Path] = None, maxlen: int = 20000) -> None:
        self.storage_dir = storage_dir or (Path(__file__).resolve().parents[2] / "telemetry_logs")
        self.storage_dir.mkdir(parents=True, exist_ok=True)
        self.maxlen = maxlen
        self.frames: List[TelemetryFrame] = []
        self.recording = False
        self.session_id = str(uuid.uuid4())
        self._replay_index = 0
        self._replay_frames: List[Dict[str, Any]] = []

    def start(self) -> str:
        self.recording = True
        self.session_id = str(uuid.uuid4())
        self.frames.clear()
        return self.session_id

    def stop(self) -> Dict[str, Any]:
        self.recording = False
        return {"session_id": self.session_id, "frames": len(self.frames)}

    def append(self, frame: TelemetryFrame) -> None:
        if not self.recording:
            return
        self.frames.append(frame)
        if len(self.frames) > self.maxlen:
            self.frames = self.frames[-self.maxlen :]

    def latest(self, n: int = 1) -> List[Dict[str, Any]]:
        return [f.to_dict() for f in self.frames[-n:]]

    def export_json(self, path: Optional[Path] = None) -> Path:
        out = path or (self.storage_dir / f"session_{self.session_id[:8]}.json")
        payload = {
            "session_id": self.session_id,
            "exported_at": time.time(),
            "frames": [f.to_dict() for f in self.frames],
        }
        out.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        return out

    def export_csv(self, path: Optional[Path] = None) -> Path:
        out = path or (self.storage_dir / f"session_{self.session_id[:8]}.csv")
        with out.open("w", newline="", encoding="utf-8") as fh:
            writer = csv.writer(fh)
            writer.writerow(
                [
                    "timestamp",
                    "x",
                    "y",
                    "z",
                    "vx",
                    "vy",
                    "vz",
                    "roll",
                    "pitch",
                    "yaw",
                    "u0",
                    "u1",
                    "u2",
                    "u3",
                    "controller",
                ]
            )
            for f in self.frames:
                xt = (f.x_true or f.x_hat or [0.0] * 12) + [0.0] * 12
                uu = (f.u or [0.0] * 4) + [0.0] * 4
                writer.writerow(
                    [
                        f.timestamp,
                        xt[0],
                        xt[1],
                        xt[2],
                        xt[3],
                        xt[4],
                        xt[5],
                        xt[6],
                        xt[7],
                        xt[8],
                        uu[0],
                        uu[1],
                        uu[2],
                        uu[3],
                        f.controller,
                    ]
                )
        return out

    def load_replay(self, path: Path) -> int:
        data = json.loads(path.read_text(encoding="utf-8"))
        self._replay_frames = data.get("frames", [])
        self._replay_index = 0
        return len(self._replay_frames)

    def replay_next(self) -> Optional[Dict[str, Any]]:
        if self._replay_index >= len(self._replay_frames):
            return None
        frame = self._replay_frames[self._replay_index]
        self._replay_index += 1
        return frame

    def replay_status(self) -> Dict[str, Any]:
        return {
            "index": self._replay_index,
            "total": len(self._replay_frames),
            "done": self._replay_index >= len(self._replay_frames),
        }
