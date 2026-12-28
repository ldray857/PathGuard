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
    """核对第 5.2 节早市走廊约 1.87 万 m² 与圆形围栏约 118.82 万 m²。"""
    assert math.isclose(mock_repo.corridor_area_m2, 18706.86, abs_tol=25.0)
    assert math.isclose(mock_repo.circular_fence_area_m2, 1_188_228.88, abs_tol=10.0)
    assert mock_repo.circular_fence_area_m2 / mock_repo.corridor_area_m2 > 60.0


def test_demo_trajectory_key_coordinates(mock_repo: MockPathGuardRepository):
    """核对 181 点轨迹关键节点的精确米制坐标与时间戳。"""
    traj = mock_repo.trajectory
    assert len(traj) == 181
    assert traj[0].dx == -200.0 and traj[0].dy == -300.0
    assert traj[46].dx == -200.0 and traj[46].dy == 0.0
    assert traj[48].dx == -180.0 and traj[48].dy == 0.0
    assert traj[60].dx == -90.0 and traj[60].dy == 0.0
    assert traj[91].dx == -90.0 and traj[91].dy == 0.0
    assert traj[108].dx == -19.0 and traj[108].dy == 0.0
    assert traj[180].dx == -19.0 and traj[180].dy == 0.0


def test_worker_guidance_summary_exact():
    """核对网格员甲 (-50, 40) 接单后到老人 (-19, 0) 的引导文本。"""
    workers = build_worker_initial_positions()
    elder_pt = offset_to_metric_point(-19.0, 0.0)
    walkway = build_walkway_line()

    guidance = compute_guidance(workers[301], elder_pt, [("路口步道", walkway)])
    assert 141.0 <= guidance.azimuth_deg <= 143.5
    assert direction_label_zh(guidance.azimuth_deg) == "东南"
    assert math.isclose(guidance.distance_m, 50.61, abs_tol=0.2)
    assert math.isclose(guidance.distance_to_walkway_m, 16.0, abs_tol=0.1)
    assert guidance.summary_text == "老人在东南方向约 51 米，距路口步道 16 米"
    assert azimuth_deg(offset_to_metric_point(0, 0), offset_to_metric_point(0, 10)) == 0.0
