"""求助/SOS 动态救援状态机与离线杭州医院查询辅助。"""

from __future__ import annotations

import csv
import gzip
import heapq
import json
import math
import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Literal

import shapely
from shapely.geometry import Point as ShapelyPoint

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
_FEATURES_GZ_PATH = Path(__file__).resolve().parents[3] / "data" / "hangzhou" / "features.csv.gz"
_DISTRICT_CENTERS: dict[str, tuple[float, float]] = {
    "拱墅区": (120.132773, 30.308495),
    "上城区": (120.173, 30.249),
    "西湖区": (120.123, 30.261),
    "滨江区": (120.211, 30.208),
}
_ROUTABLE_ROAD_KINDS = frozenset(
    {
        "footway",
        "path",
        "pedestrian",
        "living_street",
        "residential",
        "service",
        "unclassified",
        "tertiary",
        "secondary",
        "primary",
        "crossing",
    }
)
_DRIVABLE_ROAD_KINDS = frozenset(
    {
        "motorway",
        "motorway_link",
        "trunk",
        "trunk_link",
        "primary",
        "primary_link",
        "secondary",
        "secondary_link",
        "tertiary",
        "tertiary_link",
        "unclassified",
        "residential",
        "living_street",
        "service",
        "road",
    }
)
_ROAD_GRAPH_CACHE: dict[str, dict[tuple[float, float], dict[tuple[float, float], float]]] = {}


def _load_local_road_graph(
    district: str,
    radius_m: float = 3200.0,
    *,
    mode: Literal["walk", "drive"] = "walk",
) -> dict[tuple[float, float], dict[tuple[float, float], float]]:
    """从本地离线 features.csv.gz 构建连通路网图（walk 按单区步道，drive 跨四城区含桥梁车行道）。"""
    cache_key = "drive:all" if mode == "drive" else f"walk:{district}"
    cached = _ROAD_GRAPH_CACHE.get(cache_key)
    if cached is not None:
        return cached
    if not _FEATURES_GZ_PATH.is_file():
        return {}
    center_ll = _DISTRICT_CENTERS.get(district)
    if mode == "walk" and center_ll is None:
        return {}
    csv.field_size_limit(10_000_000)
    area = None
    if mode == "walk" and center_ll is not None:
        center_pt = lonlat_to_metric(*center_ll)
        area = ShapelyPoint(float(center_pt.x), float(center_pt.y)).buffer(radius_m)
    allowed_kinds = _DRIVABLE_ROAD_KINDS if mode == "drive" else _ROUTABLE_ROAD_KINDS
    raw_graph: dict[tuple[float, float], dict[tuple[float, float], float]] = {}
    with gzip.open(_FEATURES_GZ_PATH, "rt", encoding="utf-8") as src:
        for layer, d, _, _, _name, kind, tags_raw, _, hexgeom in csv.reader(src):
            if layer != "road" or kind not in allowed_kinds:
                continue
            if mode == "walk" and d != district:
                continue
            geom = shapely.from_wkb(hexgeom)
            if area is not None and not geom.intersects(area):
                continue
            tags = json.loads(tags_raw) if tags_raw else {}
            if mode == "drive":
                if tags.get("access") in ("private", "no"):
                    continue
            else:
                if tags.get("access") in ("private", "no", "customers") or tags.get("foot") in ("no", "private"):
                    continue
            lines = geom.geoms if hasattr(geom, "geoms") else [geom]
            for line in lines:
                coords = list(line.coords)
                for a, b in zip(coords, coords[1:], strict=False):
                    pa = (round(float(a[0]), 1), round(float(a[1]), 1)) if mode == "drive" else (float(a[0]), float(a[1]))
                    pb = (round(float(b[0]), 1), round(float(b[1]), 1)) if mode == "drive" else (float(b[0]), float(b[1]))
                    if pa == pb:
                        continue
                    w = math.hypot(pb[0] - pa[0], pb[1] - pa[1])
                    raw_graph.setdefault(pa, {})[pb] = w
                    raw_graph.setdefault(pb, {})[pa] = w

    # 仅保留最大连通分量，防止起终点落入孤立短段
    seen: set[tuple[float, float]] = set()
    best_comp: set[tuple[float, float]] = set()
    for node in raw_graph:
        if node in seen:
            continue
        comp: set[tuple[float, float]] = {node}
        stack = [node]
        while stack:
            u = stack.pop()
            for v in raw_graph[u]:
                if v not in comp:
                    comp.add(v)
                    stack.append(v)
        seen.update(comp)
        if len(comp) > len(best_comp):
            best_comp = comp

    graph = {n: {v: w for v, w in raw_graph[n].items() if v in best_comp} for n in best_comp}
    _ROAD_GRAPH_CACHE[cache_key] = graph
    return graph


def _closest_point_on_segment(
    pt: tuple[float, float], a: tuple[float, float], b: tuple[float, float]
) -> tuple[float, float]:
    dx, dy = b[0] - a[0], b[1] - a[1]
    len2 = dx * dx + dy * dy
    if len2 <= 1e-6:
        return a
    t = max(0.0, min(1.0, ((pt[0] - a[0]) * dx + (pt[1] - a[1]) * dy) / len2))
    return (a[0] + t * dx, a[1] + t * dy)


