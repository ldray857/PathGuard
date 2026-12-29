"""RLS 行级权限矩阵、并发抢单与撤销授权即时生效测试。"""

import pytest
from fastapi import HTTPException

from app.constants import DEMO_ELDER_ID
from app.repositories.mock_repo import MockPathGuardRepository


async def _advance_to_l3(repo: MockPathGuardRepository) -> None:
    """将模拟轨迹推进到 起点并注入 SOS（三级告警并自动派单给 311、312）。"""
    for pt in repo.trajectory[:1]:
        await repo.ingest_location(pt.point, pt.recorded_at, pt.battery, is_demo_index=pt.index)
    await repo.trigger_device_event(None, DEMO_ELDER_ID, "sos")


@pytest.mark.anyio
async def test_worker_visibility_0_1_0_and_non_candidate_blocked(mock_repo: MockPathGuardRepository):
    """验证网格员接单前 0 行、接单后仅接单人 1 行 + 指引、结单后 0 行，且丙(313)不可见。"""
    users = {u.user_id: u for u in await mock_repo.list_users()}
    await _advance_to_l3(mock_repo)

    # 1. 接单前：甲、乙可见任务但无老人位置/指引；丙完全看不到任务
    tasks_311_before = await mock_repo.list_tasks(users[311])
    tasks_312_before = await mock_repo.list_tasks(users[312])
    tasks_313_before = await mock_repo.list_tasks(users[313])
    assert len(tasks_311_before) == 1 and tasks_311_before[0].elder_latest is None
    assert tasks_311_before[0].guidance is None
    assert len(tasks_312_before) == 1 and tasks_312_before[0].elder_latest is None
    assert len(tasks_313_before) == 0

    ov_311_before = await mock_repo.get_elder_overview(users[311], DEMO_ELDER_ID)
    assert ov_311_before.latest_state is None

    task_id = tasks_311_before[0].task_id
    # 丙尝试接单必须 403
    with pytest.raises(HTTPException) as exc_313:
        await mock_repo.accept_task(users[313], task_id)
    assert exc_313.value.status_code == 403

    # 2. 并发抢单：311 与 312 同时接单，仅 1 人成功（200），另 1 人冲突（409）
    race = await mock_repo.concurrent_accept_demo(task_id)
    accepted = [r for r in race.results if r.accepted]
    rejected = [r for r in race.results if not r.accepted]
    assert len(accepted) == 1 and accepted[0].status_code == 200
    assert len(rejected) == 1 and rejected[0].status_code == 409

    winner_id = accepted[0].user_id
    loser_id = rejected[0].user_id

    # 接单后：仅接单人可见位置与指引；另一候选人仍然为 None
    winner_tasks = await mock_repo.list_tasks(users[winner_id])
    loser_tasks = await mock_repo.list_tasks(users[loser_id])
    assert winner_tasks[0].elder_latest is not None
    assert winner_tasks[0].guidance is not None
    assert loser_tasks[0].elder_latest is None
    assert loser_tasks[0].guidance is None

    # 网格员始终严禁读取历史轨迹
    with pytest.raises(HTTPException) as exc_track:
        await mock_repo.get_elder_tracks(users[winner_id], DEMO_ELDER_ID)
    assert exc_track.value.status_code == 403

    # 3. 家属确认平安：任务关闭，接单人位置权限立即归 0
    alerts_family = await mock_repo.list_alerts(users[201])
    await mock_repo.confirm_safe(users[201], alerts_family[0].alert_id)

    winner_tasks_after = await mock_repo.list_tasks(users[winner_id])
    assert winner_tasks_after[0].end_time is not None
    assert winner_tasks_after[0].elder_latest is None
    assert winner_tasks_after[0].guidance is None

    ov_winner_after = await mock_repo.get_elder_overview(users[winner_id], DEMO_ELDER_ID)
    assert ov_winner_after.latest_state is None


@pytest.mark.anyio
async def test_doctor_and_admin_isolation(mock_repo: MockPathGuardRepository):
    """验证医生仅看无坐标健康事件，管理员看不到个人轨迹与实时位置。"""
    users = {u.user_id: u for u in await mock_repo.list_users()}
    await _advance_to_l3(mock_repo)

    # 医生：无位置、无轨迹，但可看健康事件且不含任何坐标字段
    doc_ov = await mock_repo.get_elder_overview(users[401], DEMO_ELDER_ID)
    assert doc_ov.latest_state is None
    assert doc_ov.permissions.can_view_health is True
    assert doc_ov.permissions.can_view_location is False
    with pytest.raises(HTTPException):
        await mock_repo.get_elder_tracks(users[401], DEMO_ELDER_ID)
    health_events = await mock_repo.list_health_events(users[401], DEMO_ELDER_ID)
    assert len(health_events) >= 2
    for ev in health_events:
        dumped = ev.model_dump()
        assert "geom" not in dumped and "lon" not in dumped and "lat" not in dumped

    # 管理员：可看老人/地图公共信息，但严禁看最新位置和个人轨迹
    admin_ov = await mock_repo.get_elder_overview(users[501], DEMO_ELDER_ID)
    assert admin_ov.latest_state is None
    assert admin_ov.permissions.can_view_location is False
    assert admin_ov.permissions.can_view_tracks is False
    with pytest.raises(HTTPException) as exc_admin:
        await mock_repo.get_elder_tracks(users[501], DEMO_ELDER_ID)
    assert exc_admin.value.status_code == 403


@pytest.mark.anyio
async def test_revoke_family_access_takes_effect_immediately(mock_repo: MockPathGuardRepository):
    """验证老人撤销家属 location 授权后立即阻断位置、轨迹和 SSE 坐标。"""
    users = {u.user_id: u for u in await mock_repo.list_users()}
    await _advance_to_l3(mock_repo)

    ov_before = await mock_repo.get_elder_overview(users[201], DEMO_ELDER_ID)
    assert ov_before.latest_state is not None

    await mock_repo.revoke_care_access(users[102], DEMO_ELDER_ID, 201, "location")

    ov_after = await mock_repo.get_elder_overview(users[201], DEMO_ELDER_ID)
    assert ov_after.latest_state is None
    assert ov_after.permissions.can_view_location is False
    assert ov_after.permissions.can_view_tracks is False

    with pytest.raises(HTTPException) as exc:
        await mock_repo.get_elder_tracks(users[201], DEMO_ELDER_ID)
    assert exc.value.status_code == 403

    sse_payload = await mock_repo.build_sse_tick_payload(
        201,
        mock_repo.get_simulation_snapshot("paused", 30.0, 108),
    )
    assert sse_payload["latest_state"] is None
    assert sse_payload["simulation"]["distance_to_corridor_m"] is None
