"""只允许在一次性无回放数据库内执行。"""

import os
import secrets
from datetime import UTC, datetime, timedelta

import pytest
from httpx import ASGITransport, AsyncClient
from pydantic import SecretStr

from app.main import create_app


@pytest.mark.anyio
async def test_session_boundary():
    app = create_app()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        assert (await c.get("/api/me", headers={"X-User-Id": "501"})).status_code == 401
        assert (await c.get("/api/stream?user_id=501")).status_code == 401
        login = (await c.post("/api/auth/login", json={"user_id": 202})).json()
        headers = {"Authorization": "Bearer " + login["access_token"], "X-User-Id": "501"}
        assert (await c.get("/api/me", headers=headers)).json()["user"]["user_id"] == 202
        (await c.post("/api/auth/logout", headers=headers)).raise_for_status()
        assert (await c.get("/api/me", headers=headers)).status_code == 401
        headers["Authorization"] += "x"
        assert (await c.get("/api/me", headers=headers)).status_code == 401


@pytest.mark.anyio
@pytest.mark.skipif(not os.getenv("PATHGUARD_LIVE_TEST"), reason="仅无回放临时库")
async def test_device_and_management(monkeypatch):
    app = create_app()
    container = app.state.container
    assert not container.simulators
    secret = secrets.token_hex(24)
    monkeypatch.setattr(
        container.settings, "user_credentials", {uid: SecretStr(secret) for uid in [501, 202, 620, 621]}
    )
    device_key = secrets.token_hex(24)
    monkeypatch.setattr(
        container.settings, "device_credentials", {810: SecretStr(device_key), 811: SecretStr(device_key)}
    )
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app=app), base_url="http://test/api/") as c,
    ):

        async def login(uid):
            r = await c.post("auth/login", json={"user_id": uid, "credential": secret})
            r.raise_for_status()
            return {"Authorization": "Bearer " + r.json()["access_token"]}

        assert (await c.post("auth/login", json={"user_id": 501})).status_code == 401
        admin = await login(501)
        family = await login(202)
        profile = {"user_id": 620, "role": "elder", "name": "测试账户", "community": "测试社区", "elder_id": 20}
        assert (await c.post("manage/users", headers=family, json=profile)).status_code == 403
        (await c.post("manage/users", headers=admin, json=profile)).raise_for_status()
        worker_profile = {"user_id": 621, "role": "worker", "name": "测试网格员", "community": "测试社区"}
        (await c.post("manage/users", headers=admin, json=worker_profile)).raise_for_status()
        owner = await login(620)
        worker = await login(621)
        assert (await c.get("me?elder_id=20", headers=owner)).json()["user"]["elder_id"] == 20
        access = "elders/20/access"
        assert (await c.post(access, headers=owner, json={"user_id": 621, "scope": "location"})).status_code == 422
        assert (await c.post(access, headers=owner, json={"user_id": 621, "scope": "health"})).status_code == 422
        for uid, scope in [(202, "health"), (202, "location"), (202, "alert")]:
            (await c.post(access, headers=owner, json={"user_id": uid, "scope": scope})).raise_for_status()
        assert (await c.get("elders/20/tracks", headers=worker)).status_code == 403
        for device in [810, 811]:
            (await c.put(f"manage/devices/{device}", headers=admin, json={"status": "online"})).raise_for_status()
        t = datetime.now(UTC) - timedelta(hours=2)

        def at(i):
            return (t + timedelta(seconds=i)).isoformat()

        item = {"device_id": 810, "elder_id": 20, "bind_time": at(0)}
        r = await c.post("manage/bindings", headers=admin, json=item)
        r.raise_for_status()
        bid = r.json()["binding_id"]
        assert (await c.post("manage/bindings", headers=admin, json=dict(item, device_id=811))).status_code == 409
        dev = {"Authorization": "Bearer " + device_key, "X-Device-Id": "810"}
        trip = {"binding_id": bid, "trip_id": 1, "route_name": "步行", "started_at": at(1)}
        assert (await c.post("trips", headers={**dev, "X-Device-Id": "811"}, json=trip)).status_code == 403
        assert (await c.post("trips", headers=dev, json=dict(trip, started_at=at(-1)))).status_code == 422
        (await c.post("trips", headers=dev, json=trip)).raise_for_status()

        def point(i, lat=30.30, tid=1):
            return {"binding_id": bid, "trip_id": tid, "lon": 120.13, "lat": lat, "recorded_at": at(i), "battery": 92}

        assert (await c.post("locations", headers=dev, json=[point(2), point(2)])).status_code == 409
        r = await c.post("locations", headers=dev, json=[point(12, 30.3001), point(2)])
        r.raise_for_status()
        assert r.json() == {"inserted": 2}
        (await c.post("locations", headers=dev, json=point(22, 30.3002))).raise_for_status()
        (await c.patch(f"trips/{bid}/1/end", headers=dev, json={"ended_at": at(30)})).raise_for_status()
        assert (await c.post("locations", headers=dev, json=point(32))).status_code == 409
        pulse = {"binding_id": bid, "recorded_at": at(20), "bpm": 78}
        assert (
            await c.post("elders/20/heart-rate", headers=dev, json=dict(pulse, recorded_at=at(-1)))
        ).status_code == 422
        (await c.post("elders/20/heart-rate", headers=dev, json=pulse)).raise_for_status()
        assert (await c.get("elders/20/health-events", headers=family)).json()[0]["value"] == 78
        url = "elders/20/corridors"
        spec = {"route_name": "步行", "day_type": "daily", "start_time": "00:00", "end_time": "23:59:59"}
        r = await c.post(url, headers=family, json=spec)
        r.raise_for_status()
        cid = r.json()["corridor_id"]
        (await c.put(f"manage/trips/{bid}/1?confirmed=true", headers=family)).raise_for_status()
        (await c.patch(f"{url}/{cid}", headers=owner, json={"route_name": "步行"})).raise_for_status()
        (await c.post(f"corridors/{cid}/rebuild", headers=family)).raise_for_status()
        assert (await c.get(url, headers=family)).json()[0]["area_m2"] > 0
        line = {"name": "路段", "geometry": {"type": "LineString", "coordinates": [[120.13, 30.3], [120.14, 30.31]]}}
        r = await c.post("manage/walkways", headers=admin, json=line)
        r.raise_for_status()
        (await c.put(f"manage/walkways/{r.json()['path_id']}", headers=admin, json=line)).raise_for_status()
        poly = {
            "name": "危险",
            "forbidden": False,
            "geometry": {
                "type": "Polygon",
                "coordinates": [[[120.13, 30.30], [120.14, 30.31], [120.13, 30.31], [120.13, 30.30]]],
            },
        }
        r = await c.post("manage/zones", headers=admin, json=poly)
        r.raise_for_status()
        zone = f"manage/zones/{r.json()['zone_id']}"
        data = {"name": "警示", "forbidden": False, "lon": 120.13, "lat": 30.30065, "radius": 5}
        (await c.put(zone, headers=admin, json=data)).raise_for_status()
        (await c.post("trips", headers=dev, json=dict(trip, trip_id=2, started_at=at(40)))).raise_for_status()

        async def alert():
            return (await c.get("alerts?elder_id=20", headers=family)).json()[0]

        (await c.post("locations", headers=dev, json=point(50, 30.30055, 2))).raise_for_status()
        a = await alert()
        assert a["level"] == 2 and "near_danger" in a["reason"]
        (
            await c.post("locations", headers=dev, json=[point(60, 30.30057, 2), point(70, 30.30059, 2)])
        ).raise_for_status()
        a = await alert()
        assert a["level"] == 3 and "deviation" in a["reason"]
        (await c.put(zone, headers=admin, json=dict(data, forbidden=True))).raise_for_status()
        (await c.post("locations", headers=dev, json=point(80, 30.30065, 2))).raise_for_status()
        assert "forbidden_zone" in (await alert())["reason"]
        assert (await c.delete(zone, headers=admin)).status_code == 409
        (await c.patch(f"trips/{bid}/2/end", headers=dev, json={"ended_at": at(90)})).raise_for_status()
        (await c.patch(f"manage/bindings/{bid}", headers=admin, json={"unbind_time": at(95)})).raise_for_status()
        assert (await c.post("elders/20/heart-rate", headers=dev, json=pulse)).status_code == 403
        (await c.delete(f"{url}/{cid}", headers=owner)).raise_for_status()


@pytest.mark.anyio
async def test_offline_updates_are_filtered(monkeypatch):
    import asyncio
    from contextlib import suppress
    from unittest.mock import AsyncMock

    from app import ingest
    from app.sse import SSEBroadcaster

    bus = SSEBroadcaster()
    family = await bus.subscribe(202)
    admin = await bus.subscribe(501)
    repo = AsyncMock()
    repo.lookup_user.side_effect = lambda uid: uid
    repo.get_user_effective_permissions.side_effect = lambda uid, eid: ["location"] if uid == 202 else ["manage_users"]
    checks = iter([{2}, {2}, set()])
    monkeypatch.setattr(ingest, "offline_ids", AsyncMock(side_effect=lambda _: next(checks)))
    monkeypatch.setattr(ingest, "SCAN_SECONDS", 0.02)
    task = asyncio.create_task(ingest.monitor(repo, bus))
    try:
        for expected in [True, False]:
            event, data = await asyncio.wait_for(family.queue.get(), timeout=1)
            assert event == "status" and data["changes"] == [{"elder_id": 2, "offline": expected}]
        assert admin.queue.empty()
    finally:
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task
