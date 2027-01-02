"""空间坐标转换、走廊几何面积与引导计算测试。"""

import math

from app.repositories.mock_repo import MockPathGuardRepository
from app.seed_data import build_walkway_line, build_worker_initial_positions
from app.spatial import (
    azimuth_deg,
    compute_guidance,
    direction_label_zh,
    lonlat_to_metric,
    metric_to_lonlat,
    offset_to_metric_point,
)


def test_wgs84_epsg4549_roundtrip():
    """验证 EPSG:4326 与 EPSG:4549 往返转换精度在厘米级以内。"""
    lon, lat = 120.132773, 30.308495
    metric = lonlat_to_metric(lon, lat)
    lon2, lat2 = metric_to_lonlat(metric.x, metric.y)
    assert abs(lon2 - lon) < 1e-6
    assert abs(lat2 - lat) < 1e-6


def test_corridor_and_circular_fence_areas(mock_repo: MockPathGuardRepository):
    assert 0 < mock_repo.corridor_area_m2 < mock_repo.circular_fence_area_m2


def test_road_trajectory(mock_repo: MockPathGuardRepository):
    traj = mock_repo.trajectory
    assert len(traj) == 401
    assert traj[0].point.distance(lonlat_to_metric(120.1306491, 30.3091888)) < 0.01
    assert traj[182].point.distance(lonlat_to_metric(120.1381792, 30.3154413)) < 0.01
    assert traj[-1].point.distance(lonlat_to_metric(120.1306491, 30.3091888)) < 0.01


def test_worker_guidance_summary_exact():
    from shapely.geometry import Point

    workers = build_worker_initial_positions()
    assert len(workers) == 7
    walkway = build_walkway_line()
    elder = walkway.interpolate(0)
    north_worker = Point(elder.x, elder.y + 60)
    guidance = compute_guidance(north_worker, elder, [("步道", walkway)])
    assert direction_label_zh(guidance.azimuth_deg) == "正南"
    assert math.isclose(guidance.distance_m, 60, abs_tol=0.1)
    assert guidance.distance_to_walkway_m == 0
    assert azimuth_deg(offset_to_metric_point(0, 0), offset_to_metric_point(0, 10)) == 0.0
