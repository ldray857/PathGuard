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


@pytest.mark.anyio
async def test_sos_taxi_route_follows_road_network(async_client: AsyncClient, app):
    """SOS 打车送医应沿真实路网规划折线（多节点、非直线插值）而非两点直线。"""
    import math

    from app.spatial import lonlat_to_metric

    await async_client.post("/api/simulation/control", json={"action": "seek", "index": 10})
    r_sos = await async_client.post("/api/simulation/inject", json={"type": "sos"})
    assert r_sos.status_code == 200
    await async_client.post("/api/simulation/control", json={"action": "pause"})

    sim = app.state.container.simulator
    route = sim.rescue.transport_route
    assert len(route) >= 6, f"Expected multi-vertex road route, got {len(route)} pts"
    origin, dest = route[0], route[-1]
    straight = math.hypot(dest[0] - origin[0], dest[1] - origin[1])
    road_len = sum(math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(route, route[1:], strict=False))
    assert road_len > straight * 1.03, f"Route looks like straight line: road={road_len:.1f}m straight={straight:.1f}m"

    # 推进至打车送医阶段后，对外返回的 route_coords 亦应保留多节点路网折线
    phase = sim.rescue.phase
    for _ in range(15):
        if phase == "taxi_to_hospital":
            break
        st = (await async_client.post("/api/simulation/control", json={"action": "step"})).json()
        phase = st["rescue"]["phase"]
    assert phase == "taxi_to_hospital"
    st = (await async_client.get("/api/simulation/state")).json()
    coords = st["rescue"]["route_coords"]
    assert len(coords) >= 6
    pts = [lonlat_to_metric(c[0], c[1]) for c in coords]
    a, b = pts[0], pts[-1]
    dx, dy = b.x - a.x, b.y - a.y
    seg_len = math.hypot(dx, dy)
    max_perp = max(abs(dx * (a.y - p.y) - (a.x - p.x) * dy) / seg_len for p in pts[1:-1])
    assert max_perp > 15.0, f"SOS route points are nearly collinear (max deviation {max_perp:.1f}m)"
