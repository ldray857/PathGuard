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

        async def control(action, **params):
            result = await client.post("/api/simulation/control", json={"action": action, **params})
            result.raise_for_status()
            return result.json()

        async def points():
            r = await client.get("/api/elders/1/tracks?trip_id=6")
            return r.json()["summary"]["total_points"]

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