def compute_local_road_route(
    district: str,
    origin_xy: tuple[float, float],
    dest_xy: tuple[float, float],
    *,
    max_snap_m: float = 1200.0,
    mode: Literal["walk", "drive"] = "walk",
) -> list[tuple[float, float]] | None:
    """使用 A* 在本地 EPSG:4549 路网图中计算起终点之间的道路折线（消除首尾 180° 折返）。"""
    graph = _load_local_road_graph(district, mode=mode)
    if not graph:
        return None
    start = min(graph, key=lambda p: math.hypot(p[0] - origin_xy[0], p[1] - origin_xy[1]))
    goal = min(graph, key=lambda p: math.hypot(p[0] - dest_xy[0], p[1] - dest_xy[1]))
    if math.hypot(start[0] - origin_xy[0], start[1] - origin_xy[1]) > max_snap_m:
        return None
    if math.hypot(goal[0] - dest_xy[0], goal[1] - dest_xy[1]) > max_snap_m:
        return None
    if start == goal:
        return [origin_xy, dest_xy]

    g_cost: dict[tuple[float, float], float] = {start: 0.0}
    prev: dict[tuple[float, float], tuple[float, float]] = {}
    pq: list[tuple[float, float, tuple[float, float]]] = [
        (math.hypot(start[0] - goal[0], start[1] - goal[1]), 0.0, start)
    ]
    while pq:
        _, cost, u = heapq.heappop(pq)
        if u == goal:
            break
        if cost > g_cost[u]:
            continue
        for v, w in graph[u].items():
            nc = cost + w
            if nc < g_cost.get(v, math.inf):
                g_cost[v] = nc
                prev[v] = u
                heapq.heappush(pq, (nc + math.hypot(v[0] - goal[0], v[1] - goal[1]), nc, v))

    if goal not in g_cost:
        return None
    path: list[tuple[float, float]] = [goal]
    while path[-1] != start:
        path.append(prev[path[-1]])
    path.reverse()
    # 消除首尾 180° 折返
    if len(path) >= 2:
        proj_s = _closest_point_on_segment(origin_xy, path[0], path[1])
        if math.hypot(proj_s[0] - path[0][0], proj_s[1] - path[0][1]) > 1.0 and math.hypot(
            proj_s[0] - path[1][0], proj_s[1] - path[1][1]
        ) > 0.5:
            path[0] = proj_s
    if len(path) >= 2:
        proj_e = _closest_point_on_segment(dest_xy, path[-2], path[-1])
        if math.hypot(proj_e[0] - path[-1][0], proj_e[1] - path[-1][1]) > 1.0 and math.hypot(
            proj_e[0] - path[-2][0], proj_e[1] - path[-2][1]
        ) > 0.5:
            path[-1] = proj_e
    if math.hypot(path[0][0] - origin_xy[0], path[0][1] - origin_xy[1]) > 1.0:
        path.insert(0, origin_xy)
    if math.hypot(path[-1][0] - dest_xy[0], path[-1][1] - dest_xy[1]) > 1.0:
        path.append(dest_xy)
    return path if len(path) >= 2 else None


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
        district = str(item.get("district") or "")
        if district not in _DISTRICT_CENTERS:
            continue
        lon = float(item["lon"])
        lat = float(item["lat"])
        pt = lonlat_to_metric(lon, lat)
        records.append(
            HospitalRecord(
                id=str(item["id"]),
                name=str(item["name"]),
                district=district,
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
            self.message = f"已指派网格员{worker_name}骑电动车赶往现场，汇合后打车送往{destination_name}"
        else:
            self.message = f"已指派网格员{worker_name}骑电动车赶往现场，汇合后护送回家"

    def advance(
        self, step_seconds: float, sim_time: datetime
    ) -> tuple[tuple[float, float] | None, tuple[float, float] | None, bool]:
        """推进一次救援步进，返回 (老人新坐标或None, 网格员新坐标或None, 阶段是否变化)。"""
        if not self.moving:
            return None, None, False
        met_worker = False
        if self.phase == "waiting_worker":
            step_m = WORKER_APPROACH_SPEED_MPS * max(0.0, step_seconds)
            route = self.approach_route
            new_w, tail, _rem, arrived = advance_along_polyline(route, step_m)
            self.worker_xy = new_w
            self.approach_route = tail
            if arrived:
                # 只扣除抵达汇合半径的耗时，剩余时间按护送或送医速度继续前进。
                approach_m = max(0.0, polyline_length_m(route) - RESCUE_ARRIVE_RADIUS_M)
                step_seconds -= approach_m / WORKER_APPROACH_SPEED_MPS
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
                if step_seconds <= 0:
                    return self.elder_xy, self.worker_xy, True
                met_worker = True
            else:
                return None, self.worker_xy, False

        if self.phase == "escorting_home":
            step_m = ESCORT_WALK_SPEED_MPS * max(0.0, step_seconds)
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
            return self.elder_xy, self.worker_xy, met_worker

        if self.phase == "taxi_to_hospital":
            step_m = TAXI_SPEED_MPS * max(0.0, step_seconds)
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
            return self.elder_xy, self.worker_xy, met_worker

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
