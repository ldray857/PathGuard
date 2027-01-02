"""FastAPI REST API 集成测试。"""

import pytest
from httpx import AsyncClient


@pytest.mark.anyio
async def test_health_users_and_me(async_client: AsyncClient):
    """验证基础健康检查、演示用户（无 doctor、无 201、worker 不可切换）与缺省身份 202。"""
    r_health = await async_client.get("/api/health")
    assert r_health.status_code == 200
    assert r_health.json() == {"status": "ok", "data_mode": "mock"}

    r_users = await async_client.get("/api/users")
    assert r_users.status_code == 200
    users = r_users.json()
    assert len(users) == 10
    assert all(u["role"] != "doctor" and u["user_id"] != 201 for u in users)
    assert all(u["switchable"] is (u["role"] != "worker") for u in users)

    r_me = await async_client.get("/api/me")
    assert r_me.status_code == 200
    assert r_me.json()["user"]["user_id"] == 202


@pytest.mark.anyio
async def test_simulation_seek_accept_feedback_and_confirm_safe(async_client: AsyncClient):
    """端到端测试 seek 至三级告警、并发抢单、反馈、确认平安与图层接口。"""
    # 公共图层
    r_layers = await async_client.get("/api/map/layers", headers={"X-User-Id": "202"})
    assert r_layers.status_code == 200
    layers = r_layers.json()
    assert len(layers["danger_zones"]["features"]) == 2
    assert len(layers["walkways"]["features"]) == 1
    assert len(layers["workers"]["features"]) == 7

    # 沿路网行程出发，注入 SOS 触发自动派单与动态救援（打车送医）
    r_seek = await async_client.post("/api/simulation/control", json={"action": "seek", "index": 0})
    assert r_seek.status_code == 200
    sim = (await async_client.post("/api/simulation/inject", json={"type": "sos"})).json()["data"]
    assert sim["active_alert_level"] == 3
    assert sim["in_corridor"] is True
    assert sim["in_circular_fence"] is True
    assert sim["rescue"]["phase"] in ("waiting_worker", "taxi_to_hospital", "arrived_hospital")
    assert sim["rescue"]["assist_type"] == "sos"
    assert sim["rescue"]["destination_type"] == "hospital"
    await async_client.post("/api/simulation/control", json={"action": "pause"})

    # 网格员甲可见任务但无位置
    r_tasks_311 = await async_client.get("/api/tasks", headers={"X-User-Id": "311"})
    assert r_tasks_311.status_code == 200
    task = r_tasks_311.json()[0]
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
        json={"result": "已找到陈奶奶，准备护送回家"},
    )
    assert r_fb.status_code == 200
    assert r_fb.json()["result"] == "已找到陈奶奶，准备护送回家"

    # 获 health 授权的家属可查询健康事件且无坐标；管理员查询轨迹被 403 阻断
    r_health_fam = await async_client.get("/api/elders/2/health-events", headers={"X-User-Id": "202"})
    assert r_health_fam.status_code == 200
    assert len(r_health_fam.json()) >= 2
    r_track_admin = await async_client.get("/api/elders/2/tracks", headers={"X-User-Id": "501"})
    assert r_track_admin.status_code == 403

    # 家属确认平安后，任务关闭且接单人不再看到位置
    r_alerts = await async_client.get("/api/alerts", headers={"X-User-Id": "202"})
    alert_id = r_alerts.json()[0]["alert_id"]
    r_safe = await async_client.post(f"/api/alerts/{alert_id}/confirm-safe", headers={"X-User-Id": "202"})
    assert r_safe.status_code == 200
    assert r_safe.json()["status"] == "closed"

    r_after = await async_client.get("/api/tasks", headers={"X-User-Id": winner_id})
    assert r_after.json()[0]["elder_latest"] is None

    # 注入 SOS 事件与重置（重置后救援状态清空）
    r_sos = await async_client.post("/api/simulation/inject", json={"type": "sos"})
    assert r_sos.status_code == 200
    assert r_sos.json()["data"]["active_alert_level"] == 3

    r_reset = await async_client.post("/api/simulation/control", json={"action": "reset"})
    assert r_reset.status_code == 200
    assert r_reset.json()["status"] == "idle"
    assert r_reset.json()["rescue"]["phase"] == "none"


