"""求助/SOS 动态救援状态机与离线杭州医院查询辅助。"""

from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Literal

from app.constants import (
    ESCORT_WALK_SPEED_MPS,
    RESCUE_ARRIVE_RADIUS_M,
    TAXI_SPEED_MPS,
    WORKER_APPROACH_SPEED_MPS,
)
from app.schemas import (
    AssistType,
    GeoJSONFeature,
    GeoJSONFeatureCollection,
    GeoJSONGeometry,
    NearestHospitalItem,
    RescuePhase,
    RescueStateOut,
)
from app.spatial import lonlat_to_metric, metric_to_lonlat

_HOSPITALS_PATH = Path(__file__).resolve().parents[3] / "data" / "hangzhou" / "hospitals.json"


@dataclass(frozen=True)
class HospitalRecord:
    """内存医院条目（预投影至 EPSG:4549 便于米制最近邻查询）。"""

    id: str
    name: str
    district: str
    address: str
    kind: str
    source: str
    lon: float
    lat: float
    x: float
    y: float


_HOSPITAL_CACHE: list[HospitalRecord] | None = None


def load_local_hospitals() -> list[HospitalRecord]:
    """加载 data/hangzhou/hospitals.json（带模块级缓存，若文件尚未生成则返回空列表）。"""
    global _HOSPITAL_CACHE
    if _HOSPITAL_CACHE is not None:
        return _HOSPITAL_CACHE
    if not _HOSPITALS_PATH.is_file():
        return []
    raw = json.loads(_HOSPITALS_PATH.read_text(encoding="utf-8"))
    records: list[HospitalRecord] = []
    for item in raw:
        lon = float(item["lon"])
        lat = float(item["lat"])
        pt = lonlat_to_metric(lon, lat)
        records.append(
            HospitalRecord(
                id=str(item["id"]),
                name=str(item["name"]),
                district=str(item.get("district") or ""),
                address=str(item.get("address") or ""),
                kind=str(item.get("kind") or "医院"),
                source=str(item.get("source") or "osm"),
                lon=lon,
                lat=lat,
                x=float(pt.x),
                y=float(pt.y),
            )
        )
    _HOSPITAL_CACHE = records
    return records


def clear_hospital_cache() -> None:
    """测试或重新生成医院数据后清空缓存。"""
    global _HOSPITAL_CACHE
    _HOSPITAL_CACHE = None


def query_local_hospitals_bbox(west: float, south: float, east: float, north: float, zoom: int) -> GeoJSONFeatureCollection:
    """按视窗与缩放级别过滤本地医院 POI（zoom < 13 返回空集合）。"""
    if zoom < 13:
        return GeoJSONFeatureCollection(features=[])
    features: list[GeoJSONFeature] = []
    for h in load_local_hospitals():
        if west <= h.lon <= east and south <= h.lat <= north:
            features.append(
                GeoJSONFeature(
                    id=h.id,
                    geometry=GeoJSONGeometry(type="Point", coordinates=[h.lon, h.lat]),
                    properties={
                        "id": h.id,
                        "name": h.name,
                        "district": h.district,
                        "address": h.address,
                        "kind": h.kind,
                        "category": "hospital",
                        "source": h.source,
                    },
                )
            )
            if len(features) >= 200:
                break
    return GeoJSONFeatureCollection(features=features)


_EMERGENCY_KINDS = frozenset({"综合医院", "中医院"})
_NON_EMERGENCY_NAME_RE = re.compile(
    r"美容|整形|口腔|牙科|眼科|皮肤|医美|妇产|妇幼|儿童|精神|心理|耳鼻喉|康复|肛肠|生殖|不孕|植发|体检|月子|护理|宠物|兽医"
)


def is_emergency_suitable_hospital(name: str, kind: str) -> bool:
    """判断医院是否适合老年人紧急 SOS 送医（优先综合医院与中医院，排除医美/专科/妇幼/儿童等）。"""
    return kind in _EMERGENCY_KINDS and _NON_EMERGENCY_NAME_RE.search(name) is None


def query_local_nearest_hospitals(
    lon: float, lat: float, limit: int = 3, *, emergency_only: bool = False
) -> list[NearestHospitalItem]:
    """在 EPSG:4549 平面坐标系下按直线距离检索最近医院。"""
    origin = lonlat_to_metric(lon, lat)
    ox, oy = float(origin.x), float(origin.y)
    all_records = load_local_hospitals()
    pool = (
        [h for h in all_records if is_emergency_suitable_hospital(h.name, h.kind)]
        if emergency_only
        else all_records
    )
    if not pool:
        pool = all_records
    ranked: list[tuple[float, HospitalRecord]] = [(math.hypot(h.x - ox, h.y - oy), h) for h in pool]
    ranked.sort(key=lambda item: item[0])
    return [
        NearestHospitalItem(
            id=h.id,
            name=h.name,
            district=h.district,
            address=h.address,
            kind=h.kind,
            lon=h.lon,
            lat=h.lat,
            distance_m=round(dist, 1),
        )
        for dist, h in ranked[: max(1, min(limit, 20))]
    ]


