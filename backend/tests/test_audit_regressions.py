"""针对后端全盘体检修复 Bug 的回归测试。"""

import time

import pytest
from httpx import AsyncClient
from shapely.geometry import LineString, Point

from app.auth import issue, verified
from app.constants import DEMO_ELDER_ID
from app.repositories.mock_repo import MockPathGuardRepository
from app.rules import compute_alert_level
from app.spatial import compute_guidance
from app.sse import SSEBroadcaster


def test_assist_alert_level_is_two():
    """普通求助 assist 应推导为 2 级，与 PostGIS 演示库一致。"""
    assert compute_alert_level(["assist"]) == 2
    assert compute_alert_level(["deviation", "assist"]) == 2
    assert compute_alert_level(["assist", "sos"]) == 3


def test_compute_guidance_skips_empty_walkway():
    """空步道几何不应导致最近步道距离变为 NaN。"""
    guidance = compute_guidance(Point(0.0, 0.0), Point(10.0, 0.0), [("空步道", LineString())])
    assert guidance.distance_to_walkway_m == 0.0
    assert guidance.distance_m == 10.0


@pytest.mark.anyio
async def test_mock_overview_hides_circular_fence_when_unauthorized(mock_repo: MockPathGuardRepository):
    """无定位权限角色（管理员、未接单网格员、已撤销授权家属）不应看到 circular_fence 坐标。"""
    users = {u.user_id: u for u in await mock_repo.list_users()}
    assert (await mock_repo.get_elder_overview(users[202], DEMO_ELDER_ID)).circular_fence is not None
    assert (await mock_repo.get_elder_overview(users[501], DEMO_ELDER_ID)).circular_fence is None
    assert (await mock_repo.get_elder_overview(users[311], DEMO_ELDER_ID)).circular_fence is None

    await mock_repo.revoke_care_access(users[102], DEMO_ELDER_ID, 202, "location")
    assert (await mock_repo.get_elder_overview(users[202], DEMO_ELDER_ID)).circular_fence is None


@pytest.mark.anyio
async def test_nearby_workers_auth_and_cache_invalidation(async_client: AsyncClient):
    """nearby-workers 应阻断管理员与未接单网格员，并在撤销 location 授权后不再返回缓存的实时坐标。"""
    assert (await async_client.get("/api/elders/2/nearby-workers", headers={"X-User-Id": "501"})).status_code == 403
    assert (await async_client.get("/api/elders/2/nearby-workers", headers={"X-User-Id": "311"})).status_code == 403

    # 先推进老人离开家，再以家属 202 写入 30s 缓存
    await async_client.post("/api/simulation/control", json={"action": "seek", "index": 40})
    r_live = await async_client.get("/api/elders/2/nearby-workers?radius_m=5000")
    assert r_live.status_code == 200
    live_pos = (r_live.json()["elder_lon"], r_live.json()["elder_lat"])

    # 老人撤销家属 location 权限（保留 assist），再查询应回落至家中而非命中 live 缓存
    r_rev = await async_client.delete("/api/elders/2/access/202/location", headers={"X-User-Id": "102"})
    assert r_rev.status_code == 200
    r_after = await async_client.get("/api/elders/2/nearby-workers?radius_m=5000")
    assert r_after.status_code == 200
    after_pos = (r_after.json()["elder_lon"], r_after.json()["elder_lat"])
    assert after_pos != live_pos


@pytest.mark.anyio
async def test_rescue_privacy_and_confirm_safe_stops_rescue(async_client: AsyncClient, app):
    """public_progress/demo-all 不向无权限角色泄露 rescue 坐标；确认平安会停止进行中的救援。"""
    await async_client.post("/api/simulation/control", json={"action": "seek", "index": 15})
    r_assist = await async_client.post("/api/simulation/inject", json={"type": "assist"})
    assert r_assist.status_code == 200
    assert r_assist.json()["data"]["active_alert_level"] == 2

    sim = app.state.container.simulator
    assert "rescue" not in sim.public_progress()
    admin_prog = await sim.progress_for_user(501)
    assert admin_prog["rescue"]["phase"] == "none"
    assert admin_prog["rescue"]["worker_lon"] is None
    fam_prog = await sim.progress_for_user(202)
    assert fam_prog["rescue"]["phase"] != "none"

    demo_all_admin = await async_client.post(
        "/api/simulation/demo-all",
        headers={"X-User-Id": "501"},
        json={"action": "pause"},
    )
    assert demo_all_admin.status_code == 200
    assert demo_all_admin.json()["data"]["walkers"][0]["rescue"]["phase"] == "none"

    alerts = (await async_client.get("/api/alerts", headers={"X-User-Id": "202"})).json()
    alert_id = alerts[0]["alert_id"]
    r_safe = await async_client.post(f"/api/alerts/{alert_id}/confirm-safe", headers={"X-User-Id": "202"})
    assert r_safe.status_code == 200
    assert sim.rescue.active is False
    st = (await async_client.get("/api/simulation/state", headers={"X-User-Id": "202"})).json()
    assert st["rescue"]["phase"] == "none"