@pytest.mark.anyio
async def test_familiar_place_crud_and_settings(async_client: AsyncClient):
    """验证常去地点增删及老人自动协助开关权限。"""
    # 家属新增常去地点
    r_create = await async_client.post(
        "/api/elders/2/familiar-places",
        headers={"X-User-Id": "202"},
        json={"name": "社区书屋", "place_type": "library", "lon": 120.132, "lat": 30.308, "radius_m": 20.0},
    )
    assert r_create.status_code == 200
    place_id = r_create.json()["place_id"]

    # 老人无法删除家属自建地点，家属可删除
    r_del_elder = await async_client.delete(f"/api/familiar-places/{place_id}", headers={"X-User-Id": "102"})
    assert r_del_elder.status_code == 403
    r_del_fam = await async_client.delete(f"/api/familiar-places/{place_id}", headers={"X-User-Id": "202"})
    assert r_del_fam.status_code == 200

    # 自动协助设置仅老人可修改
    r_set_fam = await async_client.patch(
        "/api/elders/2/settings",
        headers={"X-User-Id": "202"},
        json={"auto_assist_enabled": False},
    )
    assert r_set_fam.status_code == 403
    r_set_elder = await async_client.patch(
        "/api/elders/2/settings",
        headers={"X-User-Id": "102"},
        json={"auto_assist_enabled": False},
    )
    assert r_set_elder.status_code == 200
    assert r_set_elder.json()["auto_assist_enabled"] is False


@pytest.mark.anyio
async def test_stale_replay_actions(async_client: AsyncClient):
    """旧窗口的确认与接单请求不能命中重建后的新记录。"""
    async def seek() -> dict:
        response = await async_client.post("/api/simulation/control", json={"action": "seek", "index": 0})
        response.raise_for_status()
        await async_client.post("/api/simulation/inject", json={"type": "sos"})
        return (await async_client.get("/api/tasks")).json()[0]

    old = await seek()
    await async_client.post("/api/simulation/control", json={"action": "reset"})
    new = await seek()
    assert old["alert_id"] != new["alert_id"]
    assert old["task_id"] != new["task_id"]
    assert (await async_client.post(f"/api/alerts/{old['alert_id']}/confirm-safe")).status_code == 404
    worker = {"X-User-Id": "311"}
    assert (await async_client.post(f"/api/tasks/{old['task_id']}/accept", headers=worker)).status_code == 404
    assert (await async_client.get("/api/tasks")).json()[0]["assignee_id"] is None


@pytest.mark.anyio
async def test_feedback_validation_and_closure(async_client: AsyncClient):
    await async_client.post("/api/simulation/control", json={"action": "seek", "index": 0})
    await async_client.post("/api/simulation/inject", json={"type": "sos"})
    task = (await async_client.get("/api/tasks")).json()[0]
    worker = {"X-User-Id": "311"}
    url = f"/api/tasks/{task['task_id']}"
    (await async_client.post(url + "/accept", headers=worker)).raise_for_status()

    async def feedback(text: str) -> int:
        response = await async_client.post(url + "/feedback", headers=worker, json={"result": text})
        return response.status_code

    assert await feedback("  \t ") == 422
    assert await feedback(" 已找到 ") == 200
    alert = f"/api/alerts/{task['alert_id']}"
    (await async_client.post(alert + "/confirm-safe")).raise_for_status()
    history = (await async_client.get(alert + "/history")).json()
    assert await feedback("结单后覆盖") == 409
    assert (await async_client.get("/api/tasks")).json()[0]["result"] == "已找到"
    assert (await async_client.get(alert + "/history")).json() == history


