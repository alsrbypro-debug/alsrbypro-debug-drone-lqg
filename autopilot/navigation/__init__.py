"""Phase 8 — autonomous navigation: planning, avoidance, geofence, RTL."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple
import math


@dataclass
class Pose3D:
    x: float
    y: float
    z: float = 0.0
    yaw: float = 0.0


# Back-compat alias
Pose2D = Pose3D


@dataclass
class Obstacle:
    x: float
    y: float
    radius: float
    z_min: float = 0.0
    z_max: float = 50.0
    name: str = ""


@dataclass
class Trajectory:
    points: List[Pose3D]
    kind: str = "global"

    def to_dict(self) -> Dict[str, Any]:
        return {
            "kind": self.kind,
            "points": [{"x": p.x, "y": p.y, "z": p.z, "yaw": p.yaw} for p in self.points],
        }


def distance(a: Pose3D, b: Pose3D) -> float:
    return math.sqrt((a.x - b.x) ** 2 + (a.y - b.y) ** 2 + (a.z - b.z) ** 2)


class GlobalPlanner:
    """Waypoint / straight-line global planner."""

    def plan(self, start: Pose3D, goal: Pose3D, steps: int = 25) -> Trajectory:
        pts: List[Pose3D] = []
        for i in range(steps + 1):
            t = i / steps
            yaw = start.yaw + (goal.yaw - start.yaw) * t
            pts.append(
                Pose3D(
                    x=start.x + (goal.x - start.x) * t,
                    y=start.y + (goal.y - start.y) * t,
                    z=start.z + (goal.z - start.z) * t,
                    yaw=yaw,
                )
            )
        return Trajectory(points=pts, kind="global")

    def plan_waypoints(self, start: Pose3D, waypoints: List[Pose3D], steps_per_leg: int = 15) -> Trajectory:
        if not waypoints:
            return Trajectory(points=[start], kind="global")
        pts = [start]
        cur = start
        for wp in waypoints:
            leg = self.plan(cur, wp, steps=steps_per_leg).points[1:]
            pts.extend(leg)
            cur = wp
        return Trajectory(points=pts, kind="global")


class TrajectorySmoother:
    def smooth(self, traj: Trajectory, alpha: float = 0.35, passes: int = 2) -> Trajectory:
        pts = list(traj.points)
        if len(pts) < 3:
            return traj
        for _ in range(passes):
            out = [pts[0]]
            for i in range(1, len(pts) - 1):
                prev, cur, nxt = pts[i - 1], pts[i], pts[i + 1]
                out.append(
                    Pose3D(
                        x=(1 - alpha) * cur.x + alpha * 0.5 * (prev.x + nxt.x),
                        y=(1 - alpha) * cur.y + alpha * 0.5 * (prev.y + nxt.y),
                        z=(1 - alpha) * cur.z + alpha * 0.5 * (prev.z + nxt.z),
                        yaw=cur.yaw,
                    )
                )
            out.append(pts[-1])
            pts = out
        return Trajectory(points=pts, kind="smoothed")


class LocalPlanner:
    """Reactive local planner with obstacle avoidance."""

    def __init__(self, safety_margin: float = 1.2) -> None:
        self.safety_margin = safety_margin

    def step(self, current: Pose3D, goal: Pose3D, obstacles: List[Obstacle]) -> Pose3D:
        dx, dy, dz = goal.x - current.x, goal.y - current.y, goal.z - current.z
        for obs in obstacles:
            d = math.hypot(current.x - obs.x, current.y - obs.y)
            limit = obs.radius + self.safety_margin
            if d < limit and obs.z_min <= current.z <= obs.z_max:
                ox, oy = current.x - obs.x, current.y - obs.y
                n = math.hypot(ox, oy) or 1.0
                # push out + tangential slide
                dx += (ox / n) * (limit - d) * 2.0
                dy += (oy / n) * (limit - d) * 2.0
                dx += (-oy / n) * 0.3
                dy += (ox / n) * 0.3
        scale = 0.25
        return Pose3D(
            x=current.x + dx * scale,
            y=current.y + dy * scale,
            z=current.z + dz * scale,
            yaw=goal.yaw,
        )


class CollisionPredictor:
    def time_to_collision(
        self,
        pos: Pose3D,
        vel: Tuple[float, float, float],
        obstacles: List[Obstacle],
        horizon_s: float = 5.0,
    ) -> Optional[float]:
        best = None
        for obs in obstacles:
            # 2D relative motion approximation
            rx, ry = obs.x - pos.x, obs.y - pos.y
            vx, vy = vel[0], vel[1]
            a = vx * vx + vy * vy
            if a < 1e-9:
                continue
            b = -2 * (rx * vx + ry * vy)
            c = rx * rx + ry * ry - (obs.radius + 0.5) ** 2
            disc = b * b - 4 * a * c
            if disc < 0:
                continue
            t = (-b - math.sqrt(disc)) / (2 * a)
            if 0 < t < horizon_s:
                best = t if best is None else min(best, t)
        return best


class Geofence:
    def __init__(self, x_min: float, x_max: float, y_min: float, y_max: float, z_max: float) -> None:
        self.x_min, self.x_max = x_min, x_max
        self.y_min, self.y_max = y_min, y_max
        self.z_max = z_max
        self.no_fly: List[Obstacle] = []

    def add_no_fly(self, zone: Obstacle) -> None:
        self.no_fly.append(zone)

    def contains(self, p: Pose3D) -> bool:
        if not (
            self.x_min <= p.x <= self.x_max
            and self.y_min <= p.y <= self.y_max
            and 0 <= p.z <= self.z_max
        ):
            return False
        for z in self.no_fly:
            if math.hypot(p.x - z.x, p.y - z.y) <= z.radius and z.z_min <= p.z <= z.z_max:
                return False
        return True

    def clamp(self, p: Pose3D) -> Pose3D:
        return Pose3D(
            x=min(max(p.x, self.x_min), self.x_max),
            y=min(max(p.y, self.y_min), self.y_max),
            z=min(max(p.z, 0.0), self.z_max),
            yaw=p.yaw,
        )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "bounds": [self.x_min, self.x_max, self.y_min, self.y_max, self.z_max],
            "no_fly": [
                {"x": z.x, "y": z.y, "radius": z.radius, "name": z.name} for z in self.no_fly
            ],
        }


class NavigationStack:
    def __init__(self) -> None:
        self.global_planner = GlobalPlanner()
        self.smoother = TrajectorySmoother()
        self.local_planner = LocalPlanner()
        self.collision = CollisionPredictor()
        self.geofence = Geofence(-40, 40, -40, 40, 30)
        self.home = Pose3D(0.0, 0.0, 0.0)
        self.obstacles: List[Obstacle] = []
        self.active_traj: Optional[Trajectory] = None
        self.traj_index = 0

    def set_home(self, pose: Pose3D) -> None:
        self.home = pose

    def add_obstacle(self, obs: Obstacle) -> None:
        self.obstacles.append(obs)

    def clear_obstacles(self) -> None:
        self.obstacles.clear()

    def plan_to(self, start: Pose3D, goal: Pose3D) -> Trajectory:
        goal = self.geofence.clamp(goal)
        raw = self.global_planner.plan(start, goal)
        self.active_traj = self.smoother.smooth(raw)
        self.traj_index = 0
        return self.active_traj

    def plan_mission(self, start: Pose3D, waypoints: List[Pose3D]) -> Trajectory:
        wps = [self.geofence.clamp(w) for w in waypoints]
        raw = self.global_planner.plan_waypoints(start, wps)
        self.active_traj = self.smoother.smooth(raw)
        self.traj_index = 0
        return self.active_traj

    def next_setpoint(self, current: Pose3D) -> Pose3D:
        """
        Return the absolute trajectory waypoint the controller should track.

        Previously returned a tiny local blend and advanced the index even when
        the drone never moved — that made xref≈0 and the aircraft appear stuck.
        """
        if not self.active_traj or not self.active_traj.points:
            return current
        if self.traj_index >= len(self.active_traj.points):
            return self.active_traj.points[-1]
        target = self.active_traj.points[self.traj_index]
        # Soft obstacle bias without collapsing the setpoint to "near current"
        biased = self.local_planner.step(current, target, self.obstacles)
        # Blend: mostly absolute target, small avoidance nudge
        sp = Pose3D(
            x=0.85 * target.x + 0.15 * biased.x,
            y=0.85 * target.y + 0.15 * biased.y,
            z=target.z,
            yaw=target.yaw,
        )
        sp = self.geofence.clamp(sp)
        if distance(current, target) < 0.85:
            self.traj_index = min(self.traj_index + 1, len(self.active_traj.points) - 1)
        return sp

    def return_home(self, current: Pose3D) -> Trajectory:
        return self.plan_to(current, Pose3D(self.home.x, self.home.y, max(2.0, current.z)))

    def emergency_landing(self, current: Pose3D) -> Trajectory:
        return self.plan_to(current, Pose3D(current.x, current.y, 0.05))

    def safe_landing(self, current: Pose3D) -> Pose3D:
        return Pose3D(current.x, current.y, 0.0, current.yaw)

    def predict_collision(self, current: Pose3D, vel: Tuple[float, float, float]) -> Optional[float]:
        return self.collision.time_to_collision(current, vel, self.obstacles)

    def status(self) -> Dict[str, Any]:
        return {
            "home": {"x": self.home.x, "y": self.home.y, "z": self.home.z},
            "geofence": self.geofence.to_dict(),
            "obstacles": [
                {"x": o.x, "y": o.y, "radius": o.radius, "name": o.name} for o in self.obstacles
            ],
            "trajectory": self.active_traj.to_dict() if self.active_traj else None,
            "traj_index": self.traj_index,
        }


# Back-compat names used by earlier scaffolding
SimplePathPlanner = GlobalPlanner
LocalAvoidancePlanner = LocalPlanner