@pytest.mark.anyio
async def test_drift_before_start_and_duplicate_disconnect_409(async_client: AsyncClient):
    """Mock 模式下开跑前注入漂移应正确计为 1 个 drift；重复断联/重连返回 409。"""
    r_drift = await async_client.post("/api/simulation/inject", json={"type": "drift"})
    assert r_drift.status_code == 200
    tracks = (await async_client.get("/api/elders/2/tracks")).json()
    assert tracks["summary"]["drift_points"] == 1

    assert (await async_client.post("/api/simulation/inject", json={"type": "reconnect"})).status_code == 409
    assert (await async_client.post("/api/simulation/inject", json={"type": "disconnect"})).status_code == 200
    for event in ("drift", "return_corridor"):
        assert (await async_client.post("/api/simulation/inject", json={"type": event})).status_code == 409
        assert (await async_client.get("/api/simulation/state")).json()["offline"] is True
    assert (await async_client.post("/api/simulation/inject", json={"type": "disconnect"})).status_code == 409
    assert (await async_client.post("/api/simulation/inject", json={"type": "reconnect"})).status_code == 200


@pytest.mark.anyio
async def test_sse_broadcaster_isolates_errors_and_dedups_user():
    """单个订阅者构建载荷抛错不影响其他订阅者，且同一 user_id 仅调用一次构建函数。"""
    bus = SSEBroadcaster()
    sub_bad = await bus.subscribe(101)
    sub_ok1 = await bus.subscribe(202)
    sub_ok2 = await bus.subscribe(202)
    calls: list[int] = []

    async def builder(uid: int):
        calls.append(uid)
        if uid == 101:
            raise RuntimeError("boom")
        return {"uid": uid}

    await bus.publish_per_user("tick", builder)
    assert calls == [101, 202]
    assert sub_bad.queue.empty()
    assert (await sub_ok1.queue.get()) == ("tick", {"uid": 202})
    assert (await sub_ok2.queue.get()) == ("tick", {"uid": 202})


