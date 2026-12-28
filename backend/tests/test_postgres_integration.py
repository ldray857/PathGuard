"""PostgreSQL 18.7 + PostGIS 3.7 实库集成与双会话并发抢单测试。

直接连接本地 "PathGuard" 数据库（sw_backend 角色 + SET LOCAL ROLE），
并在测试结束后恢复初始三级待接单演示态与家属授权。
"""

import asyncio
import math
import selectors
import subprocess
import sys

import pytest
from fastapi import HTTPException

from app.constants import DEMO_ELDER_ID
from app.repositories.postgres_repo import PostgresPathGuardRepository
from app.schemas import CareAccessGrantCreate

TEST_DB_URL = "postgresql://sw_backend:pathguard_123@127.0.0.1:5432/PathGuard"
PSQL_EXE = r"D:\app_gis\PostgreSQL\18\bin\psql.exe"


def _restore_demo_db() -> None:
    """测试结束后通过 seed_and_verify.sql 恢复干净的演示基线。"""
    import os

    env = dict(os.environ)
    env["PGPASSWORD"] = "123456"
    subprocess.run(
        [
            PSQL_EXE,
            "-w",
            "-h",
            "127.0.0.1",
            "-p",
            "5432",
            "-U",
            "postgres",
            "-d",
            "PathGuard",
            "-v",
            "ON_ERROR_STOP=1",
            "-f",
            r"F:\PostGIS\PathGuard\db\seed_and_verify.sql",
        ],
        env=env,
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )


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
    repo = PostgresPathGuardRepository(TEST_DB_URL)
    assert await repo.ping() is True

    try:
        users = {u.user_id: u for u in await repo.list_users()}
        assert len(users) == 7

        # 各角色老人列表均正常（无权限报错）
        assert len(await repo.list_elders(users[101])) == 1
        assert len(await repo.list_elders(users[201])) == 1
        assert len(await repo.list_elders(users[401])) == 1
        assert len(await repo.list_elders(users[501])) == 1
        assert len(await repo.list_elders(users[301])) == 1

        # 公共图层（含医生不读 worker_location）
        layers_family = await repo.get_map_layers(users[201])
        assert len(layers_family.danger_zones.features) == 1
        assert len(layers_family.walkways.features) == 1
        assert len(layers_family.workers.features) == 3
        layers_doctor = await repo.get_map_layers(users[401])
        assert len(layers_doctor.workers.features) == 0

        # 家属总览：包含走廊(~1.87万 m²)、圆(~118.82万 m²)、活动告警与待接单任务
        ov_family = await repo.get_elder_overview(users[201], DEMO_ELDER_ID)
        assert ov_family.latest_state is not None
        assert len(ov_family.habit_corridors.features) == 1
        corr_area = float(ov_family.habit_corridors.features[0].properties["area_m2"])
        assert math.isclose(corr_area, 18702.33, abs_tol=30.0)
        assert math.isclose(ov_family.circular_fence.area_m2, 1_188_228.88, abs_tol=10.0)
        assert ov_family.active_alert is not None and ov_family.active_alert.level == 3
        assert ov_family.active_task is not None

        # 轨迹查询（trip_id=6 -> 181 点）
        tracks_family = await repo.get_elder_tracks(users[201], DEMO_ELDER_ID, trip_id=6)
        assert tracks_family.summary.total_points == 181

        # 医生仅读无坐标健康视图
        health_doc = await repo.list_health_events(users[401], DEMO_ELDER_ID)
        assert len(health_doc) >= 2
        for ev in health_doc:
            dumped = ev.model_dump()
            assert "geom" not in dumped and "lon" not in dumped and "lat" not in dumped
        ov_doc = await repo.get_elder_overview(users[401], DEMO_ELDER_ID)
        assert ov_doc.latest_state is None
        with pytest.raises(HTTPException) as exc_doc_trk:
            await repo.get_elder_tracks(users[401], DEMO_ELDER_ID)
        assert exc_doc_trk.value.status_code == 403

        # 管理员无个人位置/轨迹
        ov_admin = await repo.get_elder_overview(users[501], DEMO_ELDER_ID)
        assert ov_admin.latest_state is None
        with pytest.raises(HTTPException) as exc_adm_trk:
            await repo.get_elder_tracks(users[501], DEMO_ELDER_ID)
        assert exc_adm_trk.value.status_code == 403

        # 网格员接单前：甲/乙可见任务无位置，丙(303)不可见
        tasks_301_pre = await repo.list_tasks(users[301])
        tasks_303_pre = await repo.list_tasks(users[303])
        assert len(tasks_301_pre) == 1 and tasks_301_pre[0].elder_latest is None
        assert len(tasks_303_pre) == 0
        # 网格员查告警列表不触发 a.geom 列权限异常
        alerts_301 = await repo.list_alerts(users[301])
        assert len(alerts_301) == 1 and alerts_301[0].geom is None

        task_id = tasks_301_pre[0].task_id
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
        assert "路口步道" in winner_tasks[0].guidance.summary_text
        assert loser_tasks[0].elder_latest is None
        assert loser_tasks[0].guidance is None

        # 提交反馈并确认平安
        fb_task = await repo.submit_task_feedback(users[winner_id], task_id, "实库联调已找到老人")
        assert fb_task.result == "实库联调已找到老人"
        closed_alert = await repo.confirm_safe(users[201], ov_family.active_alert.alert_id)
        assert closed_alert.status == "closed"

        # 结单后接单人立即失去位置可见性
        winner_tasks_post = await repo.list_tasks(users[winner_id])
        assert winner_tasks_post[0].elder_latest is None
        ov_winner_post = await repo.get_elder_overview(users[winner_id], DEMO_ELDER_ID)
        assert ov_winner_post.latest_state is None

        # 撤销家属 location 授权后立即阻断位置和轨迹
        await repo.revoke_care_access(users[101], DEMO_ELDER_ID, 201, "location")
        ov_fam_revoked = await repo.get_elder_overview(users[201], DEMO_ELDER_ID)
        assert ov_fam_revoked.latest_state is None
        with pytest.raises(HTTPException) as exc_fam_revoked:
            await repo.get_elder_tracks(users[201], DEMO_ELDER_ID)
        assert exc_fam_revoked.value.status_code == 403
        await repo.grant_care_access(users[101], DEMO_ELDER_ID, CareAccessGrantCreate(user_id=201, scope="location"))
    finally:
        _restore_demo_db()