@pytest.mark.anyio
async def test_nearby_workers_hospitals_and_rescue_flows(async_client: AsyncClient, app):
    """验证 5km 周边动态网格员、医院 POI 缩放过滤与护送回家/打车送医救援状态机。"""
    # 周边 5km 网格员查询与 1 秒刷新窗口（初始/暂停静止时不推进，播放时 1 Hz 推进）
    r1 = await async_client.get("/api/elders/2/nearby-workers?radius_m=5000")
    assert r1.status_code == 200
    d1 = r1.json()
    assert d1["refresh_interval_seconds"] == 1
    assert len(d1["workers"]) >= 4
    assert all(w["distance_m"] <= 5000.0 for w in d1["workers"])
    # 初始未播放时 force=true 仅刷新查询，不得推进网格员位置
    r_idle = await async_client.get("/api/elders/2/nearby-workers?radius_m=5000&force=true")
    assert r_idle.status_code == 200
    p1 = {w["user_id"]: (w["lon"], w["lat"]) for w in d1["workers"]}
    p_idle = {w["user_id"]: (w["lon"], w["lat"]) for w in r_idle.json()["workers"]}
    assert sum(1 for uid in p1 if uid in p_idle and p1[uid] != p_idle[uid]) == 0
    # 模拟点击播放推进后，在岗网格员应发生位移
    await async_client.post("/api/simulation/control", json={"action": "start", "speed": 30})
    app.state.container.mock_repo.tick_workers(1.0)
    r2 = await async_client.get("/api/elders/2/nearby-workers?radius_m=5000&force=true")
    assert r2.status_code == 200
    p2 = {w["user_id"]: (w["lon"], w["lat"]) for w in r2.json()["workers"]}
    assert sum(1 for uid in p1 if uid in p2 and p1[uid] != p2[uid]) >= 3
    # 暂停后 force=true 不得继续推进网格员位置
    await async_client.post("/api/simulation/control", json={"action": "pause"})
    r_paused = await async_client.get("/api/elders/2/nearby-workers?radius_m=5000&force=true")
    p_paused = {w["user_id"]: (w["lon"], w["lat"]) for w in r_paused.json()["workers"]}
    assert sum(1 for uid in p2 if uid in p_paused and p2[uid] != p_paused[uid]) == 0

    # 拖动时间条（前进/后退/回起点）应确定性同步网格员位置
    await async_client.post("/api/simulation/control", json={"action": "seek", "index": 0})
    p_t0 = {w["user_id"]: (w["lon"], w["lat"]) for w in (await async_client.get("/api/elders/2/nearby-workers?radius_m=5000")).json()["workers"]}
    await async_client.post("/api/simulation/control", json={"action": "seek", "index": 180})
    p_t180 = {w["user_id"]: (w["lon"], w["lat"]) for w in (await async_client.get("/api/elders/2/nearby-workers?radius_m=5000")).json()["workers"]}
    assert sum(1 for uid in p_t0 if uid in p_t180 and p_t0[uid] != p_t180[uid]) >= 3
    await async_client.post("/api/simulation/control", json={"action": "seek", "index": 0})
    p_back = {w["user_id"]: (w["lon"], w["lat"]) for w in (await async_client.get("/api/elders/2/nearby-workers?radius_m=5000")).json()["workers"]}
    assert p_back == p_t0

    # 医院 POI：zoom < 13 必须返回空集合；zoom >= 13 返回研究区（四城区）内真实医院
    h_low = await async_client.get("/api/hospitals?bbox=120.1,30.2,120.2,30.35&zoom=12")
    assert h_low.status_code == 200
    assert h_low.json()["features"] == []
    h_high = await async_client.get("/api/hospitals?bbox=119.8,29.95,120.5,30.5&zoom=14")
    assert h_high.status_code == 200
    feats = h_high.json()["features"]
    assert len(feats) == 104
    assert all(f["properties"]["district"] in {"拱墅区", "上城区", "西湖区", "滨江区"} for f in feats)
    nearest = await async_client.get("/api/hospitals/nearest?elder_id=2&limit=3")
    assert nearest.status_code == 200
    assert len(nearest.json()["hospitals"]) == 3
    assert nearest.json()["hospitals"][0]["distance_m"] > 0
    emergency = await async_client.get("/api/hospitals/nearest?elder_id=2&limit=3&emergency_only=true")
    assert emergency.status_code == 200
    assert emergency.json()["hospitals"][0]["kind"] in ("综合医院", "中医院")
    for h in emergency.json()["hospitals"]:
        assert all(bad not in h["name"] for bad in ("美容", "整形", "口腔", "医美", "儿童", "妇幼"))

    # 普通求助：触发后不再沿原路线前进，依次进入 waiting_worker -> escorting_home -> completed_home
    await async_client.post("/api/simulation/control", json={"action": "seek", "index": 15})
    r_assist = await async_client.post("/api/simulation/inject", json={"type": "assist"})
    assert r_assist.status_code == 200
    await async_client.post("/api/simulation/control", json={"action": "pause"})
    st = r_assist.json()["data"]
    assert st["rescue"]["phase"] == "waiting_worker"
    assert st["rescue"]["assist_type"] == "normal"
    assert st["rescue"]["destination_type"] == "home"
    phases = {st["rescue"]["phase"]}
    for _ in range(120):
        step_st = (await async_client.post("/api/simulation/control", json={"action": "step"})).json()
        phases.add(step_st["rescue"]["phase"])
        assert step_st["current_index"] == 15  # 未沿原轨迹推进
        if step_st["rescue"]["phase"] == "completed_home":
            break
    assert {"waiting_worker", "escorting_home", "completed_home"}.issubset(phases)

    # SOS 求助：waiting_worker -> taxi_to_hospital -> arrived_hospital（目标为真实杭州医院，且路线沿路网折线）
    await async_client.post("/api/simulation/control", json={"action": "seek", "index": 15})
    r_sos = await async_client.post("/api/simulation/inject", json={"type": "sos"})
    assert r_sos.status_code == 200
    await async_client.post("/api/simulation/control", json={"action": "pause"})
    sos_st = r_sos.json()["data"]
    assert sos_st["rescue"]["destination_type"] == "hospital"
    sos_phases = {sos_st["rescue"]["phase"]}
    taxi_route_max_pts = 0
    for _ in range(120):
        step_st = (await async_client.post("/api/simulation/control", json={"action": "step"})).json()
        sos_phases.add(step_st["rescue"]["phase"])
        if step_st["rescue"]["phase"] == "taxi_to_hospital":
            taxi_route_max_pts = max(taxi_route_max_pts, len(step_st["rescue"]["route_coords"]))
        assert step_st["current_index"] == 15
        if step_st["rescue"]["phase"] == "arrived_hospital":
            break
    assert {"waiting_worker", "taxi_to_hospital", "arrived_hospital"}.issubset(sos_phases)
    assert taxi_route_max_pts >= 10
