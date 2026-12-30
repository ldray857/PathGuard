"""仅在一次性测试库验证 PostGIS、角色隔离及双会话接单。"""

import asyncio
import os
import selectors
import sys
from datetime import datetime

import pytest
from fastapi import HTTPException

from app.constants import DEMO_ELDER_ID
from app.repositories.postgres_repo import PostgresPathGuardRepository
from app.schemas import CareAccessGrantCreate

TEST_DB_URL = os.getenv("PATHGUARD_TEST_DATABASE_URL", "")


@pytest.mark.skipif(not TEST_DB_URL, reason="仅在独立临时库运行")
def test_postgres_repo_full_rls_and_concurrent_accept():
    """实库测试 PostgresPathGuardRepository 全接口、RLS 隔离与双会话并发抢单。"""
    if sys.platform == "win32":
        asyncio.run(
            _run_postgres_repo_verification(),
            loop_factory=lambda: asyncio.SelectorEventLoop(selectors.SelectSelector()),
        )
    else:
        asyncio.run(_run_postgres_repo_verification())


async def _run_postgres_repo_verification() -> None:
    repo = PostgresPathGuardRepository(TEST_DB_URL, demo_replay=True)
    async with repo.pool:
        await _verify_repository(repo)


async def _verify_repository(repo: PostgresPathGuardRepository) -> None:
    assert await repo.ping() is True

    users = await repo.load_walk_accounts()
    assert len(users) == 37  # 4 老人 + 4 独立家属 + 28 网格员 + 1 管理员
    assert 201 not in users
    assert all(u.role != "doctor" for u in users.values())
    assert all(u.switchable is (u.role != "worker") for u in users.values())
    assert {u.elder_id for u in users.values() if u.role == "elder"} == {2, 3, 4, 5}
    assert len(await repo.list_elders(users[102])) == 1
    # 严格家属隔离：202-205 各自仅可见 1 位对应老人
    for eid in (2, 3, 4, 5):
        fam_elders = await repo.list_elders(users[200 + eid])
        assert [e.elder_id for e in fam_elders] == [eid]
    assert len(await repo.list_elders(users[501])) == 4
    layers_family = await repo.get_map_layers(users[202])
    assert layers_family.walkways.features
    assert len(layers_family.workers.features) == 28
    # 周边 5km 动态网格员查询 + 杭州医院查询
    nearby = await repo.get_nearby_workers(users[202], DEMO_ELDER_ID, radius_m=5000.0, force=True)
    assert nearby.refresh_interval_seconds == 30
    assert len(nearby.workers) >= 4
    assert all(w.distance_m <= 5000.0 for w in nearby.workers)
    h_low = await repo.get_hospitals_in_bbox(users[202], 120.1, 30.2, 120.2, 30.35, 12)
    assert h_low.features == []
    h_high = await repo.get_hospitals_in_bbox(users[202], 120.1, 30.2, 120.2, 30.35, 14)
    assert len(h_high.features) >= 5
    h_nearest = await repo.get_nearest_hospitals(users[202], elder_id=DEMO_ELDER_ID, limit=3)
    assert len(h_nearest.hospitals) == 3
    async with repo.pool.connection() as conn:
        await conn.execute("SELECT sw.demo_replay(60,true,NULL,2)")
        await conn.execute("SELECT sw.demo_replay(NULL,false,'sos',2)")
    ov_family = await repo.get_elder_overview(users[202], DEMO_ELDER_ID)
    assert ov_family.latest_state is not None
    assert len(ov_family.habit_corridors.features) == 1
    assert ov_family.circular_fence is not None
    assert ov_family.circular_fence.radius_m == pytest.approx(1017.5, abs=0.1)
    assert ov_family.active_alert is not None and ov_family.active_alert.level == 3
    assert ov_family.active_task is not None
    tracks_family = await repo.get_elder_tracks(users[202], DEMO_ELDER_ID, trip_id=6)
    assert tracks_family.summary.total_points == 61

    # 获 health 授权的家属仅读无坐标健康视图
    health_fam = await repo.list_health_events(users[202], DEMO_ELDER_ID)
    assert len(health_fam) >= 2
    for ev in health_fam:
        dumped = ev.model_dump()
        assert "geom" not in dumped and "lon" not in dumped and "lat" not in dumped
    async with repo.pool.connection() as conn:
        row = await (await conn.execute(
            "SELECT current_user, NULLIF(current_setting('app.current_user_id',true),'')"
        )).fetchone()
        assert row == ("sw_backend", None)
    with pytest.raises(HTTPException) as exc_adm_hlth:
        await repo.list_health_events(users[501], DEMO_ELDER_ID)
    assert exc_adm_hlth.value.status_code == 403

    # 管理员无个人位置/轨迹
    ov_admin = await repo.get_elder_overview(users[501], DEMO_ELDER_ID)
    assert ov_admin.latest_state is None
    with pytest.raises(HTTPException) as exc_adm_trk:
        await repo.get_elder_tracks(users[501], DEMO_ELDER_ID)
    assert exc_adm_trk.value.status_code == 403

    first, second = ov_family.active_task.candidate_ids
    excluded = next(uid for uid in range(311, 318) if uid not in {first, second})
    assert not await repo.list_tasks(users[excluded])
    for uid in (first, second):
        pending = await repo.list_tasks(users[uid])
        assert len(pending) == 1 and pending[0].elder_latest is None
        assert (await repo.list_alerts(users[uid]))[0].geom is None
    task_id = ov_family.active_task.task_id
    # 真实双会话并发抢单：恰好 1 人成功 (200)，1 人冲突 (409)
    race = await repo.concurrent_accept_demo(task_id)
    winners = [r for r in race.results if r.accepted]
    losers = [r for r in race.results if not r.accepted]
    assert len(winners) == 1 and winners[0].status_code == 200
    assert len(losers) == 1 and losers[0].status_code == 409

    winner_id = winners[0].user_id
    loser_id = losers[0].user_id

    # 接单后：仅接单人可见位置与导航指引
    winner_tasks = await repo.list_tasks(users[winner_id])
    loser_tasks = await repo.list_tasks(users[loser_id])
    assert winner_tasks[0].elder_latest is not None
    assert winner_tasks[0].guidance is not None
    assert winner_tasks[0].guidance.summary_text
    assert loser_tasks[0].elder_latest is None
    assert loser_tasks[0].guidance is None

    # 提交反馈并确认平安
    fb_task = await repo.submit_task_feedback(users[winner_id], task_id, "实库联调已找到老人")
    assert fb_task.result == "实库联调已找到老人"
    closed_alert = await repo.confirm_safe(users[202], ov_family.active_alert.alert_id)
    assert closed_alert.status == "closed"

    # 结单后接单人立即失去位置可见性
    winner_tasks_post = await repo.list_tasks(users[winner_id])
    assert winner_tasks_post[0].elder_latest is None
    ov_winner_post = await repo.get_elder_overview(users[winner_id], DEMO_ELDER_ID)
    assert ov_winner_post.latest_state is None

    # 撤销家属 location 授权后立即阻断位置和轨迹
    await repo.revoke_care_access(users[102], DEMO_ELDER_ID, 202, "location")
    ov_fam_revoked = await repo.get_elder_overview(users[202], DEMO_ELDER_ID)
    assert ov_fam_revoked.latest_state is None
    with pytest.raises(HTTPException) as exc_fam_revoked:
        await repo.get_elder_tracks(users[202], DEMO_ELDER_ID)
    assert exc_fam_revoked.value.status_code == 403
    await repo.grant_care_access(users[102], DEMO_ELDER_ID, CareAccessGrantCreate(user_id=202, scope="location", valid_from=datetime.fromisoformat("2026-12-01T00:00:00+08:00")))

    # 已结单记录不可改写，重复确认保持幂等。
    alert_id = closed_alert.alert_id
    history = await repo.get_alert_history(users[202], alert_id)
    await repo.confirm_safe(users[202], alert_id)
    with pytest.raises(HTTPException) as late:
        await repo.submit_task_feedback(users[winner_id], task_id, "延迟反馈")
    assert late.value.status_code == 409
    with pytest.raises(HTTPException) as denied:
        await repo.submit_task_feedback(users[loser_id], task_id, "非接单人反馈")
    assert denied.value.status_code == 403
    async with repo.scoped_cursor(users[winner_id]) as cur:
        await cur.execute("UPDATE sw.assist_task SET result = '延迟反馈' WHERE task_id = %s", (task_id,))
        assert cur.rowcount == 0
    assert (await repo.list_tasks(users[winner_id]))[0].result == fb_task.result
    assert await repo.get_alert_history(users[202], alert_id) == history
    with pytest.raises(HTTPException) as closed:
        await repo.request_assist(users[202], alert_id)
    assert closed.value.status_code == 409
    for action in (repo.request_assist, repo.confirm_safe):
        with pytest.raises(HTTPException) as missing:
            await action(users[202], -1)
        assert missing.value.status_code == 404

    # 定向推送仍服从角色裁剪，已结束任务不能携带导航或位置。
    payload = await repo.build_sse_task_payload(winner_id, task_id)
    assert payload and payload["task_id"] == task_id
    assert payload["guidance"] is None and payload["elder_latest"] is None
    assert await repo.build_sse_task_payload(excluded, task_id) is None
    assert await repo.build_sse_task_payload(winner_id, -1) is None
    event = await repo.build_sse_alert_payload(202, alert_id)
    assert event and event["alert_id"] == alert_id and event["status"] == "closed"
    assert await repo.build_sse_alert_payload(501, alert_id) is None
    assert await repo.build_sse_alert_payload(202, -1) is None