def polyline_length_m(coords: list[tuple[float, float]]) -> float:
    """计算 EPSG:4549 折线总长度（米）。"""
    total = 0.0
    for i in range(1, len(coords)):
        total += math.hypot(coords[i][0] - coords[i - 1][0], coords[i][1] - coords[i - 1][1])
    return total


def build_interpolated_route(origin: tuple[float, float], dest: tuple[float, float], segments: int = 10) -> list[tuple[float, float]]:
    """无路网折线可用时生成均匀插值路径。"""
    dist = math.hypot(dest[0] - origin[0], dest[1] - origin[1])
    if dist < 1.0:
        return [origin, dest]
    steps = max(2, min(segments, int(dist // 120) + 2))
    return [
        (
            origin[0] + (dest[0] - origin[0]) * (i / steps),
            origin[1] + (dest[1] - origin[1]) * (i / steps),
        )
        for i in range(steps + 1)
    ]


def advance_along_polyline(
    coords: list[tuple[float, float]], step_m: float
) -> tuple[tuple[float, float], list[tuple[float, float]], float, bool]:
    """沿折线前进 step_m 米，返回 (新位置, 剩余折线, 剩余距离, 是否到达终点)。"""
    if not coords:
        return (0.0, 0.0), [], 0.0, True
    if len(coords) == 1:
        return coords[0], coords, 0.0, True
    remaining = max(0.0, step_m)
    idx = 0
    while idx < len(coords) - 1:
        ax, ay = coords[idx]
        bx, by = coords[idx + 1]
        seg_len = math.hypot(bx - ax, by - ay)
        if seg_len <= 1e-6:
            idx += 1
            continue
        if remaining >= seg_len:
            remaining -= seg_len
            idx += 1
        else:
            ratio = remaining / seg_len
            nx = ax + (bx - ax) * ratio
            ny = ay + (by - ay) * ratio
            tail = [(nx, ny), *coords[idx + 1 :]]
            rem_m = polyline_length_m(tail)
            return (nx, ny), tail, rem_m, rem_m <= RESCUE_ARRIVE_RADIUS_M
    end = coords[-1]
    return end, [end], 0.0, True


class RescueStateMachine:
    """单个老人的求助/SOS 动态救援状态机（支持护送回家与打车送医两套流程）。"""

    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self.phase: RescuePhase = "none"
        self.assist_type: AssistType = "none"
        self.worker_id: int | None = None
        self.worker_name: str | None = None
        self.worker_xy: tuple[float, float] | None = None
        self.elder_xy: tuple[float, float] | None = None
        self.destination_type: Literal["home", "hospital"] | None = None
        self.destination_name: str | None = None
        self.destination_xy: tuple[float, float] | None = None
        self.transport: Literal["walk", "taxi"] | None = None
        self.approach_route: list[tuple[float, float]] = []
        self.transport_route: list[tuple[float, float]] = []
        self.completed_at: datetime | None = None
        self.message: str | None = None

    @property
    def active(self) -> bool:
        return self.phase != "none"

    @property
    def moving(self) -> bool:
        return self.phase in ("waiting_worker", "escorting_home", "taxi_to_hospital")

    @property
    def overrides_route(self) -> bool:
        """一旦触发求助/SOS，不再沿原 demo_points 路线继续前进。"""
        return self.phase != "none"

    def start(
        self,
        *,
        assist_type: Literal["normal", "sos"],
        elder_xy: tuple[float, float],
        worker_id: int,
        worker_name: str,
        worker_xy: tuple[float, float],
        destination_type: Literal["home", "hospital"],
        destination_name: str,
        destination_xy: tuple[float, float],
        approach_route: list[tuple[float, float]] | None = None,
        transport_route: list[tuple[float, float]] | None = None,
    ) -> None:
        self.phase = "waiting_worker"
        self.assist_type = assist_type
        self.worker_id = worker_id
        self.worker_name = worker_name
        self.worker_xy = worker_xy
        self.elder_xy = elder_xy
        self.destination_type = destination_type
        self.destination_name = destination_name
        self.destination_xy = destination_xy
        self.transport = "taxi" if assist_type == "sos" else "walk"
        self.approach_route = (
            list(approach_route) if approach_route and len(approach_route) >= 2 else build_interpolated_route(worker_xy, elder_xy)
        )
        self.transport_route = (
            list(transport_route)
            if transport_route and len(transport_route) >= 2
            else build_interpolated_route(elder_xy, destination_xy)
        )
        self.completed_at = None
        if assist_type == "sos":
            self.message = f"已指派网格员{worker_name}赶往现场，汇合后打车送往{destination_name}"
        else:
            self.message = f"已指派网格员{worker_name}赶往现场，汇合后护送回家"

    def advance(
        self, step_seconds: float, sim_time: datetime
    ) -> tuple[tuple[float, float] | None, tuple[float, float] | None, bool]:
        """推进一次救援步进，返回 (老人新坐标或None, 网格员新坐标或None, 阶段是否变化)。"""
        if not self.moving:
            return None, None, False
        if self.phase == "waiting_worker":
            step_m = WORKER_APPROACH_SPEED_MPS * max(1.0, step_seconds)
            new_w, tail, _rem, arrived = advance_along_polyline(self.approach_route, step_m)
            self.worker_xy = new_w
            self.approach_route = tail
            if arrived:
                if self.elder_xy is not None:
                    self.worker_xy = self.elder_xy
                if self.assist_type == "sos":
                    self.phase = "taxi_to_hospital"
                    self.transport = "taxi"
                    self.message = f"已与{self.worker_name}汇合，正在打车前往{self.destination_name}"
                else:
                    self.phase = "escorting_home"
                    self.transport = "walk"
                    self.message = f"网格员{self.worker_name}已汇合，正在护送回家"
                return self.elder_xy, self.worker_xy, True
            return None, self.worker_xy, False

        if self.phase == "escorting_home":
            step_m = ESCORT_WALK_SPEED_MPS * max(1.0, step_seconds)
            new_pt, tail, _rem, arrived = advance_along_polyline(self.transport_route, step_m)
            self.elder_xy = new_pt
            self.worker_xy = new_pt
            self.transport_route = tail
            if arrived:
                if self.destination_xy is not None:
                    self.elder_xy = self.destination_xy
                    self.worker_xy = self.destination_xy
                self.phase = "completed_home"
                self.completed_at = sim_time
                self.message = f"已由{self.worker_name}护送回家"
                return self.elder_xy, self.worker_xy, True
            return self.elder_xy, self.worker_xy, False

        if self.phase == "taxi_to_hospital":
            step_m = TAXI_SPEED_MPS * max(1.0, step_seconds)
            new_pt, tail, _rem, arrived = advance_along_polyline(self.transport_route, step_m)
            self.elder_xy = new_pt
            self.worker_xy = new_pt
            self.transport_route = tail
            if arrived:
                if self.destination_xy is not None:
                    self.elder_xy = self.destination_xy
                    self.worker_xy = self.destination_xy
                self.phase = "arrived_hospital"
                self.completed_at = sim_time
                self.message = f"已抵达{self.destination_name}"
                return self.elder_xy, self.worker_xy, True
            return self.elder_xy, self.worker_xy, False

        return None, None, False

    def _current_route_and_speed(self) -> tuple[list[tuple[float, float]], float]:
        if self.phase == "waiting_worker":
            return self.approach_route, WORKER_APPROACH_SPEED_MPS
        if self.phase == "escorting_home":
            return self.transport_route, ESCORT_WALK_SPEED_MPS
        if self.phase == "taxi_to_hospital":
            return self.transport_route, TAXI_SPEED_MPS
        return [], 0.0

    def to_schema(self) -> RescueStateOut:
        if self.phase == "none":
            return RescueStateOut()
        w_lon, w_lat = metric_to_lonlat(*self.worker_xy) if self.worker_xy is not None else (None, None)
        d_lon, d_lat = metric_to_lonlat(*self.destination_xy) if self.destination_xy is not None else (None, None)
        active_route, speed = self._current_route_and_speed()
        route_coords = [[round(p[0], 6), round(p[1], 6)] for p in (metric_to_lonlat(x, y) for x, y in active_route)]
        rem_m: float | None = None
        eta_s: int | None = None
        if active_route and speed > 0:
            rem_m = round(polyline_length_m(active_route), 1)
            eta_s = max(1, int(math.ceil(rem_m / speed)))
        elif self.phase in ("completed_home", "arrived_hospital"):
            rem_m = 0.0
            eta_s = 0
        return RescueStateOut(
            phase=self.phase,
            assist_type=self.assist_type,
            worker_id=self.worker_id,
            worker_name=self.worker_name,
            worker_lon=round(w_lon, 6) if w_lon is not None else None,
            worker_lat=round(w_lat, 6) if w_lat is not None else None,
            destination_type=self.destination_type,
            destination_name=self.destination_name,
            destination_lon=round(d_lon, 6) if d_lon is not None else None,
            destination_lat=round(d_lat, 6) if d_lat is not None else None,
            transport=self.transport,
            eta_seconds=eta_s,
            remaining_m=rem_m,
            route_coords=route_coords,
            completed_at=self.completed_at,
            message=self.message,
        )

    def to_dict(self) -> dict[str, Any]:
        return self.to_schema().model_dump(mode="json")
