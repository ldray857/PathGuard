"""临时实库由本地验证脚本建立，普通测试不访问已有数据库。"""

import asyncio
import os

import pytest
from httpx import ASGITransport, AsyncClient

from app.main import create_app
from tests.conftest import sign_demo_request


@pytest.mark.anyio
async def test_simulation_privacy(async_client: AsyncClient, app):
    await async_client.post("/api/simulation/control", json={"action": "seek", "index": 108})
    assert "distance_to_home_m" not in app.state.container.simulator.public_progress()
    for uid in ("311", "501"):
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
        AsyncClient(event_hooks={"request":[sign_demo_request]},transport=ASGITransport(app=app), base_url="http://test") as client,
    ):
        # 断言 201 不存在、4 位家属各自严格隔离、admin/demo-all 正常、28 名网格员全程陆地道路巡逻
        all_users = (await client.get("/api/users")).json()
        assert all(u["user_id"] != 201 for u in all_users)
        assert all(u["switchable"] is (u["role"] != "worker") for u in all_users)
        for eid in (2, 3, 4, 5):
            fam = {"X-User-Id": str(200 + eid)}
            elders_visible = (await client.get("/api/elders", headers=fam)).json()
            assert [e["elder_id"] for e in elders_visible] == [eid]
            ws = (await client.get("/api/demo/walkers-summary", headers=fam)).json()
            assert [w["elder_id"] for w in ws] == [eid]
            other = 3 if eid == 2 else 2
            assert (await client.get(f"/api/elders/{other}/tracks", headers=fam)).status_code == 403
        admin_ws = (await client.get("/api/demo/walkers-summary", headers={"X-User-Id": "501"})).json()
        assert [w["elder_id"] for w in admin_ws] == [2, 3, 4, 5]

        # SQL 实测：初始时刻与推进 30 步后，全部 28 名网格员 0 人落水、28/28 紧贴真实道路 <= 2m
        repo = app.state.container.repo
        async def check_workers_on_land_roads(stage: str) -> None:
            fam_user = await repo.lookup_user(202)
            assert fam_user is not None
            async with repo.scoped_cursor(fam_user) as cur:
                await cur.execute(
                    """
                    SELECT count(*) AS cnt FROM sw.worker_location wl
                    WHERE EXISTS (SELECT 1 FROM hangzhou_osm.water w WHERE public.ST_Covers(w.geom, wl.geom))
                    """
                )
                water_hits = (await cur.fetchone())["cnt"]
                await cur.execute(
                    """
                    SELECT count(*) AS cnt FROM sw.worker_location wl
                    WHERE NOT EXISTS (
                        SELECT 1 FROM hangzhou_osm.road r
                        WHERE public.ST_DWithin(r.geom, wl.geom, 2.0)
                    )
                    """
                )
                off_road = (await cur.fetchone())["cnt"]
                await cur.execute("SELECT count(*) AS cnt FROM sw.worker_location")
                total_w = (await cur.fetchone())["cnt"]
            assert total_w == 28, (stage, total_w)
            assert water_hits == 0, (stage, "water_hits", water_hits)
            assert off_road == 0, (stage, "off_road", off_road)

        await check_workers_on_land_roads("initial")
        async with repo.pool.connection() as conn:
            for _ in range(30):
                await conn.execute("SELECT sw.demo_tick_workers(10.0, '{}')")
        await check_workers_on_land_roads("after_30_ticks")

        # 验证 demo-all 可并发启动与重置四位老人
        demo_all = await client.post("/api/simulation/demo-all", json={"action": "start", "speed": 60, "mixed": True})
        assert demo_all.status_code == 200 and len(demo_all.json()["data"]["walkers"]) == 4
        demo_rst = await client.post("/api/simulation/demo-all", json={"action": "reset"})
        assert demo_rst.status_code == 200

        assert (await client.get("/api/elders/2/tracks", headers={"X-User-Id": "501"})).status_code == 403
        # 医院 POI 缩放分级与最近医院
        h_low = await client.get("/api/hospitals?bbox=120.1,30.2,120.2,30.35&zoom=12")
        assert h_low.status_code == 200 and h_low.json()["features"] == []
        h_high = await client.get("/api/hospitals?bbox=120.1,30.2,120.2,30.35&zoom=14")
        assert h_high.status_code == 200 and len(h_high.json()["features"]) >= 5
        h_near = await client.get("/api/hospitals/nearest?elder_id=2&limit=3")
        assert h_near.status_code == 200 and len(h_near.json()["hospitals"]) == 3
        # 实测四城区 × 多点位 sw.drive_path（含桥梁、跨四城区）全部非空且为多顶点路网折线，杜绝孤岛回退直线
        if os.getenv("PATHGUARD_ROUTING") == "1":
            fam_user = await repo.lookup_user(202)
            assert fam_user is not None
            for eid in (2, 3, 4, 5):
                for q_idx in (0, 182, 372):
                    await client.post(
                        "/api/simulation/control",
                        headers={"X-User-Id": str(200 + eid)},
                        json={"action": "seek", "elder_id": eid, "index": q_idx},
                    )
                    res_sos = await client.post(
                        "/api/simulation/inject",
                        headers={"X-User-Id": str(100 + eid)},
                        json={"type": "sos", "elder_id": eid},
                    )
                    assert res_sos.status_code == 200
                    await client.post(
                        "/api/simulation/control",
                        headers={"X-User-Id": str(200 + eid)},
                        json={"action": "pause", "elder_id": eid},
                    )
                    from app.services.replay import PostgresReplay

                    r_ctx = await PostgresReplay(repo.pool, eid).fetch_rescue_context("sos")
                    assert r_ctx is not None
                    t_route = r_ctx["transport_route"]
                    assert t_route is not None and len(t_route) >= 3, (eid, q_idx, r_ctx["destination_name"], t_route)
                    await client.post(
                        "/api/simulation/control",
                        headers={"X-User-Id": str(200 + eid)},
                        json={"action": "reset", "elder_id": eid},
                    )
        # 5km 周边网格员动态接口
        nw = await client.get("/api/elders/2/nearby-workers?radius_m=5000&force=true")
        assert nw.status_code == 200 and len(nw.json()["workers"]) >= 4
        assert all(w["distance_m"] <= 5000.0 for w in nw.json()["workers"])
        schedules=(await client.get("/api/elders/5/corridors", headers={"X-User-Id": "205"})).json()
        assert len(schedules)==2 and all(row["area_m2"]>0 for row in schedules)
        assert len((await client.get("/api/map/layers")).json()["danger_zones"]["features"])==8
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
        for z in (10, 11, 12, 13, 14):
            for layer in ("boundary", "water", "waterway", "road", "poi"):
                r = await client.get(f"/api/manage/osm/{layer}?west=119.5&south=29.8&east=121.0&north=30.8&zoom={z}")
                r.raise_for_status()
                assert r.json()["features"], (layer, z)
        wide = await client.get("/api/manage/osm/road?west=80&south=10&east=150&north=50&zoom=4")
        wide.raise_for_status()
        assert wide.json()["features"]
        outside = await client.get("/api/manage/osm/road?west=121.4&south=31.0&east=121.8&north=31.4&zoom=11")
        outside.raise_for_status()
        assert outside.json()["features"] == []

        async def control(action, **params):
            uid = str(200 + int(params.get("elder_id", 2)))
            result = await client.post("/api/simulation/control", headers={"X-User-Id": uid}, json={"action": action, **params})
            result.raise_for_status()
            return result.json()

        async def points():
            r = await client.get("/api/elders/2/tracks?trip_id=6", headers={"X-User-Id": "202"})
            return r.json()["summary"]["total_points"]

        assert (await client.get("/api/simulation/state?elder_id=1")).status_code == 404
        assert (await client.get("/api/me", headers={"X-User-Id":"101"})).status_code == 401
        assert (await client.get("/api/simulation/state")).json()["elder_id"] == 2
        await control("reset",elder_id=2)
        people = range(2,6)
        async def state_for(eid):
            return (await client.get(f"/api/simulation/state?elder_id={eid}", headers={"X-User-Id": str(200 + eid)})).json()

        await asyncio.gather(*(control("start",elder_id=eid,speed=60) for eid in people))
        async with asyncio.timeout(10):
            while min(s["current_index"] for s in await asyncio.gather(*(state_for(i) for i in people))) < 2:
                await asyncio.sleep(0.1)
        live = (await client.get("/api/manage/walkers", headers={"X-User-Id": "501"})).json()
        assert len([w for w in live if w["point"] and w["status"]=="running"]) == 4
        assert len((await client.get("/api/manage/walkers", headers={"X-User-Id": "202"})).json()) == 1
        assert (await client.get("/api/manage/walkers",headers={"X-User-Id":"311"})).status_code==403
        frozen = await control("pause",elder_id=2)
        await control("reset",elder_id=3)
        denied = await client.post("/api/simulation/control", headers={"X-User-Id":"103"},
                                   json={"action":"reset","elder_id":2})
        assert denied.status_code == 403
        await asyncio.sleep(0.5)
        assert (await state_for(2))["current_index"] == frozen["current_index"]
        assert (await state_for(3))["status"] == "idle"
        for eid in (4,5):
            assert (await control("pause",elder_id=eid))["current_index"]>2

        for eid in people:
            fam_h = {"X-User-Id": str(200 + eid)}
            samples = (await client.get(f"/api/manage/trips/{eid}", headers=fam_h)).json()
            assert len(samples)==(20 if eid==5 else 15) and len({t["meters"] for t in samples})>=3
            assert len({t["started_at"] for t in samples})==len(samples)
            for mode in range(4):
                state = await control("scene", elder_id=eid, scenario=mode)
                assert state["elder_id"] == eid and state["in_corridor"]
                assert state["corridor_area_m2"] > 0
                if mode:
                    assert (await control("seek", elder_id=eid, index=state["first_deviation"]))["active_alert_level"] == 1
                end = await control("seek", elder_id=eid, index=state["total_points"] - 1)
                assert end["active_alert_level"] == (min(mode,2) or None), (eid, mode, end)
                assert end["distance_to_danger_m"] is not None
                if mode==3:
                    open_alert=(await client.get(f"/api/alerts?elder_id={eid}", headers=fam_h)).json()[0]
                    assert "wandering" in open_alert["reason"]
                assert end["status"] == "finished"
                tracks = (await client.get(f"/api/elders/{eid}/tracks?trip_id=6", headers=fam_h)).json()
                fixes = [f["properties"] for f in tracks["points"]["features"]]
                summary = tracks["summary"]
                assert fixes[0]["speed_mps"] is None and fixes[1]["speed_mps"] > 0
                assert fixes[-1]["in_circular_fence"] == end["in_circular_fence"]
                assert summary["corridor_area_m2"] == pytest.approx(end["corridor_area_m2"], abs=0.01)
                assert summary["outside_circle_count"] == sum(
                    p["in_circular_fence"] is False and p["quality_flag"] == "valid" for p in fixes
                )
                fence = (await client.get(f"/api/elders/{eid}/overview", headers=fam_h)).json()["circular_fence"]
                assert fence["radius_m"] > 615
                assert fence["area_m2"] == pytest.approx(end["circular_fence_area_m2"], abs=0.01)
                if not mode:
                    assert summary["outside_circle_count"] == 0
                elif eid == 3:
                    assert summary["outside_circle_count"] > 0
                if mode == 1:
                    recovered = await client.post("/api/simulation/inject", headers=fam_h, json={"type": "return_corridor", "elder_id": eid})
                    assert recovered.json()["data"]["in_corridor"] is True
                    assert recovered.json()["data"]["active_alert_level"] is None
            other = {"X-User-Id": "103" if eid == 2 else "102"}
            assert (await client.get(f"/api/simulation/state?elder_id={eid}", headers=other)).json()["last_reported_at"] is None
            assert (await client.post("/api/simulation/inject", headers=other, json={"type": "sos","elder_id":eid})).status_code == 403
            owner = {"X-User-Id": str(100+eid)}
            response = await client.post("/api/simulation/inject", headers=owner, json={"type": "sos","elder_id":eid})
            await control("pause", elder_id=eid)
            assert response.json()["data"]["active_alert_level"] == 3
            assert response.json()["data"]["rescue"]["destination_type"] == "hospital"
            tasks = (await client.get("/api/tasks", headers=fam_h)).json()
            assert [t["elder_id"] for t in tasks] == [eid]
            assert len(tasks[0]["candidate_ids"]) == 2
            assert all((uid-300)//10 == eid-1 for uid in tasks[0]["candidate_ids"])
            events = (await client.get(f"/api/alerts/{tasks[0]['alert_id']}/history", headers=fam_h)).json()
            note = next(ev["note"] for ev in events if ev["action"] == "assist_dispatched")
            if os.getenv("PATHGUARD_ROUTING") == "1":
                assert "路网估距" in note, (eid, note)
            elif os.getenv("PATHGUARD_ROUTING") == "0":
                assert "直线距离" in note
            assert (await client.post(f"/api/tasks/{tasks[0]['task_id']}/concurrent-accept-demo", headers=fam_h)).status_code == 200
            assigned = next(t for t in (await client.get("/api/tasks", headers=fam_h)).json() if t["elder_id"] == eid)
            for uid in assigned["candidate_ids"]:
                result = await client.get("/api/tasks", headers={"X-User-Id": str(uid)})
                item = next(t for t in result.json() if t["task_id"] == assigned["task_id"])
                if uid != assigned["assignee_id"]:
                    assert item["guidance"] is None
                else:
                    guide = item["guidance"]
                    assert guide is not None
                    if os.getenv("PATHGUARD_ROUTING") == "1":
                        assert guide["walk_path"]["type"] == "LineString"
                        assert guide["walk_path_m"] > 0
                    elif os.getenv("PATHGUARD_ROUTING") == "0":
                        assert guide["walk_path"] is None
        await control("reset",elder_id=2)
        assert not (await client.get("/api/tasks", headers={"X-User-Id": "202"})).json()
        for eid in (3,4,5):
            assert len((await client.get("/api/tasks", headers={"X-User-Id": str(200 + eid)})).json()) == 1
            assert (await state_for(eid))["active_alert_level"] == 3
            await control("reset",elder_id=eid)
        await control("scene", elder_id=2)
        assert (await control("reset"))["status"] == "idle"
        assert await points() == 0
        assert (await control("step"))["current_index"] == 0
        assert await points() == 1
        scenario = await control("scene", elder_id=2, scenario=2)
        first = scenario["first_deviation"]
        assert (await control("seek", index=first))["active_alert_level"] == 1
        end = scenario["total_points"] - 1
        assert (await control("seek", index=end))["active_alert_level"] == 2
        state = (await client.post("/api/simulation/inject", json={"type":"sos"})).json()["data"]
        await control("pause")
        assert state["active_alert_level"] == 3
        overview = (await client.get("/api/elders/2/overview")).json()
        assert overview["latest_state"]["offline"] is False
        light = (await client.get("/api/elders/2/overview?include_activity=false")).json()
        assert light["active_alert"] is None and light["active_task"] is None
        assert light["latest_state"] == overview["latest_state"]
        recent = (await client.get("/api/elders/2/tracks?trip_id=6&limit=12")).json()["points"]["features"]
        assert len(recent) == 12
        assert recent[-1]["properties"]["recorded_at"] == overview["latest_state"]["last_valid_at"]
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
        current = (await client.get("/api/alerts?elder_id=2")).json()[0]
        dispatch = f"/api/alerts/{current['alert_id']}/request-assist"
        responses = await asyncio.gather(client.post(dispatch), client.post(dispatch))
        assert sorted(r.status_code for r in responses) == [200, 409]
        assert len((await client.get("/api/tasks")).json()) == 1
        # 发起求助后进入动态救援接管，resume 不再沿原轨迹推进到第 52 点。
        st_rescue = await state_for(2)
        assert st_rescue["rescue"]["phase"] == "waiting_worker"
        assert st_rescue["rescue"]["destination_type"] == "home"
        await control("resume", speed=120)
        await asyncio.sleep(0.25)
        assert await points() == 51
        assert (await state_for(2))["rescue"]["phase"] in ("waiting_worker", "escorting_home", "completed_home")
        await control("pause")
        # seek 重置救援状态后恢复原路线回放。
        cleared = await control("seek", index=50)
        assert cleared["rescue"]["phase"] == "none"
        await control("resume", speed=120)
        async with asyncio.timeout(5):
            while await points() <= 51:
                await asyncio.sleep(0.05)
        paused = await control("pause")
        assert paused["current_index"] > 50
        await asyncio.sleep(0.12)
        assert await points() == paused["current_index"] + 1
        assert (await control("seek", index=end))["status"] == "finished"
        assert await points() == end + 1

        async def inject(kind):
            response = await client.post("/api/simulation/inject", json={"type": kind})
            response.raise_for_status()
            if kind in ("assist", "sos", "fall"):
                await control("pause")
            return response.json()["data"]

        await control("reset")
        drift = await inject("drift")
        assert drift["current_index"] == 0 and drift["active_alert_level"] is None
        summary = (await client.get("/api/elders/2/tracks?trip_id=6")).json()["summary"]
        assert summary["drift_points"] == 1 and summary["total_points"] == 3
        assert (await control("step"))["current_index"] == 1
        # 演示窗口结束后，单步和事件注入都应提示重置，不得返回 500 或改写轨迹。
        async with repo.pool.connection() as conn:
            await conn.execute("SELECT sw.demo_set_elder_pos(2, 120.13, 30.31, 7200)")
        for endpoint, body in (
            ("control", {"action": "step"}),
            ("inject", {"type": "disconnect"}),
            ("inject", {"type": "drift"}),
        ):
            rejected = await client.post(f"/api/simulation/{endpoint}", json=body)
            assert rejected.status_code == 409 and "重置回放" in rejected.json()["detail"]
        assert await points() == 4
        await control("seek", index=first-1)
        offline = await inject("disconnect")
        assert offline["offline"] and await points() == first
        assert (await client.get("/api/elders/2/overview")).json()["latest_state"]["offline"]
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
        state = await inject("sos")
        assert await points() == 109
        assert (
            await client.post("/api/simulation/inject", json={"type": "fall"}, headers={"X-User-Id": "501"})
        ).status_code == 403

        # 暂停时接单、反馈与关闭均应落在 08:18。
        task = (await client.get("/api/tasks")).json()[0]
        worker = {"X-User-Id": str(task["candidate_ids"][0])}
        url = f"/api/tasks/{task['task_id']}"
        (await client.post(url + "/accept", headers=worker)).raise_for_status()
        (await client.post(url + "/feedback", headers=worker, json={"result": "找到老人"})).raise_for_status()
        alert_url = f"/api/alerts/{task['alert_id']}"
        (await client.post(alert_url + "/confirm-safe")).raise_for_status()
        events = (await client.get(alert_url + "/history")).json()
        assert len(events) >= 6
        from datetime import datetime

        assert all(
            datetime.fromisoformat(h["changed_at"]) == datetime.fromisoformat(state["sim_time"]) for h in events[-3:]
        )

        admin = {"X-User-Id": "501"}
        assert (await client.get("/api/manage/trips/2", headers=admin)).status_code == 403
        assert len((await client.get("/api/manage/trips/3", headers={"X-User-Id": "202"})).json()) == 0
        trips = (await client.get("/api/manage/trips/2")).json()
        assert len(trips) == 15
        samples = [r["trip_id"] for r in trips]
        async def area():
            return (await client.get("/api/simulation/state")).json()["corridor_area_m2"]

        before = await area()
        assert (await client.put("/api/manage/trips/1002/6?confirmed=true")).status_code == 409
        for i in samples:
            (await client.put(f"/api/manage/trips/1002/{i}?confirmed=false")).raise_for_status()
        assert await area() == 0
        empty = await state_for(2)
        assert empty["in_corridor"] is None and empty["in_circular_fence"] is None
        assert (await client.get("/api/elders/2/overview")).json()["circular_fence"] is None
        track = (await client.get("/api/elders/2/tracks?trip_id=6")).json()["points"]["features"][-1]["properties"]
        assert track["in_corridor"] is None and track["in_circular_fence"] is None
        assert (await client.post("/api/simulation/inject", json={"type": "return_corridor"})).status_code == 409
        assert await points() == 109
        for i in samples:
            (await client.put(f"/api/manage/trips/1002/{i}?confirmed=true")).raise_for_status()
        assert await area() == pytest.approx(before)
        point = overview["circular_fence"]["center"]["coordinates"]
        coords = {"lon": point[0], "lat": point[1]}
        zone = dict(**coords, name="出入口", radius=9, forbidden=True)

        async def corridor_versions():
            repo = app.state.container.repo
            async with repo.scoped_cursor(await repo.lookup_user(202)) as cur:
                await cur.execute("SELECT elder_id, string_agg(xmin::text,',' ORDER BY corridor_id) AS version FROM sw.habit_corridor GROUP BY elder_id ORDER BY elder_id")
                return {r["elder_id"]: r["version"] for r in await cur.fetchall()}

        versions = await corridor_versions()
        assert list(versions.keys()) == [2]
        assert (await client.post("/api/manage/zones", json=zone)).status_code == 403
        (await client.post("/api/manage/zones", headers=admin, json=zone)).raise_for_status()
        assert await area() < before
        after = await corridor_versions()
        assert [i for i in versions if after[i] != versions[i]] == [2]
        zones = (await client.get("/api/map/layers")).json()["danger_zones"]["features"]
        (await client.delete(f"/api/manage/zones/{zones[-1]['id']}", headers=admin)).raise_for_status()
        assert await area() == pytest.approx(before)
        (await client.put("/api/manage/devices/2002", headers=admin, json={"status": "maintenance"})).raise_for_status()
        assert (await client.get("/api/manage/devices", headers=admin)).json()[-1]["status"] == "maintenance"
        (await client.put("/api/manage/duty", headers=worker, json=dict(**coords, on_duty=False))).raise_for_status()
        await control("seek", index=108)
        state = await inject("sos")
        assert not (await client.get("/api/tasks", headers=worker)).json()
        task = (await client.get("/api/tasks")).json()[0]
        race = await client.post(f"/api/tasks/{task['task_id']}/concurrent-accept-demo")
        assert all(item["user_id"] in range(311, 318) and item["user_id"] != int(worker["X-User-Id"]) for item in race.json()["results"])
        assert len(race.json()["results"]) == 2
        scope = "/api/elders/2/access"
        elder = {"X-User-Id": "102"}
        (
            await client.post(
                scope,
                headers=elder,
                json={"user_id": 202, "scope": "location", "valid_until": "2026-12-28T08:18:10+08:00"},
            )
        ).raise_for_status()
        assert (await client.get("/api/elders/2/tracks")).status_code == 200
        await control("step")
        assert (await client.get("/api/elders/2/tracks")).status_code == 403
        assert not (await client.get("/api/manage/trips/2")).json()
