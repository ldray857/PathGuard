"""基于杭州 OSM 路网（EPSG:4549）的驾车与步行最短路径规划。

用于在 PostGIS 实库（查询 `hangzhou_osm.road` 视窗切片）与 Mock 离线模式
（惰性读取 `data/hangzhou/features.csv.gz`）中为 SOS 打车送医、护送回家与
网格员赶往现场生成真实沿路网折线。
"""

from __future__ import annotations

import csv
import gzip
import heapq
import json
import math
from collections.abc import Iterable
from pathlib import Path
from typing import Literal

import shapely
from shapely.geometry.base import BaseGeometry

XY = tuple[float, float]
RouteMode = Literal["drive", "walk"]

_FEATURES_PATH = Path(__file__).resolve().parents[3] / "data" / "hangzhou" / "features.csv.gz"

# 驾车送医权重：优先主次干道与城市支路，保留桥梁跨河通行，
# 将公园步道/人行道作为高代价末梢接驳段，避免老人身处公园或医院院内时断路。
DRIVE_WEIGHTS: dict[str, float] = {
    "primary": 1.0,
    "primary_link": 1.0,
    "secondary": 1.05,
    "secondary_link": 1.05,
    "tertiary": 1.10,
    "tertiary_link": 1.10,
    "trunk": 1.15,
    "trunk_link": 1.15,
    "motorway": 1.15,
    "motorway_link": 1.15,
    "unclassified": 1.20,
    "residential": 1.20,
    "living_street": 1.25,
    "road": 1.20,
    "service": 1.55,
    "pedestrian": 3.50,
    "footway": 3.50,
    "path": 3.50,
    "cycleway": 3.50,
    "crossing": 3.50,
}

# 步行/护送权重：优先步道、居住区路与城市支路，排除封闭快速路与高速。
WALK_WEIGHTS: dict[str, float] = {
    "footway": 1.0,
    "pedestrian": 1.0,
    "path": 1.0,
    "living_street": 1.0,
    "residential": 1.0,
    "crossing": 1.0,
    "cycleway": 1.05,
    "unclassified": 1.10,
    "tertiary": 1.10,
    "tertiary_link": 1.10,
    "service": 1.15,
    "secondary": 1.25,
    "secondary_link": 1.25,
    "primary": 1.30,
    "primary_link": 1.30,
    "steps": 1.40,
    "road": 1.20,
}

DRIVE_ROAD_CATEGORIES: tuple[str, ...] = tuple(DRIVE_WEIGHTS.keys())
WALK_ROAD_CATEGORIES: tuple[str, ...] = tuple(WALK_WEIGHTS.keys())

_LOCAL_ROADS_CACHE: list[tuple[str, tuple[float, float, float, float], bytes]] | None = None


def attach_endpoints(path: list[XY], origin: XY, dest: XY) -> list[XY]:
    """将起终点平滑接入路网折线两端并去重相邻重合点。"""
    pts = list(path)
    if not pts:
        return [origin, dest]
    if math.hypot(origin[0] - pts[0][0], origin[1] - pts[0][1]) > 1.0:
        pts.insert(0, origin)
    if math.hypot(dest[0] - pts[-1][0], dest[1] - pts[-1][1]) > 1.0:
        pts.append(dest)
    dedup: list[XY] = [pts[0]]
    for pt in pts[1:]:
        if math.hypot(pt[0] - dedup[-1][0], pt[1] - dedup[-1][1]) > 0.2:
            dedup.append(pt)
    if len(dedup) == 1:
        dedup.append(dest)
    return dedup


def _pick_anchors(
    adj: dict[XY, dict[XY, float]],
    pt: XY,
    *,
    max_dist: float = 650.0,
    limit: int = 16,
) -> list[tuple[float, XY]]:
    """选取距起终点最近的多个分散路网顶点，避免落入医院院内孤立小环路。"""
    px, py = pt
    candidates: list[tuple[float, XY]] = []
    for vertex in adj:
        d = math.hypot(vertex[0] - px, vertex[1] - py)
        if d <= max_dist:
            candidates.append((d, vertex))
    candidates.sort(key=lambda item: item[0])
    if not candidates:
        nearest = min(adj, key=lambda v: math.hypot(v[0] - px, v[1] - py))
        return [(math.hypot(nearest[0] - px, nearest[1] - py), nearest)]
    picked: list[tuple[float, XY]] = []
    for d, vertex in candidates:
        if len(picked) < 4 or all(math.hypot(vertex[0] - pv[0], vertex[1] - pv[1]) >= 25.0 for _, pv in picked):
            picked.append((d, vertex))
            if len(picked) >= limit:
                break
    return picked


