"""临时实库由本地验证脚本建立，普通测试不访问已有数据库。"""

import asyncio
import os

import pytest
from httpx import ASGITransport, AsyncClient

from app.main import create_app


@pytest.mark.anyio
async def test_simulation_privacy(async_client: AsyncClient, app):
    await async_client.post("/api/simulation/control", json={"action": "seek", "index": 108})
    assert "distance_to_home_m" not in app.state.container.simulator.public_progress()
    for uid in ("301", "401", "501"):
        headers = {"X-User-Id": uid}
        r = await async_client.get("/api/simulation/state", headers=headers)
        assert r.json()["distance_to_home_m"] is None
        assert r.json()["in_corridor"] is None
        r = await async_client.post("/api/simulation/control", json={"action": "pause"}, headers=headers)
        assert r.json()["distance_to_danger_m"] is None


@pytest.mark.anyio
@pytest.mark.skipif(os.getenv("DEMO_REPLAY") != "true" or os.getenv("DATA_MODE") != "postgres", reason="仅临时演示库")
async def test_demo_replay():
    app = create_app()
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client,
    ):
        for layer in ("road", "water", "waterway", "poi", "boundary"):
            response = await client.get(f"/api/manage/osm/{layer}")
            response.raise_for_status()
            features = response.json()["features"]
            assert features and not response.json()["truncated"]
            assert len({f["id"] for f in features}) == len(features)
            if layer == "boundary":
                assert {f["properties"]["district"] for f in features} == {"拱墅区", "上城区", "西湖区", "滨江区"}
            if layer == "poi":
                assert all(120.1188 <= f["geometry"]["coordinates"][0] <= 120.1468 for f in features)
        assert (await client.get("/api/manage/osm/road?west=119")).status_code == 422
        assert (await client.get("/api/manage/osm/location_log")).status_code == 422

        async def control(action, **params):
            result = await client.post("/api/simulation/control", json={"action": action, **params})
            result.raise_for_status()
            return result.json()

        async def points():
            r = await client.get("/api/elders/1/tracks?trip_id=6")
            return r.json()["summary"]["total_points"]

        await control("reset",elder_id=1)
        people = range(2,6)
        async def state_for(eid):
            return (await client.get(f"/api/simulation/state?elder_id={eid}")).json()

        await asyncio.gather(*(control("start",elder_id=eid,speed=60) for eid in people))
        async with asyncio.timeout(10):
            while min(s["current_index"] for s in await asyncio.gather(*(state_for(i) for i in people))) < 2:
                await asyncio.sleep(0.1)
        live = (await client.get("/api/manage/walkers")).json()
        assert len([w for w in live if w["point"] and w["status"]=="running"]) == 4
        assert (await client.get("/api/manage/walkers",headers={"X-User-Id":"301"})).status_code==403
        frozen = await control("pause",elder_id=2)
        await control("reset",elder_id=3)
        denied = await client.post("/api/simulation/control", headers={"X-User-Id":"101"},
                                   json={"action":"reset","elder_id":2})
        assert denied.status_code == 403
        await asyncio.sleep(0.5)
        assert (await state_for(2))["current_index"] == frozen["current_index"]
        assert (await state_for(3))["status"] == "idle"
        for eid in (4,5):
            assert (await control("pause",elder_id=eid))["current_index"]>2

        for eid in people:
            samples = (await client.get(f"/api/manage/trips/{eid}")).json()
            assert len(samples)==15 and len({t["meters"] for t in samples})>=3
            assert len({t["started_at"] for t in samples})==15
            for mode in range(3):
                state = await control("scene", elder_id=eid, scenario=mode)
                assert state["elder_id"] == eid and state["in_corridor"]
                assert state["corridor_area_m2"] > 0
                if mode:
                    assert (await control("seek", elder_id=eid, index=state["first_deviation"]))["active_alert_level"] == 1
                end = await control("seek", elder_id=eid, index=state["total_points"] - 1)
                assert end["active_alert_level"] == (mode or None), (eid, mode, end)
                assert end["status"] == "finished"
            other = {"X-User-Id": "101"}
            assert (await client.get(f"/api/simulation/state?elder_id={eid}", headers=other)).json()["last_reported_at"] is None
            assert (await client.post("/api/simulation/inject", headers=other, json={"type": "sos","elder_id":eid})).status_code == 403
            owner = {"X-User-Id": str(100+eid)}
            response = await client.post("/api/simulation/inject", headers=owner, json={"type": "sos","elder_id":eid})
            assert response.json()["data"]["active_alert_level"] == 3
            tasks = (await client.get("/api/tasks")).json()
            assert {t["elder_id"] for t in tasks} == set(range(2,eid+1))
            tasks = [t for t in tasks if t["elder_id"] == eid]
            assert len(tasks[0]["candidate_ids"]) == 2
            assert all((uid-300)//10 == eid-1 for uid in tasks[0]["candidate_ids"])
            assert (await client.post(f"/api/tasks/{tasks[0]['task_id']}/concurrent-accept-demo")).status_code == 200
        await control("reset",elder_id=2)
        assert {t["elder_id"] for t in (await client.get("/api/tasks")).json()} == {3,4,5}
        for eid in (3,4,5):
            assert (await state_for(eid))["active_alert_level"] == 3
            await control("reset",elder_id=eid)
        await control("scene", elder_id=1)
        assert (await control("reset"))["status"] == "idle"
        assert await points() == 0
        assert (await control("step"))["current_index"] == 0
        assert await points() == 1
        for idx, level in [(49, None), (50, 1), (90, 1), (91, 2), (107, 2), (108, 3)]:
            state = await control("seek", index=idx)
            assert state["active_alert_level"] == level
            assert await points() == idx + 1
        assert state["distance_to_corridor_m"] == pytest.approx(166)
        assert state["distance_to_danger_m"] == pytest.approx(14)
        assert state["in_circular_fence"]
        overview = (await client.get("/api/elders/1/overview")).json()
        assert overview["latest_state"]["offline"] is False
        alert = overview["active_alert"]
        history = (await client.get(f"/api/alerts/{alert['alert_id']}/history")).json()
        assert {h["level"] for h in history} == {1, 2, 3}
        tasks = (await client.get("/api/tasks")).json()
        assert len(tasks) == 1
        race = await client.post(f"/api/tasks/{tasks[0]['task_id']}/concurrent-accept-demo")
        users = race.json()["results"]
        assert sorted(u["status_code"] for u in users) == [200, 409]
        winner = next(u for u in users if u["accepted"])
        headers = {"X-User-Id": str(winner["user_id"])}
        assert (await client.get("/api/tasks", headers=headers)).json()[0]["elder_latest"]
        safe = await client.post(f"/api/alerts/{alert['alert_id']}/confirm-safe")
        assert safe.json()["status"] == "closed"
        assert (await client.get("/api/tasks", headers=headers)).json()[0]["elder_latest"] is None
        assert (await client.get("/api/simulation/state")).json()["active_alert_level"] is None
        assert (await control("seek", index=50))["active_alert_level"] == 1
        assert not (await client.get("/api/tasks")).json()
        await control("resume", speed=120)
        async with asyncio.timeout(5):
            while await points() <= 51:
                await asyncio.sleep(0.05)
        paused = await control("pause")
        assert paused["current_index"] > 50
        await asyncio.sleep(0.12)
        assert await points() == paused["current_index"] + 1
        assert (await control("seek", index=180))["status"] == "finished"
        assert await points() == 181

        async def inject(kind):
            response = await client.post("/api/simulation/inject", json={"type": kind})
            response.raise_for_status()
            return response.json()["data"]

        await control("reset")
        drift = await inject("drift")
        assert drift["current_index"] == 0 and drift["active_alert_level"] is None
        summary = (await client.get("/api/elders/1/tracks?trip_id=6")).json()["summary"]
        assert summary["drift_points"] == 1 and summary["total_points"] == 3
        assert (await control("step"))["current_index"] == 1
        await control("seek", index=49)
        offline = await inject("disconnect")
        assert offline["offline"] and await points() == 50
        assert (await client.get("/api/elders/1/overview")).json()["latest_state"]["offline"]
        assert (await client.post("/api/simulation/control", json={"action": "step"})).status_code == 409
        assert not (await inject("reconnect"))["offline"]
        assert (await control("step"))["active_alert_level"] is None
        assert (await control("step"))["active_alert_level"] == 1
        assert (await inject("return_corridor"))["active_alert_level"] is None
        for kind in ("sos", "fall"):
            await control("reset")
            assert (await inject(kind))["active_alert_level"] == 3
            assert len((await client.get("/api/tasks")).json()) == 1
            assert (await inject("return_corridor"))["active_alert_level"] == 3
        await control("seek", index=108)
        assert await points() == 109
        assert (
            await client.post("/api/simulation/inject", json={"type": "fall"}, headers={"X-User-Id": "401"})
        ).status_code == 403

        # 暂停时接单、反馈与关闭均应落在 08:18。
        task = (await client.get("/api/tasks")).json()[0]
        worker = {"X-User-Id": "301"}
        url = f"/api/tasks/{task['task_id']}"
        (await client.post(url + "/accept", headers=worker)).raise_for_status()
        (await client.post(url + "/feedback", headers=worker, json={"result": "找到老人"})).raise_for_status()
        alert_url = f"/api/alerts/{task['alert_id']}"
        (await client.post(alert_url + "/confirm-safe")).raise_for_status()
        events = (await client.get(alert_url + "/history")).json()
        assert len(events) >= 7
        from datetime import datetime

        assert all(
            datetime.fromisoformat(h["changed_at"]) == datetime.fromisoformat(state["sim_time"]) for h in events[-3:]
        )

        admin = {"X-User-Id": "501"}
        assert (await client.get("/api/manage/trips/1", headers=admin)).status_code == 403
        trips = (await client.get("/api/manage/trips/1")).json()
        assert len(trips) == 6 and trips[0]["trip_id"] == 8

        async def area():
            return (await client.get("/api/simulation/state")).json()["corridor_area_m2"]

        before = await area()
        path = "/api/manage/trips/1001/8?confirmed="
        (await client.put(path + "true")).raise_for_status()
        assert await area() > before
        (await client.put(path + "false")).raise_for_status()
        assert await area() == pytest.approx(before)
        assert (await client.put("/api/manage/trips/1001/6?confirmed=true")).status_code == 409
        for i in range(1, 6):
            (await client.put(f"/api/manage/trips/1001/{i}?confirmed=false")).raise_for_status()
        assert await area() == 0
        for i in range(1, 6):
            (await client.put(f"/api/manage/trips/1001/{i}?confirmed=true")).raise_for_status()
        assert await area() == pytest.approx(before)
        point = overview["circular_fence"]["center"]["coordinates"]
        coords = {"lon": point[0], "lat": point[1]}
        zone = dict(**coords, name="出入口", radius=9, forbidden=True)
        assert (await client.post("/api/manage/zones", json=zone)).status_code == 403
        (await client.post("/api/manage/zones", headers=admin, json=zone)).raise_for_status()
        assert await area() < before
        zones = (await client.get("/api/map/layers")).json()["danger_zones"]["features"]
        (await client.delete(f"/api/manage/zones/{zones[-1]['id']}", headers=admin)).raise_for_status()
        assert await area() == pytest.approx(before)
        (await client.put("/api/manage/devices/2002", headers=admin, json={"status": "maintenance"})).raise_for_status()
        assert (await client.get("/api/manage/devices", headers=admin)).json()[-1]["status"] == "maintenance"
        (await client.put("/api/manage/duty", headers=worker, json=dict(**coords, on_duty=False))).raise_for_status()
        await control("seek", index=108)
        assert not (await client.get("/api/tasks", headers=worker)).json()
        task = (await client.get("/api/tasks")).json()[0]
        race = await client.post(f"/api/tasks/{task['task_id']}/concurrent-accept-demo")
        assert sorted(item["user_id"] for item in race.json()["results"]) == [302, 303]
        scope = "/api/elders/1/access"
        elder = {"X-User-Id": "101"}
        (
            await client.post(
                scope,
                headers=elder,
                json={"user_id": 201, "scope": "location", "valid_until": "2026-12-28T08:18:10+08:00"},
            )
        ).raise_for_status()
        assert (await client.get("/api/elders/1/tracks")).status_code == 200
        await control("step")
        assert (await client.get("/api/elders/1/tracks")).status_code == 403
        assert not (await client.get("/api/manage/trips/1")).json()
