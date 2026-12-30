"""空间坐标转换、几何构建与方位计算工具。

库内统一采用 EPSG:4549 平面投影坐标（单位：米），对外 GeoJSON 接口统一转换为
EPSG:4326 经纬度坐标。
"""

import math
from collections.abc import Sequence
from functools import lru_cache
from typing import Any

from pyproj import Transformer
from shapely import minimum_bounding_radius
from shapely import transform as shapely_transform
from shapely.geometry import LineString, MultiPoint, MultiPolygon, Point, Polygon, mapping
from shapely.geometry.base import BaseGeometry
from shapely.ops import nearest_points, unary_union

from app.constants import (
    CORRIDOR_BUFFER_M,
    CRS_METRIC,
    CRS_WGS84,
    REFERENCE_ORIGIN_LAT,
    REFERENCE_ORIGIN_LON,
)
from app.schemas import GeoJSONGeometry, GuidanceOut


@lru_cache(maxsize=1)
def _to_metric_transformer() -> Transformer:
    """获取 EPSG:4326 到 EPSG:4549 的坐标转换器。"""
    return Transformer.from_crs(CRS_WGS84, CRS_METRIC, always_xy=True)


@lru_cache(maxsize=1)
def _to_wgs84_transformer() -> Transformer:
    """获取 EPSG:4549 到 EPSG:4326 的坐标转换器。"""
    return Transformer.from_crs(CRS_METRIC, CRS_WGS84, always_xy=True)


@lru_cache(maxsize=1)
def get_reference_origin_metric() -> tuple[float, float]:
    """获取参考原点在 EPSG:4549 下的平面坐标。"""
    x, y = _to_metric_transformer().transform(REFERENCE_ORIGIN_LON, REFERENCE_ORIGIN_LAT)
    return float(x), float(y)


def lonlat_to_metric(lon: float, lat: float) -> Point:
    """将 WGS84 经纬度转换为 EPSG:4549 点对象。"""
    x, y = _to_metric_transformer().transform(lon, lat)
    return Point(float(x), float(y))


def metric_to_lonlat(x: float, y: float) -> tuple[float, float]:
    """将 EPSG:4549 坐标转换为 WGS84 经纬度元组。"""
    lon, lat = _to_wgs84_transformer().transform(x, y)
    return float(lon), float(lat)


def offset_to_metric_coords(dx: float, dy: float) -> tuple[float, float]:
    """将相对参考原点的偏移米数转换为 EPSG:4549 坐标元组。"""
    origin_x, origin_y = get_reference_origin_metric()
    return origin_x + dx, origin_y + dy


def offset_to_metric_point(dx: float, dy: float) -> Point:
    """将相对参考原点的偏移米数转换为 EPSG:4549 点对象。"""
    x, y = offset_to_metric_coords(dx, dy)
    return Point(x, y)


def _round_coords(value: Any, digits: int = 7) -> Any:
    """递归四舍五入 GeoJSON 坐标以控制输出精度。"""
    if isinstance(value, (float, int)):
        return round(float(value), digits)
    if isinstance(value, (list, tuple)):
        return [_round_coords(item, digits) for item in value]
    return value


def metric_geom_to_geojson(geom: BaseGeometry) -> GeoJSONGeometry:
    """将 EPSG:4549 几何对象转换为 EPSG:4326 GeoJSONGeometry。"""
    transformer = _to_wgs84_transformer()

    def _convert(coords: Any) -> Any:
        lons, lats = transformer.transform(coords[:, 0], coords[:, 1])
        out = coords.copy()
        out[:, 0] = lons
        out[:, 1] = lats
        return out

    wgs84_geom = shapely_transform(geom, _convert)
    raw = mapping(wgs84_geom)
    return GeoJSONGeometry(type=str(raw["type"]), coordinates=_round_coords(raw["coordinates"]))


def metric_point_to_geojson(point: Point) -> GeoJSONGeometry:
    """将 EPSG:4549 点对象转换为 EPSG:4326 GeoJSONGeometry。"""
    lon, lat = metric_to_lonlat(point.x, point.y)
    return GeoJSONGeometry(type="Point", coordinates=[round(lon, 7), round(lat, 7)])


def ensure_multipolygon(geom: BaseGeometry) -> MultiPolygon:
    """将多边形或集合统一转换为 MultiPolygon（对应 PostGIS ST_Multi）。"""
    if geom.is_empty:
        return MultiPolygon()
    if isinstance(geom, MultiPolygon):
        return geom
    if isinstance(geom, Polygon):
        return MultiPolygon([geom])
    polygons: list[Polygon] = []
    if hasattr(geom, "geoms"):
        for sub_geom in geom.geoms:
            if isinstance(sub_geom, Polygon) and not sub_geom.is_empty:
                polygons.append(sub_geom)
            elif isinstance(sub_geom, MultiPolygon):
                polygons.extend([p for p in sub_geom.geoms if not p.is_empty])
    return MultiPolygon(polygons)


