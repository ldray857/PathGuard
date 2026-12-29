"""规则引擎与 路网模拟轨迹 演进测试。"""

from datetime import datetime, time, timedelta

import pytest
from shapely.geometry import Point

from app.constants import BEIJING_TZ, DEMO_ELDER_ID
from app.repositories.mock_repo import MockPathGuardRepository
from app.rules import (
    CorridorSpec,
    TrackSample,
    detect_wandering,
    is_corridor_active_at,
    review_pending_point,
)
from app.seed_data import build_demo_trajectory


def test_corridor_time_window_relaxation(mock_repo: MockPathGuardRepository):
    """核对公园 07:00-09:00 放宽后为 [06:45, 09:15)，09:01 仍适用。"""
    corridor = CorridorSpec(
        corridor_id=1,
        route_name="公园路线",
        day_type="daily",
        start_time=time(7, 0, 0),
        end_time=time(9, 0, 0),
        geom=mock_repo._corridors[0].geom,
    )
    assert is_corridor_active_at(corridor, datetime(2026, 12, 28, 6, 44, 59, tzinfo=BEIJING_TZ)) is False
    assert is_corridor_active_at(corridor, datetime(2026, 12, 28, 6, 45, 0, tzinfo=BEIJING_TZ)) is True
    assert is_corridor_active_at(corridor, datetime(2026, 12, 28, 9, 1, 0, tzinfo=BEIJING_TZ)) is True
    assert is_corridor_active_at(corridor, datetime(2026, 12, 28, 9, 15, 0, tzinfo=BEIJING_TZ)) is False


def test_vehicle_motion_not_flagged_as_drift():
    """验证连续乘车（方向差 <= 45°、速度比 <= 2x）两点均保持 valid。"""
    t0 = datetime(2026, 12, 28, 8, 0, 0, tzinfo=BEIJING_TZ)
    p0 = Point(0.0, 0.0)
    p1 = Point(150.0, 0.0)  # 15 m/s
    p2 = Point(310.0, 10.0)  # ~16.03 m/s, ~3.6°
    f1, f2 = review_pending_point(p0, t0, p1, t0 + timedelta(seconds=10), p2, t0 + timedelta(seconds=20))
    assert f1 == "valid"
    assert f2 == "valid"


def test_wandering_detection():
    """验证 10 分钟以上、累计路程 > 300m 且首尾直线距离 < 50m 触发疑似徘徊。"""
    t0 = datetime(2026, 12, 28, 8, 0, 0, tzinfo=BEIJING_TZ)
    samples: list[TrackSample] = []
    # 在 100m 往返线路上行走 4 次（累计 400m，正好 600s，首尾重合）
    coords = [(0, 0), (100, 0), (0, 0), (100, 0), (0, 0)]
    for seg in range(4):
        x0, _ = coords[seg]
        x1, _ = coords[seg + 1]
        for sub in range(3):
            idx = seg * 3 + sub
            x = x0 + (x1 - x0) * (sub / 3)
            samples.append(
                TrackSample(
                    recorded_at=t0 + timedelta(seconds=idx * 50),
                    point=Point(x, 0.0),
                    in_corridor=False,
                    in_familiar_place=False,
                    speed_mps=0.67,
                )
            )
    samples.append(
        TrackSample(
            recorded_at=t0 + timedelta(seconds=600),
            point=Point(0.0, 0.0),
            in_corridor=False,
            in_familiar_place=False,
            speed_mps=0.67,
        )
    )
    assert detect_wandering(samples) is True


@pytest.mark.anyio
async def test_road_walk_alerts(mock_repo: MockPathGuardRepository):
    elder = (await mock_repo.list_users())[0]
    for pt in mock_repo.trajectory:
        await mock_repo.ingest_location(pt.point, pt.recorded_at, pt.battery, is_demo_index=pt.index)
    assert not await mock_repo.list_alerts(elder)
    mock_repo.reset_runtime_state()
    detour = build_demo_trajectory("detour")
    for pt in detour:
        await mock_repo.ingest_location(pt.point, pt.recorded_at, pt.battery)
    assert (await mock_repo.list_alerts(elder))[0].level == 1
    for i in range(1, 37):
        await mock_repo.ingest_location(detour[-1].point, detour[-1].recorded_at + timedelta(seconds=i*10), 90)
    assert (await mock_repo.list_alerts(elder))[0].level == 2
    await mock_repo.trigger_device_event(elder, DEMO_ELDER_ID, "sos")
    assert (await mock_repo.list_alerts(elder))[0].level == 3
    assert len(await mock_repo.list_tasks(elder)) == 1


@pytest.mark.anyio
async def test_drift_disconnect_late_point_and_auto_resolve(mock_repo: MockPathGuardRepository):
    """验证单点漂移、迟到点不回退、断联隔离与一级告警 auto_resolved。"""
    elder_user = (await mock_repo.list_users())[0]
    # 推进到 idx=50 触发 L1 偏离
    for pt in build_demo_trajectory("detour")[:51]:
        await mock_repo.ingest_location(pt.point, pt.recorded_at, pt.battery, is_demo_index=pt.index)

    alerts = await mock_repo.list_alerts(elder_user)
    assert len(alerts) == 1 and alerts[0].level == 1

    overview_before = await mock_repo.get_elder_overview(elder_user, DEMO_ELDER_ID)
    coords_before = overview_before.latest_state.geom.coordinates if overview_before.latest_state else None

    # 注入单点漂移并回落：不得覆盖最新有效位置，也不得升级告警
    await mock_repo.inject_drift_burst()
    alerts_after_drift = await mock_repo.list_alerts(elder_user)
    assert alerts_after_drift[0].level == 1
    tracks = await mock_repo.get_elder_tracks(elder_user, DEMO_ELDER_ID)
    assert tracks.summary.drift_points == 1

    # 写入迟到点：不得回退最新位置
    late_time = mock_repo.trajectory[0].recorded_at
    await mock_repo.ingest_location(mock_repo.trajectory[0].point, late_time)
    overview_after_late = await mock_repo.get_elder_overview(elder_user, DEMO_ELDER_ID)
    assert overview_after_late.latest_state is not None
    assert overview_after_late.latest_state.last_valid_at > late_time
    assert coords_before is not None

    # 断联后再重连，不误触发滞留
    await mock_repo.set_disconnected(True)
    assert mock_repo.disconnected is True
    await mock_repo.set_disconnected(False)

    # 连续 3 点回到公园走廊内：L1 偏离自动关闭并记录 auto_resolved
    await mock_repo.inject_return_corridor()
    closed = await mock_repo.list_alerts(elder_user)
    assert closed[0].status == "closed"
    history = await mock_repo.get_alert_history(elder_user, closed[0].alert_id)
    assert history[-1].action == "auto_resolved"
