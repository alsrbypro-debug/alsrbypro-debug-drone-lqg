"""Phase 7 scaffolding — mission planner."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any, Dict, List, Optional
import json
import time
import uuid
from pathlib import Path


class MissionCommand(str, Enum):
    TAKEOFF = "takeoff"
    LAND = "land"
    RTL = "rtl"
    HOVER = "hover"
    ORBIT = "orbit"
    WAYPOINT = "waypoint"
    AREA_SCAN = "area_scan"
    TARGET_TRACK = "target_track"
    EMERGENCY_STOP = "emergency_stop"
    PAUSE = "pause"
    RESUME = "resume"
    ABORT = "abort"


class MissionStatus(str, Enum):
    IDLE = "idle"
    RUNNING = "running"
    PAUSED = "paused"
    COMPLETED = "completed"
    ABORTED = "aborted"
    FAILED = "failed"


@dataclass
class Waypoint:
    x: float
    y: float
    z: float
    yaw: float = 0.0
    priority: int = 0
    id: str = field(default_factory=lambda: str(uuid.uuid4()))

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class MissionItem:
    command: MissionCommand
    waypoint: Optional[Waypoint] = None
    params: Dict[str, float] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "command": self.command.value,
            "waypoint": self.waypoint.to_dict() if self.waypoint else None,
            "params": self.params,
        }


@dataclass
class Mission:
    name: str
    items: List[MissionItem] = field(default_factory=list)
    status: MissionStatus = MissionStatus.IDLE
    progress: float = 0.0
    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    created_at: float = field(default_factory=time.time)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "status": self.status.value,
            "progress": self.progress,
            "created_at": self.created_at,
            "items": [i.to_dict() for i in self.items],
        }


class MissionPlanner:
    def __init__(self, storage_dir: Optional[Path] = None) -> None:
        self.missions: Dict[str, Mission] = {}
        self.active_id: Optional[str] = None
        self.queue: List[str] = []
        self.storage_dir = storage_dir or (Path(__file__).resolve().parents[2] / "missions")
        self.storage_dir.mkdir(parents=True, exist_ok=True)

    def create(self, name: str, items: Optional[List[MissionItem]] = None) -> Mission:
        m = Mission(name=name, items=items or [])
        self.missions[m.id] = m
        return m

    def start(self, mission_id: str) -> Mission:
        m = self.missions[mission_id]
        m.status = MissionStatus.RUNNING
        m.progress = 0.0
        self.active_id = mission_id
        return m

    def pause(self) -> None:
        m = self._active()
        if m:
            m.status = MissionStatus.PAUSED

    def resume(self) -> None:
        m = self._active()
        if m:
            m.status = MissionStatus.RUNNING

    def abort(self) -> None:
        m = self._active()
        if m:
            m.status = MissionStatus.ABORTED

    def emergency_stop(self) -> MissionItem:
        self.abort()
        return MissionItem(command=MissionCommand.EMERGENCY_STOP)

    def add_waypoint(self, mission_id: str, wp: Waypoint) -> Mission:
        m = self.missions[mission_id]
        m.items.append(MissionItem(command=MissionCommand.WAYPOINT, waypoint=wp))
        m.items.sort(key=lambda it: -(it.waypoint.priority if it.waypoint else 0))
        return m

    def remove_waypoint(self, mission_id: str, waypoint_id: str) -> Mission:
        m = self.missions[mission_id]
        m.items = [
            it for it in m.items if not (it.waypoint and it.waypoint.id == waypoint_id)
        ]
        return m

    def enqueue(self, mission_id: str) -> None:
        if mission_id not in self.queue:
            self.queue.append(mission_id)

    def status(self) -> Dict[str, Any]:
        m = self._active()
        return {
            "active": m.to_dict() if m else None,
            "queue": list(self.queue),
            "missions": [mm.to_dict() for mm in self.missions.values()],
        }

    def save(self, mission_id: str, path: Optional[Path] = None) -> Path:
        m = self.missions[mission_id]
        out = path or (self.storage_dir / f"{m.name}_{m.id[:8]}.json")
        out.write_text(json.dumps(m.to_dict(), indent=2), encoding="utf-8")
        return out

    def load(self, path: Path) -> Mission:
        data = json.loads(path.read_text(encoding="utf-8"))
        items: List[MissionItem] = []
        for raw in data.get("items", []):
            wp = None
            if raw.get("waypoint"):
                w = raw["waypoint"]
                wp = Waypoint(
                    x=w["x"],
                    y=w["y"],
                    z=w["z"],
                    yaw=w.get("yaw", 0.0),
                    priority=w.get("priority", 0),
                    id=w.get("id", str(uuid.uuid4())),
                )
            items.append(
                MissionItem(
                    command=MissionCommand(raw["command"]),
                    waypoint=wp,
                    params=raw.get("params") or {},
                )
            )
        m = Mission(
            name=data.get("name", "loaded"),
            items=items,
            id=data.get("id", str(uuid.uuid4())),
            status=MissionStatus(data.get("status", MissionStatus.IDLE.value)),
            progress=float(data.get("progress", 0.0)),
            created_at=float(data.get("created_at", time.time())),
        )
        self.missions[m.id] = m
        return m

    def _active(self) -> Optional[Mission]:
        return self.missions.get(self.active_id) if self.active_id else None
