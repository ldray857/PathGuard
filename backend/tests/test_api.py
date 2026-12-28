"""FastAPI REST API 集成测试。"""

import pytest
from httpx import AsyncClient


@pytest.mark.anyio
async def test_health_users_and_me(async_client: AsyncClient):
    """验证基础健康检查、7 演示用户与缺省身份 201。"""
    r_health = await async_client.get("/api/health")
    assert r_health.status_code == 200
    assert r_health.json() == {"status": "ok", "data_mode": "mock"}

    r_users = await async_client.get("/api/users")
    assert r_users.status_code == 200
    assert len(r_users.json()) == 7

    r_me = await async_client.get("/api/me")
    assert r_me.status_code == 200
    assert r_me.json()["user"]["user_id"] == 201


@pytest.mark.anyio
async def test_simulation_seek_accept_feedback_and_confirm_safe(async_client: AsyncClient):
    """端到端测试 seek 至三级告警、并发抢单、反馈、确认平安与图层接口。"""
    # 公共图层
    r_layers = await async_client.get("/api/map/layers", headers={"X-User-Id": "201"})
    assert r_layers.status_code == 200
    layers = r_layers.json()
    assert len(layers["danger_zones"]["features"]) == 1
    assert len(layers["walkways"]["features"]) == 1
    assert len(layers["workers"]["features"]) == 3

    # seek 到 108（08:18:00，L3 告警 + 自动派单）
    r_seek = await async_client.post("/api/simulation/control", json={"action": "seek", "index": 108})
    assert r_seek.status_code == 200
    sim = r_seek.json()
    assert sim["active_alert_level"] == 3
    assert sim["in_corridor"] is False
    assert sim["in_circular_fence"] is True

    # 网格员甲可见任务但无位置
    r_tasks_301 = await async_client.get("/api/tasks", headers={"X-User-Id": "301"})
    assert r_tasks_301.status_code == 200
    task = r_tasks_301.json()[0]
    assert task["elder_latest"] is None
    task_id = task["task_id"]

    # 并发抢单演示：1 成功 + 1 冲突
    r_race = await async_client.post(f"/api/tasks/{task_id}/concurrent-accept-demo")
    assert r_race.status_code == 200
    results = r_race.json()["results"]
    winners = [item for item in results if item["accepted"]]
    assert len(winners) == 1
    winner_id = str(winners[0]["user_id"])

    # 接单人提交反馈
    r_fb = await async_client.post(
        f"/api/tasks/{task_id}/feedback",
        headers={"X-User-Id": winner_id},
        json={"result": "已找到王奶奶，准备护送回家"},
    )
    assert r_fb.status_code == 200
    assert r_fb.json()["result"] == "已找到王奶奶，准备护送回家"

    # 医生查询健康事件无坐标；管理员查询轨迹被 403 阻断
    r_health_doc = await async_client.get("/api/elders/1/health-events", headers={"X-User-Id": "401"})
    assert r_health_doc.status_code == 200
    r_track_admin = await async_client.get("/api/elders/1/tracks", headers={"X-User-Id": "501"})
    assert r_track_admin.status_code == 403

    # 家属确认平安后，任务关闭且接单人不再看到位置
    r_alerts = await async_client.get("/api/alerts", headers={"X-User-Id": "201"})
    alert_id = r_alerts.json()[0]["alert_id"]
    r_safe = await async_client.post(f"/api/alerts/{alert_id}/confirm-safe", headers={"X-User-Id": "201"})
    assert r_safe.status_code == 200
    assert r_safe.json()["status"] == "closed"

    r_after = await async_client.get("/api/tasks", headers={"X-User-Id": winner_id})
    assert r_after.json()[0]["elder_latest"] is None

    # 注入 SOS 事件与重置
    r_sos = await async_client.post("/api/simulation/inject", json={"type": "sos"})
    assert r_sos.status_code == 200
    assert r_sos.json()["data"]["active_alert_level"] == 3

    r_reset = await async_client.post("/api/simulation/control", json={"action": "reset"})
    assert r_reset.status_code == 200
    assert r_reset.json()["status"] == "idle"


@pytest.mark.anyio
async def test_familiar_place_crud_and_settings(async_client: AsyncClient):
    """验证常去地点增删及老人自动协助开关权限。"""
    # 家属新增常去地点
    r_create = await async_client.post(
        "/api/elders/1/familiar-places",
        headers={"X-User-Id": "201"},
        json={"name": "社区书屋", "place_type": "library", "lon": 120.132, "lat": 30.308, "radius_m": 20.0},
    )
    assert r_create.status_code == 200
    place_id = r_create.json()["place_id"]

    # 老人无法删除家属自建地点，家属可删除
    r_del_elder = await async_client.delete(f"/api/familiar-places/{place_id}", headers={"X-User-Id": "101"})
    assert r_del_elder.status_code == 403
    r_del_fam = await async_client.delete(f"/api/familiar-places/{place_id}", headers={"X-User-Id": "201"})
    assert r_del_fam.status_code == 200

    # 自动协助设置仅老人可修改
    r_set_fam = await async_client.patch(
        "/api/elders/1/settings",
        headers={"X-User-Id": "201"},
        json={"auto_assist_enabled": False},
    )
    assert r_set_fam.status_code == 403
    r_set_elder = await async_client.patch(
        "/api/elders/1/settings",
        headers={"X-User-Id": "101"},
        json={"auto_assist_enabled": False},
    )
    assert r_set_elder.status_code == 200
    assert r_set_elder.json()["auto_assist_enabled"] is False
