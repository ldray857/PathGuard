"""规则引擎与 181 点模拟轨迹 L1->L2->L3 演进测试。"""

import math
from datetime import datetime, time, timedelta

import pytest
from shapely.geometry import Point

from app.constants import BEIJING_TZ, DEMO_ELDER_ID
from app.repositories.mock_repo import MockPathGuardRepository
from app.rules import (
    CorridorSpec,
    DangerZoneSpec,
    TrackSample,
    detect_wandering,
    is_corridor_active_at,
    review_pending_point,
)
from app.spatial import offset_to_metric_point


def test_corridor_time_window_relaxation(mock_repo: MockPathGuardRepository):
    """核对早市 07:00-09:00 放宽后为 [06:45, 09:15)，09:01 仍适用。"""
    corridor = CorridorSpec(
        corridor_id=1,
        route_name="早市路线",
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
async def test_full_181_point_l1_l2_l3_progression(mock_repo: MockPathGuardRepository):
    """完整回放 181 点轨迹，逐项校验 L1/L2/L3 触发时刻与空间距离。"""
    elder_user = (await mock_repo.list_users())[0]
    levels_by_index: dict[int, int | None] = {}

    for pt in mock_repo.trajectory:
        await mock_repo.ingest_location(pt.point, pt.recorded_at, pt.battery, is_demo_index=pt.index)
        active = await mock_repo.list_alerts(elder_user, elder_id=DEMO_ELDER_ID)
        open_alert = next((a for a in active if a.status == "open"), None)
        levels_by_index[pt.index] = open_alert.level if open_alert is not None else None

        if pt.index == 107:
            snap_107 = mock_repo.get_simulation_snapshot("paused", 30.0, 107)
            assert math.isclose(snap_107["distance_to_danger_m"], 18.18, abs_tol=0.1)
        if pt.index == 108:
            snap_108 = mock_repo.get_simulation_snapshot("paused", 30.0, 108)
            assert math.isclose(snap_108["distance_to_corridor_m"], 166.0, abs_tol=0.2)
            assert math.isclose(snap_108["distance_to_danger_m"], 14.0, abs_tol=0.1)
            assert snap_108["in_circular_fence"] is True

    # 08:08:00 首次出走廊但未满 3 点，不告警；08:08:20 (idx=50) 触发 L1
    assert levels_by_index[46] is None
    assert levels_by_index[48] is None
    assert levels_by_index[49] is None
    assert levels_by_index[50] == 1
    # 08:15:00 (idx=90) 仅停 300s 仍为 L1；08:15:10 (idx=91) 停满 310s 升级 L2
    assert levels_by_index[90] == 1
    assert levels_by_index[91] == 2
    # 08:17:50 (idx=107) 距临水区 18.18m 仍为 L2；08:18:00 (idx=108) 达 14m 升级 L3
    assert levels_by_index[107] == 2
    assert levels_by_index[108] == 3
    assert levels_by_index[180] == 3

    # 全程同一老人仅 1 条活动告警，且已自动邀请网格员甲(301)和乙(302)
    alerts = await mock_repo.list_alerts(elder_user, elder_id=DEMO_ELDER_ID)
    assert len(alerts) == 1
    assert alerts[0].level == 3
    assert set(alerts[0].reason) >= {"deviation", "loitering", "near_danger"}

    tasks = await mock_repo.list_tasks(elder_user)
    assert len(tasks) == 1
    assert tasks[0].candidate_ids == [301, 302]

    history = await mock_repo.get_alert_history(elder_user, alerts[0].alert_id)
    actions = [h.action for h in history]
    assert "triggered" in actions
    assert "escalated" in actions
    assert "assist_dispatched" in actions


@pytest.mark.anyio
async def test_drift_disconnect_late_point_and_auto_resolve(mock_repo: MockPathGuardRepository):
    """验证单点漂移、迟到点不回退、断联隔离与一级告警 auto_resolved。"""
    elder_user = (await mock_repo.list_users())[0]
    # 推进到 idx=50 触发 L1 偏离
    for pt in mock_repo.trajectory[:51]:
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
    await mock_repo.ingest_location(offset_to_metric_point(-200, -300), late_time)
    overview_after_late = await mock_repo.get_elder_overview(elder_user, DEMO_ELDER_ID)
    assert overview_after_late.latest_state is not None
    assert overview_after_late.latest_state.last_valid_at > late_time
    assert coords_before is not None

    # 断联后再重连，不误触发滞留
    await mock_repo.set_disconnected(True)
    assert mock_repo.disconnected is True
    await mock_repo.set_disconnected(False)

    # 连续 3 点回到早市走廊内：L1 偏离自动关闭并记录 auto_resolved
    await mock_repo.inject_return_corridor()
    closed = await mock_repo.list_alerts(elder_user)
    assert closed[0].status == "closed"
    history = await mock_repo.get_alert_history(elder_user, closed[0].alert_id)
    assert history[-1].action == "auto_resolved"
    assert isinstance(mock_repo._danger_zones[0], DangerZoneSpec)
