"""PostGIS 维护接口，所有读写沿用仓储的事务角色和 RLS。"""

from typing import Annotated, Any, Literal

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Query
from psycopg import sql
from pydantic import BaseModel, Field

from app.auth import resolve_current_user
from app.management import PolygonZone, corridors, management
from app.repositories.postgres_repo import PostgresPathGuardRepository
from app.schemas import AdminElderOverviewOut, DemoUserOut, GeoJSONGeometry, RescueStateOut, WorkerDutyStateOut
from app.services.simulator import TrajectorySimulator
from app.sse import SSEBroadcaster

Actor = Annotated[DemoUserOut, Depends(resolve_current_user)]


class MapPoint(BaseModel):
    # 本项目仅覆盖杭州，避免错误的经纬度顺序及超出本地投影。
    lon: float = Field(ge=118, le=121)
    lat: float = Field(ge=29, le=31)


class Zone(MapPoint):
    name: str = Field(min_length=1, max_length=48, pattern=r"\S")
    radius: int = Field(ge=3, le=100)
    forbidden: bool


class Duty(MapPoint):
    on_duty: bool


class Device(BaseModel):
    status: Literal["online", "offline", "inactive", "maintenance"]


def operations(
    repo: PostgresPathGuardRepository, bus: SSEBroadcaster, simulators: dict[int, TrajectorySimulator]
) -> APIRouter:
    router = APIRouter(prefix="/api/manage", tags=["management"])

    def require(actor: DemoUserOut, role: str) -> None:
        if actor.role != role:
            raise HTTPException(403, "当前账号无此操作权限")

    async def changed(geometry: bool = False, elder_id: int | None = None) -> dict[str, bool]:
        repo.invalidate_nearby_cache(elder_id)
        if geometry:
            for person, simulator in simulators.items():
                if elder_id is None or person == elder_id:
                    await simulator.refresh_geometry()
        await bus.publish_per_user("status", lambda uid: {"user_id": uid, "reason": "data_changed"})
        return {"ok": True}

    @router.get("/walkers")
    async def walkers(actor: Actor) -> list[dict[str, Any]]:
        """家属仅返回本人授权老人；演示模式下管理员可查四位老人总览。"""
        if actor.role == "admin" and repo.demo_replay:
            async with repo.pool.connection() as conn, conn.cursor() as cur:
                await cur.execute("SELECT elder_id, point, level, offline FROM sw.demo_walkers_overview()")
                rows = await cur.fetchall()
            return [
                {
                    "elder_id": r[0],
                    "point": r[1],
                    "level": r[2],
                    "offline": bool(r[3]),
                    **simulators[r[0]].public_progress(),
                }
                for r in rows
                if r[0] in simulators
            ]
        require(actor, "family")
        async with repo.scoped_cursor(actor) as cur:
            await cur.execute("""
                SELECT e.elder_id, ST_AsGeoJSON(ST_Transform(l.geom,4326))::json AS point,
                       a.level, COALESCE((sw.elder_time(e.elder_id)-l.last_reported_at)>interval '2 minutes', false) AS offline
                FROM sw.elder e
                LEFT JOIN sw.v_elder_latest_state l USING(elder_id)
                LEFT JOIN sw.alert a ON a.elder_id=e.elder_id AND a.status='open'
                WHERE sw.fn_has_care_scope(e.elder_id,'location')
                ORDER BY e.elder_id
            """)
            return [
                {**row, **simulators[row["elder_id"]].public_progress()}
                for row in await cur.fetchall()
                if row["elder_id"] in simulators
            ]

    @router.get("/osm/{layer}")
    async def osm(
        layer: Literal["road", "water", "waterway", "poi", "boundary"],
        actor: Actor,
        west: float = 120.1188,
        south: float = 30.2965,
        east: float = 120.1468,
        north: float = 30.3205,
        zoom: int | None = Query(default=None, ge=0, le=22),
    ) -> dict[str, Any]:
        """只读参考图层。区界返回全区概览；其余图层按视窗查询，传入低缩放 zoom 时返回分级简化骨架。"""
        if not (-180 <= west < east <= 180 and -85 <= south < north <= 85):
            raise HTTPException(422, "无效的经纬度范围")
        if layer != "boundary" and (zoom is None or zoom >= 15) and (east - west > 0.25 or north - south > 0.25):
            raise HTTPException(422, "请放大后查看详细图层")

        # EPSG:4549 为 120°E 三度带高斯投影；将极大视窗裁剪到杭州周边安全范围，避免远距离投影畸变或报错。
        if layer == "boundary":
            q_west, q_south, q_east, q_north = 119.5, 29.8, 121.0, 30.8
        else:
            q_west = max(west, 119.5)
            q_south = max(south, 29.8)
            q_east = min(east, 121.0)
            q_north = min(north, 30.8)
            if q_west >= q_east or q_south >= q_north:
                return {"type": "FeatureCollection", "truncated": False, "snapshot_at": None, "features": []}

        conditions: list[sql.Composable] = []
        if layer != "boundary":
            conditions.append(sql.SQL("ST_Intersects(geom,win.geom_window)"))

        tolerance = 0.0
        precision = 7
        order_by = sql.SQL("district,osm_type,osm_id")
        limit = 4000

        if zoom is not None and zoom < 15:
            if layer == "boundary":
                tolerance = 60.0 if zoom <= 10 else 15.0 if zoom <= 13 else 0.0
                precision = 5 if zoom <= 13 else 7
            elif layer == "road":
                order_by = sql.SQL(
                    """CASE category
                        WHEN 'motorway' THEN 1
                        WHEN 'trunk' THEN 2
                        WHEN 'trunk_link' THEN 3
                        WHEN 'primary' THEN 4
                        WHEN 'primary_link' THEN 5
                        WHEN 'secondary' THEN 6
                        WHEN 'secondary_link' THEN 7
                        WHEN 'tertiary' THEN 8
                        ELSE 9
                    END, district, osm_type, osm_id"""
                )
                if zoom <= 10:
                    conditions.append(sql.SQL("category IN ('motorway','trunk')"))
                    tolerance = 120.0 if zoom <= 7 else 60.0
                    precision = 5
                elif zoom == 11:
                    conditions.append(sql.SQL("category IN ('motorway','trunk','primary')"))
                    tolerance = 25.0
                    precision = 5
                elif zoom == 12:
                    conditions.append(sql.SQL("category IN ('motorway','trunk','trunk_link','primary','secondary')"))
                    tolerance = 12.0
                    precision = 5
                elif zoom == 13:
                    conditions.append(
                        sql.SQL(
                            "category IN ('motorway','motorway_link','trunk','trunk_link',"
                            "'primary','primary_link','secondary','secondary_link','tertiary')"
                        )
                    )
                    tolerance = 6.0
                    precision = 6
                else:
                    if east - west > 0.25 or north - south > 0.25:
                        conditions.append(
                            sql.SQL(
                                "category NOT IN ('footway','steps','path','track','cycleway','service')"
                            )
                        )
                        tolerance = 4.0
                    else:
                        tolerance = 1.5
                    precision = 6
            elif layer == "water":
                order_by = sql.SQL("ST_Area(geom) DESC, district, osm_type, osm_id")
                if zoom <= 11:
                    conditions.append(sql.SQL("ST_Area(geom) >= 10000"))
                    tolerance = 60.0 if zoom <= 8 else 30.0
                    precision = 5
                elif zoom <= 13:
                    conditions.append(sql.SQL("ST_Area(geom) >= 2000"))
                    tolerance = 10.0
                    precision = 5
                else:
                    tolerance = 2.0
                    precision = 6
            elif layer == "waterway":
                order_by = sql.SQL("ST_Length(geom) DESC, district, osm_type, osm_id")
                if zoom <= 11:
                    conditions.append(sql.SQL("category IN ('river','canal') AND ST_Length(geom) >= 300"))
                    tolerance = 35.0
                    precision = 5
                elif zoom <= 13:
                    conditions.append(sql.SQL("category IN ('river','canal')"))
                    tolerance = 12.0
                    precision = 5
                else:
                    tolerance = 2.0
                    precision = 6
            elif layer == "poi":
                if zoom <= 12:
                    conditions.append(
                        sql.SQL(
                            "name IS NOT NULL AND category IN ('hospital','park','station','university','museum','attraction')"
                        )
                    )
                    limit = 180
                    precision = 5
                else:
                    conditions.append(
                        sql.SQL(
                            "name IS NOT NULL AND category IN ('hospital','clinic','park','station','university','school','museum','attraction','mall')"
                        )
                    )
                    limit = 600
                    precision = 6

        where_clause = (
            sql.SQL("WHERE ") + sql.SQL(" AND ").join(conditions) if conditions else sql.SQL("")
        )
        geom_expr = (
            sql.SQL("ST_SimplifyPreserveTopology(geom,{})").format(sql.Literal(tolerance))
            if tolerance > 0
            else sql.SQL("geom")
        )
        try:
            async with repo.scoped_cursor(actor) as cur:
                await cur.execute(
                    sql.SQL("""
                    WITH win AS (
                        SELECT ST_Transform(ST_MakeEnvelope(%s,%s,%s,%s,4326),4549) AS geom_window
                    ), items AS (
                        SELECT district,osm_type,osm_id,name,category,snapshot_at,{} AS geom
                        FROM {} CROSS JOIN win {}
                        ORDER BY {} LIMIT {}
                    )
                    SELECT jsonb_build_object(
                        'type','FeatureCollection','truncated',(SELECT count(*)> {} FROM items),
                        'snapshot_at',max(snapshot_at),
                        'features',coalesce(jsonb_agg(jsonb_build_object(
                            'type','Feature','id',district||'/'||osm_type||'/'||osm_id,
                            'properties',jsonb_build_object('name',name,'category',category,'district',district),
                            'geometry',ST_AsGeoJSON(ST_Transform(geom,4326),{})::jsonb
                        )), '[]'::jsonb)
                    ) FROM (SELECT * FROM items LIMIT {}) limited
                """).format(
                        geom_expr,
                        sql.Identifier("hangzhou_osm", layer),
                        where_clause,
                        order_by,
                        sql.Literal(limit + 1),
                        sql.Literal(limit),
                        sql.Literal(precision),
                        sql.Literal(limit),
                    ),
                    (q_west, q_south, q_east, q_north),
                )
                row = await cur.fetchone()
        except (
            psycopg.errors.UndefinedTable,
            psycopg.errors.InvalidSchemaName,
            psycopg.errors.InsufficientPrivilege,
        ) as exc:
            raise HTTPException(503, "未安装杭州四区参考图层或无读取权限") from exc
        if not row:
            raise HTTPException(503, "参考图层不可用")
        return dict(next(iter(row.values())))

    @router.get("/trips/{elder_id}")
    async def trips(elder_id: int, actor: Actor) -> list[dict[str, Any]]:
        require(actor, "family")
        async with repo.scoped_cursor(actor) as cur:
            await cur.execute(
                """
                SELECT t.binding_id,t.trip_id,t.route_name,t.started_at,t.is_habit_sample,
                       ST_AsGeoJSON(ST_Transform(ST_MakeLine(l.geom ORDER BY l.recorded_at),4326))::json AS line,
                       count(*) AS points,round(ST_Length(ST_MakeLine(l.geom ORDER BY l.recorded_at))) AS meters
                FROM sw.trip t JOIN sw.device_binding b USING(binding_id)
                JOIN sw.location_log l USING(binding_id,trip_id)
                WHERE b.elder_id=%s AND t.ended_at <= sw.elder_time(b.elder_id) AND l.quality_flag='valid'
                  AND NOT (%s AND t.trip_id=6)
                GROUP BY t.binding_id,t.trip_id HAVING count(*)>=2 ORDER BY t.started_at DESC
            """,
                (elder_id, repo.demo_replay),
            )
            return list(await cur.fetchall())

    @router.put("/trips/{binding}/{trip}")
    async def review(binding: int, trip: int, confirmed: bool, actor: Actor) -> dict[str, bool]:
        require(actor, "family")
        if repo.demo_replay and trip == 6:
            raise HTTPException(409, "当前回放不能作为历史样本")
        async with repo.scoped_cursor(actor) as cur:
            await cur.execute(
                """
                UPDATE sw.trip t SET is_habit_sample=%s,confirmed_by=%s
                FROM sw.device_binding b WHERE t.binding_id=b.binding_id AND t.binding_id=%s
                AND t.trip_id=%s AND t.ended_at<=sw.elder_time(b.elder_id)
                RETURNING b.elder_id,t.route_name
            """,
                (confirmed, actor.user_id if confirmed else None, binding, trip),
            )
            row = await cur.fetchone()
            if not row:
                raise HTTPException(404, "行程未结束或无定位授权")
            await cur.execute(
                """
                SELECT ST_Area(sw.fn_rebuild_habit_corridor(corridor_id)) AS area
                FROM sw.habit_corridor WHERE elder_id=%s AND route_name=%s ORDER BY corridor_id
            """,
                (row["elder_id"], row["route_name"]),
            )
            if not await cur.fetchall():
                raise HTTPException(409, "没有对应的走廊配置")
        return await changed(True, row["elder_id"])

    @router.get("/devices")
    async def devices(actor: Actor) -> list[dict[str, Any]]:
        require(actor, "admin")
        async with repo.scoped_cursor(actor) as cur:
            await cur.execute("SELECT device_id,status FROM sw.device ORDER BY device_id")
            return list(await cur.fetchall())

    @router.put("/devices/{device_id}")
    async def device(device_id: int, payload: Device, actor: Actor) -> dict[str, bool]:
        require(actor, "admin")
        if not 0 < device_id < 2**63:
            raise HTTPException(422, "设备编号应为正整数")
        async with repo.scoped_cursor(actor) as cur:
            await cur.execute(
                """
                INSERT INTO sw.device(device_id,status) VALUES (%s,%s)
                ON CONFLICT(device_id) DO UPDATE SET status=excluded.status
            """,
                (device_id, payload.status),
            )
        return await changed()

    @router.post("/zones")
    @router.put("/zones/{zone_id}")
    async def zone(payload: Zone | PolygonZone, actor: Actor, zone_id: int | None = None) -> dict[str, int | bool]:
        require(actor, "admin")
        params: list[Any] = [payload.name.strip(), payload.forbidden]
        if isinstance(payload, Zone):
            shape = sql.SQL("ST_Buffer(ST_Transform(ST_SetSRID(ST_MakePoint(%s,%s),4326),4549),%s)")
            params.extend([payload.lon, payload.lat, payload.radius])
        else:
            shape = sql.SQL("ST_Transform(ST_GeomFromText(%s,4326),4549)")
            params.append(payload.wkt())
        async with repo.scoped_cursor(actor) as cur:
            if zone_id is None:
                query = sql.SQL(
                    "INSERT INTO sw.danger_zone(name,zone_type,is_forbidden,geom) VALUES (%s,'community',%s,{}) RETURNING zone_id"
                )
            else:
                query = sql.SQL(
                    "UPDATE sw.danger_zone SET name=%s,is_forbidden=%s,geom={} WHERE zone_id=%s RETURNING zone_id"
                )
                params.append(zone_id)
            await cur.execute(query.format(shape), params)
            row = await cur.fetchone()
            if not row:
                raise HTTPException(404, "风险区不存在")
        await changed(True)
        return {"ok": True, "zone_id": row["zone_id"]}

    @router.delete("/zones/{zone_id}")
    async def delete_zone(zone_id: int, actor: Actor) -> dict[str, bool]:
        require(actor, "admin")
        async with repo.scoped_cursor(actor) as cur:
            await cur.execute("DELETE FROM sw.danger_zone WHERE zone_id=%s RETURNING zone_id", (zone_id,))
            if not await cur.fetchone():
                raise HTTPException(404, "风险区不存在")
        return await changed(True)

    @router.get("/elders-overview", response_model=list[AdminElderOverviewOut])
    async def elders_overview(actor: Actor) -> list[AdminElderOverviewOut]:
        """管理员正式与演示通用的老人/设备概览（正式模式不返回坐标、告警与个人轨迹）。"""
        require(actor, "admin")
        async with repo.scoped_cursor(actor) as cur:
            await cur.execute(
                """
                SELECT e.elder_id, u.name, u.community, e.auto_assist_enabled,
                       db.device_id, d.status AS device_status
                FROM sw.elder e
                JOIN sw.app_user u ON u.user_id = e.user_id
                LEFT JOIN sw.device_binding db
                    ON db.elder_id = e.elder_id
                   AND tstzrange(db.bind_time, db.unbind_time, '[)') @> sw.elder_time(db.elder_id)
                LEFT JOIN sw.device d ON d.device_id = db.device_id
                ORDER BY e.elder_id
                """
            )
            base_rows = list(await cur.fetchall())

        demo_map: dict[int, tuple[Any, int | None, bool]] = {}
        if repo.demo_replay and simulators:
            async with repo.pool.connection() as conn, conn.cursor() as cur:
                await cur.execute("SELECT elder_id, point, level, offline FROM sw.demo_walkers_overview()")
                for eid, pt_json, alert_level, is_off in await cur.fetchall():
                    demo_map[int(eid)] = (pt_json, int(alert_level) if alert_level is not None else None, bool(is_off))

        items: list[AdminElderOverviewOut] = []
        for r in base_rows:
            eid = int(r["elder_id"])
            sim = simulators.get(eid) if repo.demo_replay else None
            st = sim.get_state() if sim is not None else None
            pt_json, alert_level, is_off = demo_map.get(eid, (None, None, False))
            geom = (
                GeoJSONGeometry(type=pt_json["type"], coordinates=pt_json["coordinates"])
                if (repo.demo_replay and pt_json)
                else None
            )
            items.append(
                AdminElderOverviewOut(
                    elder_id=eid,
                    name=str(r["name"]),
                    community=str(r["community"]),
                    device_id=int(r["device_id"]) if r["device_id"] is not None else 0,
                    device_status=str(r["device_status"] or "unbound"),
                    bound=r["device_id"] is not None,
                    auto_assist_enabled=bool(r["auto_assist_enabled"]),
                    status=st.status if st is not None else "idle",
                    scenario=st.scenario if st is not None else 0,
                    current_index=st.current_index if st is not None else 0,
                    total_points=st.total_points if st is not None else 1,
                    sim_time=st.sim_time if st is not None else None,
                    active_alert_level=alert_level if repo.demo_replay else None,
                    offline=is_off if repo.demo_replay else (str(r["device_status"] or "") == "offline"),
                    rescue=st.rescue if st is not None else RescueStateOut(),
                    point=geom,
                )
            )
        return items

    @router.get("/duty", response_model=WorkerDutyStateOut)
    async def get_duty(actor: Actor) -> WorkerDutyStateOut:
        """查询当前网格员在 sw.worker_location 中的实际登记状态。"""
        require(actor, "worker")
        async with repo.scoped_cursor(actor) as cur:
            await cur.execute(
                """
                SELECT on_duty, recorded_at,
                       ST_X(ST_Transform(geom, 4326)) AS lon,
                       ST_Y(ST_Transform(geom, 4326)) AS lat
                FROM sw.worker_location
                WHERE user_id = %s
                """,
                (actor.user_id,),
            )
            row = await cur.fetchone()
        if row is None:
            return WorkerDutyStateOut(registered=False, on_duty=False)
        return WorkerDutyStateOut(
            registered=True,
            on_duty=bool(row["on_duty"]),
            lon=round(float(row["lon"]), 6),
            lat=round(float(row["lat"]), 6),
            recorded_at=row["recorded_at"],
        )

    @router.put("/duty")
    async def duty(payload: Duty, actor: Actor) -> dict[str, bool]:
        require(actor, "worker")
        async with repo.scoped_cursor(actor) as cur:
            await cur.execute(
                """
                INSERT INTO sw.worker_location(user_id,recorded_at,geom,on_duty)
                VALUES(%s,sw.business_time(),ST_Transform(ST_SetSRID(ST_MakePoint(%s,%s),4326),4549),%s)
                ON CONFLICT(user_id) DO UPDATE SET recorded_at=excluded.recorded_at,
                  geom=excluded.geom,on_duty=excluded.on_duty
            """,
                (actor.user_id, payload.lon, payload.lat, payload.on_duty),
            )
        return await changed()

    api = APIRouter()
    api.include_router(router)
    api.include_router(management(repo, changed))
    api.include_router(corridors(repo, changed))
    return api