@pytest.mark.anyio
async def test_auth_stream_cookie_remaining_ttl_and_strict_digits(async_client: AsyncClient, app):
    """stream cookie max-age 不超过令牌剩余有效期；非规范数字 token 段被拒绝。"""
    from fastapi import HTTPException
    from starlette.requests import Request

    token = issue(202)
    r_stream = await async_client.post(
        "/api/auth/stream",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert r_stream.status_code == 200
    set_cookie = r_stream.headers.get("set-cookie", "")
    assert "Max-Age=" in set_cookie

    # 伪造带 + 号的 uid 段应被拒绝
    import hashlib
    import hmac

    from app.auth import _KEY

    bad_body = f"+202.{int(time.time()) + 60}.abcdef"
    bad_sig = hmac.new(_KEY, bad_body.encode(), hashlib.sha256).hexdigest()
    scope = {
        "type": "http",
        "method": "GET",
        "path": "/api/me",
        "headers": [],
        "query_string": b"",
        "app": app,
    }
    req = Request(scope)
    with pytest.raises(HTTPException) as exc:
        await verified(req, f"{bad_body}.{bad_sig}")
    assert exc.value.status_code == 401


def test_rules_no_active_corridor_returns_none():
    """无适用习惯走廊时，规则引擎返回 in_corridor=None（与数据库视图三态语义一致）。"""
    from datetime import datetime

    from app.constants import BEIJING_TZ
    from app.rules import TrackSample, evaluate_valid_point

    sample = TrackSample(
        recorded_at=datetime(2026, 12, 28, 12, 0, 0, tzinfo=BEIJING_TZ),
        point=Point(500000.0, 3350000.0),
        in_corridor=None,
        in_familiar_place=False,
        speed_mps=1.0,
    )
    res = evaluate_valid_point([sample], active_corridors=[], danger_zones=[])
    assert res.has_active_corridor is False
    assert res.in_corridor is None
    assert res.distance_to_corridor_m is None
    assert res.reasons == []


@pytest.mark.anyio
async def test_admin_elders_overview_and_worker_duty_endpoints(async_client: AsyncClient):
    """管理员非演示老人总览接口与网格员实际值班登记接口可用且权限隔离正确。"""
    assert (await async_client.get("/api/manage/elders-overview", headers={"X-User-Id": "202"})).status_code == 403
    r_admin = await async_client.get("/api/manage/elders-overview", headers={"X-User-Id": "501"})
    assert r_admin.status_code == 200
    items = r_admin.json()
    assert len(items) == 1 and items[0]["elder_id"] == 2 and items[0]["bound"] is True

    assert (await async_client.get("/api/manage/duty", headers={"X-User-Id": "202"})).status_code == 403
    r_duty = await async_client.get("/api/manage/duty", headers={"X-User-Id": "311"})
    assert r_duty.status_code == 200
    assert r_duty.json()["registered"] is True and r_duty.json()["on_duty"] is True
    r_off = await async_client.get("/api/manage/duty", headers={"X-User-Id": "317"})
    assert r_off.status_code == 200
    assert r_off.json()["registered"] is True and r_off.json()["on_duty"] is False


def test_worker_ebike_speeds_and_rescue_step(mock_repo: MockPathGuardRepository):
    """验证网格员电动车赶往/巡逻速度提升，且护送步行与打车送医保持合理速度、无 3x 封顶。"""
    from datetime import datetime

    from app.constants import (
        BEIJING_TZ,
        ESCORT_WALK_SPEED_MPS,
        TAXI_SPEED_MPS,
        WORKER_APPROACH_SPEED_MPS,
    )
    from app.services.rescue import RescueStateMachine

    assert 6.5 <= WORKER_APPROACH_SPEED_MPS <= 7.0
    assert ESCORT_WALK_SPEED_MPS == 1.2
    assert TAXI_SPEED_MPS == 9.0

    on_duty_speeds = [w.speed_mps for w in mock_repo._worker_locations.values() if w.on_duty]
    off_duty_speeds = [w.speed_mps for w in mock_repo._worker_locations.values() if not w.on_duty]
    assert len(on_duty_speeds) == 6
    assert all(5.5 <= s <= 6.9 for s in on_duty_speeds)
    assert off_duty_speeds == [0.0]

    ts = datetime(2026, 12, 28, 8, 10, 0, tzinfo=BEIJING_TZ)
    sm = RescueStateMachine()
    sm.start(
        assist_type="normal",
        elder_xy=(500.0, 0.0),
        worker_id=311,
        worker_name="张明",
        worker_xy=(0.0, 0.0),
        destination_type="home",
        destination_name="家",
        destination_xy=(1000.0, 0.0),
        approach_route=[(0.0, 0.0), (500.0, 0.0)],
        transport_route=[(500.0, 0.0), (1000.0, 0.0)],
    )
    assert "骑电动车赶往" in (sm.message or "")
    rem_before = sm.to_schema().remaining_m
    assert rem_before == 500.0
    sm.advance(60.0, ts)
    rem_after = sm.to_schema().remaining_m
    assert rem_after == pytest.approx(500.0 - WORKER_APPROACH_SPEED_MPS * 60.0, abs=0.1)

    sm.phase = "escorting_home"
    sm.advance(60.0, ts)
    assert sm.to_schema().remaining_m == pytest.approx(500.0 - ESCORT_WALK_SPEED_MPS * 60.0, abs=0.1)

    sm.phase = "taxi_to_hospital"
    sm.transport_route = [(500.0, 0.0), (1500.0, 0.0)]
    sm.advance(60.0, ts)
    assert sm.to_schema().remaining_m == pytest.approx(1000.0 - TAXI_SPEED_MPS * 60.0, abs=0.1)

    # < 1.0s 小步长也应精确推进（不再强行放大为 1.0s）
    sm.phase = "waiting_worker"
    sm.approach_route = [(0.0, 0.0), (500.0, 0.0)]
    sm.advance(0.5, ts)
    assert sm.to_schema().remaining_m == pytest.approx(500.0 - WORKER_APPROACH_SPEED_MPS * 0.5, abs=0.1)


@pytest.mark.parametrize("kind,speed", [("normal", 1.2), ("sos", 9.0)])
def test_rescue_keeps_time_after_meeting(kind, speed):
    """到达汇合半径耗时 10 秒，剩余 50 秒应继续护送或送医。"""
    from datetime import datetime

    from app.constants import BEIJING_TZ, RESCUE_ARRIVE_RADIUS_M, WORKER_APPROACH_SPEED_MPS
    from app.services.rescue import RescueStateMachine

    ts = datetime(2026, 12, 28, 8, 0, tzinfo=BEIJING_TZ)
    distance = WORKER_APPROACH_SPEED_MPS * 10 + RESCUE_ARRIVE_RADIUS_M
    for steps in ([60], [10] * 6, [4, 56]):
        sm = RescueStateMachine()
        sm.start(
            assist_type=kind, elder_xy=(0, 0), worker_id=311, worker_name="张明",
            worker_xy=(-distance, 0), destination_type="hospital" if kind == "sos" else "home",
            destination_name="终点", destination_xy=(1000, 0),
            approach_route=[(-distance, 0), (-50, 0), (0, 0)],
            transport_route=[(0, 0), (1000, 0)],
        )
        for dt in steps:
            sm.advance(dt, ts)
        assert sm.elder_xy == pytest.approx((50 * speed, 0))
        assert sm.worker_xy == sm.elder_xy


@pytest.mark.anyio
@pytest.mark.parametrize("event", ["drift", "return_corridor"])
async def test_mock_step_after_event_keeps_time_order(app, event):
    """事件推进模拟时间后，下一采样点仍应有效，后续保持 10 秒采样。"""
    from app.schemas import SimulationControlRequest, SimulationInjectRequest

    sim = app.state.container.simulator
    await sim.control(SimulationControlRequest(action="seek", index=100))
    _, before = await sim.inject(SimulationInjectRequest(type=event))
    first = await sim.control(SimulationControlRequest(action="step"))
    second = await sim.control(SimulationControlRequest(action="step"))
    assert first.sim_time > before.sim_time
    assert (second.sim_time - first.sim_time).total_seconds() == 10
    repo = app.state.container.mock_repo
    assert repo._latest_state.last_valid_at == second.sim_time
    assert repo._latest_state.geom.equals(repo.trajectory[102].point)


@pytest.mark.anyio
async def test_all_speed_multipliers_match_wall_clock(app):
    """验证 1x/5x/15x/30x/60x 全部倍速均严格按 S 秒模拟时间/秒墙钟推进（无 3x 封顶）。"""
    from datetime import timedelta

    from app.constants import DEMO_ELDER_ID
    from app.schemas import SimulationControlRequest

    sim = app.state.container.simulator
    repo = app.state.container.mock_repo

    # idle 态重置后 effective_sim_time 应固定为演示起点 2026-12-28T08:00:00+08:00，不得随现实墙钟漂移
    from datetime import datetime

    from app.constants import BEIJING_TZ

    await sim.control(SimulationControlRequest(action="reset", elder_id=DEMO_ELDER_ID))
    t_idle0 = sim.effective_sim_time()
    assert t_idle0 == datetime(2026, 12, 28, 8, 0, 0, tzinfo=BEIJING_TZ)
    assert repo._worker_elapsed_s[311] == 0.0
    t_idle1 = sim.effective_sim_time()
    assert t_idle1 == t_idle0

    for spd in (1.0, 5.0, 15.0, 30.0, 60.0):
        await sim.control(SimulationControlRequest(action="reset", elder_id=DEMO_ELDER_ID, speed=spd))
        await sim.control(SimulationControlRequest(action="start", elder_id=DEMO_ELDER_ID, speed=spd))
        t0 = sim.effective_sim_time()
        # 模拟经过 1.0s 墙钟时间
        sim._last_wall -= 1.0
        t1 = sim.effective_sim_time()
        assert (t1 - t0).total_seconds() == pytest.approx(spd, abs=0.15)
        # 按同一模拟时间同步网格员，311 张明（5.5 m/s）路程增量（模三角波）应精确等于 5.5 * spd
        repo.sync_workers_to_time(t0, [])
        d0 = repo._worker_elapsed_s[311]
        repo.sync_workers_to_time(t1, [])
        d1 = repo._worker_elapsed_s[311]
        assert d1 - d0 == pytest.approx(spd, abs=0.15)
        await sim.control(SimulationControlRequest(action="pause", elder_id=DEMO_ELDER_ID))
        tp = sim.effective_sim_time()
        assert tp >= t1 - timedelta(seconds=0.05)