def route_from_road_geoms(
    roads: Iterable[tuple[str, BaseGeometry]],
    origin: XY,
    dest: XY,
    *,
    mode: RouteMode = "drive",
) -> list[XY] | None:
    """在给定 EPSG:4549 道路几何集合上运行多源多目标 A*，返回沿路网折线。"""
    straight = math.hypot(dest[0] - origin[0], dest[1] - origin[1])
    if straight <= 25.0:
        return [origin, dest]

    weights = DRIVE_WEIGHTS if mode == "drive" else WALK_WEIGHTS
    min_weight = min(weights.values())
    adj: dict[XY, dict[XY, float]] = {}

    for category, geom in roads:
        w_factor = weights.get(category)
        if w_factor is None or geom is None or geom.is_empty:
            continue
        lines = geom.geoms if hasattr(geom, "geoms") else [geom]
        for line in lines:
            if line.geom_type != "LineString":
                continue
            coords = list(line.coords)
            for a, b in zip(coords, coords[1:], strict=False):
                pa: XY = (round(float(a[0]), 1), round(float(a[1]), 1))
                pb: XY = (round(float(b[0]), 1), round(float(b[1]), 1))
                if pa == pb:
                    continue
                cost = math.hypot(pb[0] - pa[0], pb[1] - pa[1]) * w_factor
                na = adj.setdefault(pa, {})
                if cost < na.get(pb, math.inf):
                    na[pb] = cost
                nb = adj.setdefault(pb, {})
                if cost < nb.get(pa, math.inf):
                    nb[pa] = cost

    if not adj:
        return None

    starts = _pick_anchors(adj, origin)
    goals = {vertex: d for d, vertex in _pick_anchors(adj, dest)}
    if not starts or not goals:
        return None

    dist_map: dict[XY, float] = {}
    prev: dict[XY, XY] = {}
    pq: list[tuple[float, float, XY]] = []
    anchor_penalty = 3.0

    for d0, vertex in starts:
        g0 = d0 * anchor_penalty
        if g0 < dist_map.get(vertex, math.inf):
            dist_map[vertex] = g0
            h0 = math.hypot(dest[0] - vertex[0], dest[1] - vertex[1]) * min_weight
            heapq.heappush(pq, (g0 + h0, g0, vertex))

    best_goal: XY | None = None
    best_total = math.inf

    while pq:
        f, g, u = heapq.heappop(pq)
        if f >= best_total:
            break
        if g > dist_map.get(u, math.inf):
            continue
        if u in goals:
            total = g + goals[u] * anchor_penalty
            if total < best_total:
                best_total = total
                best_goal = u
        for v, edge_cost in adj[u].items():
            ng = g + edge_cost
            if ng < dist_map.get(v, math.inf):
                dist_map[v] = ng
                prev[v] = u
                h = math.hypot(dest[0] - v[0], dest[1] - v[1]) * min_weight
                if ng + h < best_total:
                    heapq.heappush(pq, (ng + h, ng, v))

    if best_goal is None:
        return None

    path: list[XY] = [best_goal]
    while path[-1] in prev:
        path.append(prev[path[-1]])
    path.reverse()
    return attach_endpoints(path, origin, dest)


def _load_local_roads() -> list[tuple[str, tuple[float, float, float, float], bytes]]:
    """惰性加载离线杭州 OSM 道路包（仅保留道路类型、外包框与 WKB 字节）。"""
    global _LOCAL_ROADS_CACHE
    if _LOCAL_ROADS_CACHE is not None:
        return _LOCAL_ROADS_CACHE
    if not _FEATURES_PATH.is_file():
        _LOCAL_ROADS_CACHE = []
        return _LOCAL_ROADS_CACHE

    csv.field_size_limit(10_000_000)
    valid_kinds = set(DRIVE_WEIGHTS) | set(WALK_WEIGHTS)
    rows: list[tuple[str, tuple[float, float, float, float], bytes]] = []
    with gzip.open(_FEATURES_PATH, "rt", encoding="utf-8") as src:
        for layer, _district, _otype, _oid, _name, kind, tags_raw, _snap, hexgeom in csv.reader(src):
            if layer != "road" or kind not in valid_kinds:
                continue
            if tags_raw and '"access"' in tags_raw:
                try:
                    tags = json.loads(tags_raw)
                    if tags.get("access") == "no":
                        continue
                except ValueError:
                    pass
            wkb = bytes.fromhex(hexgeom)
            geom = shapely.from_wkb(wkb)
            if geom.is_empty:
                continue
            b = geom.bounds
            rows.append((kind, (float(b[0]), float(b[1]), float(b[2]), float(b[3])), wkb))
    _LOCAL_ROADS_CACHE = rows
    return _LOCAL_ROADS_CACHE


def route_from_local_osm(
    origin: XY,
    dest: XY,
    *,
    mode: RouteMode = "drive",
) -> list[XY] | None:
    """从离线杭州 OSM 快照按外包框裁剪道路并规划真实路网路径（供 Mock 或无表回退使用）。"""
    all_roads = _load_local_roads()
    if not all_roads:
        return None
    straight = math.hypot(dest[0] - origin[0], dest[1] - origin[1])
    base_margin = max(1200.0, min(3000.0, straight * 0.5))
    weights = DRIVE_WEIGHTS if mode == "drive" else WALK_WEIGHTS

    for margin in (base_margin, min(6000.0, base_margin * 2.0)):
        minx = min(origin[0], dest[0]) - margin
        miny = min(origin[1], dest[1]) - margin
        maxx = max(origin[0], dest[0]) + margin
        maxy = max(origin[1], dest[1]) + margin
        subset = (
            (kind, shapely.from_wkb(wkb))
            for kind, (bx0, by0, bx1, by1), wkb in all_roads
            if kind in weights and not (bx1 < minx or bx0 > maxx or by1 < miny or by0 > maxy)
        )
        route = route_from_road_geoms(subset, origin, dest, mode=mode)
        if route is not None:
            return route
    return None