def build_habit_corridor_geometry(
    trip_lines: Sequence[LineString],
    forbidden_zones: Sequence[Polygon],
    buffer_m: float = CORRIDOR_BUFFER_M,
) -> MultiPolygon | None:
    """根据已确认样本轨迹和禁入区生成个人时空习惯走廊。

    对每条样本线做两侧 buffer_m 米缓冲，合并后扣除相交的禁入区，
    结果统一为 MultiPolygon（EPSG:4549）。

    Args:
        trip_lines: 同组已确认行程的轨迹线列表。
        forbidden_zones: 禁入风险区多边形列表。
        buffer_m: 单侧缓冲半径（米）。

    Returns:
        生成的走廊 MultiPolygon；无有效轨迹时返回 None。
    """
    valid_lines = [line for line in trip_lines if not line.is_empty and len(line.coords) >= 2]
    if not valid_lines:
        return None
    buffers = [line.buffer(buffer_m) for line in valid_lines]
    merged = unary_union(buffers)
    if forbidden_zones:
        forbidden_union = unary_union(list(forbidden_zones))
        if merged.intersects(forbidden_union):
            merged = merged.difference(forbidden_union)
    multi = ensure_multipolygon(merged)
    return None if multi.is_empty else multi


def circle_area_m2(radius_m: float) -> float:
    """按 pi * r^2 计算圆形围栏面积（平方米）。"""
    return math.pi * radius_m * radius_m


def minimum_bounding_circle_radius_m(points: Sequence[Point]) -> float:
    """计算点集的最小外接圆半径（米）。"""
    if len(points) <= 1:
        return 0.0
    radius = minimum_bounding_radius(MultiPoint(list(points)))
    return float(radius)


def azimuth_deg(src: Point, dst: Point) -> float:
    """计算从 src 指向 dst 的罗盘方位角（北为 0°，顺时针 0-360°）。"""
    dx = dst.x - src.x
    dy = dst.y - src.y
    if abs(dx) < 1e-12 and abs(dy) < 1e-12:
        return 0.0
    angle = math.degrees(math.atan2(dx, dy))
    return (angle + 360.0) % 360.0


def direction_label_zh(bearing_deg: float) -> str:
    """将罗盘方位角转换为 8 方位中文方向文本。"""
    labels = ["正北", "东北", "正东", "东南", "正南", "西南", "正西", "西北"]
    index = int(((bearing_deg + 22.5) % 360.0) // 45.0)
    return labels[index]


def vector_angle_diff_deg(p0: Point, p1: Point, p2: Point) -> float:
    """计算相邻两段位移向量 (p0->p1) 与 (p1->p2) 的夹角（0-180°）。"""
    v1x, v1y = p1.x - p0.x, p1.y - p0.y
    v2x, v2y = p2.x - p1.x, p2.y - p1.y
    n1 = math.hypot(v1x, v1y)
    n2 = math.hypot(v2x, v2y)
    if n1 < 1e-9 or n2 < 1e-9:
        return 180.0
    cos_theta = max(-1.0, min(1.0, (v1x * v2x + v1y * v2y) / (n1 * n2)))
    return math.degrees(math.acos(cos_theta))


def compute_guidance(
    worker_pt: Point,
    elder_pt: Point,
    walkways: Sequence[tuple[str, LineString]],
) -> GuidanceOut:
    """计算接单网格员到老人的方位、距离及最近步道参考点。

    Args:
        worker_pt: 网格员当前位置（EPSG:4549）。
        elder_pt: 老人最新有效位置（EPSG:4549）。
        walkways: 步道名称与 LineString 列表。

    Returns:
        结构化导航指引信息。
    """
    bearing = azimuth_deg(worker_pt, elder_pt)
    direction_text = direction_label_zh(bearing)
    distance_m = float(worker_pt.distance(elder_pt))

    best_name = "附近步道"
    best_dist = float("inf")
    best_pt = elder_pt
    for name, line in walkways:
        if line.is_empty:
            continue
        dist = float(line.distance(elder_pt))
        if dist < best_dist:
            best_dist = dist
            best_name = name
            closest_on_line, _ = nearest_points(line, elder_pt)
            best_pt = closest_on_line

    if not math.isfinite(best_dist):
        best_dist = 0.0

    summary = f"老人在{direction_text}方向约 {round(distance_m)} 米，距{best_name} {round(best_dist)} 米"
    return GuidanceOut(
        azimuth_deg=round(bearing, 1),
        direction_zh=direction_text,
        distance_m=round(distance_m, 2),
        nearest_walkway_name=best_name,
        distance_to_walkway_m=round(best_dist, 2),
        nearest_walkway_point=metric_point_to_geojson(best_pt),
        summary_text=summary,
    )
