"""仅供独立演示库使用的事务式轨迹回放。"""

import json
import math
from typing import Any, Literal

import psycopg
import shapely
from fastapi import HTTPException
from psycopg.errors import NoDataFound
from psycopg_pool import AsyncConnectionPool

from app.services.rescue import query_local_nearest_hospitals
from app.services.road_routing import (
    DRIVE_ROAD_CATEGORIES,
    WALK_ROAD_CATEGORIES,
    RouteMode,
    attach_endpoints,
    route_from_local_osm,
    route_from_road_geoms,
)
from app.spatial import lonlat_to_metric, metric_to_lonlat


class PostgresReplay:
    """用共享连接池逐事务推进单个老人的回放。"""

    def __init__(self, pool: AsyncConnectionPool, elder_id: int = 2) -> None:
        self.pool = pool
        self.elder_id = elder_id
        self.snapshot: dict[str, Any] = {}

    @property
    def disconnected(self) -> bool:
        """读取最后一次已提交的手表连接状态。"""
        return bool(self.snapshot.get("offline"))

    async def move(self, index: int | None, *, rebuild: bool = False, event: str | None = None) -> int:
        """推进、重建或注入事件，数据库提交成功后再发布进度。"""
        async with self.pool.connection() as conn:
            try:
                cur = await conn.execute(
                    "SELECT sw.demo_replay(%s::integer, %s, %s::text,%s::int)", (index, rebuild, event, self.elder_id)
                )
            except NoDataFound as exc:
                if event != "return_corridor":
                    raise
                raise HTTPException(409, "当前没有可返回的适用走廊") from exc
            row = await cur.fetchone()
            if row is None:
                raise RuntimeError("演示数据库未返回回放进度")
            snapshot = row[0]
        # 事务提交成功后再发布状态。
        self.snapshot = snapshot
        return int(self.snapshot["current_index"])

    async def select_scene(self, person: int, mode: int) -> int:
        """仅替换当前控制器对应的路线。"""
        if person != self.elder_id:
            raise ValueError("回放对象不一致")
        async with self.pool.connection() as conn:
            cur = await conn.execute("SELECT sw.switch_walk(%s::int,%s::int)", (person, mode))
            row = await cur.fetchone()
            if row is None:
                raise RuntimeError("未找到演示路线")
        self.snapshot = row[0]
        return int(self.snapshot["current_index"])

    async def tick_workers(self, step_seconds: float = 10.0, skip_user_ids: list[int] | None = None) -> None:
        """推进在岗网格员平滑巡逻位移。"""
        async with self.pool.connection() as conn:
            try:
                async with conn.transaction():
                    await conn.execute(
                        "SELECT sw.demo_tick_workers(%s::double precision, %s::bigint[])",
                        (step_seconds, skip_user_ids or []),
                    )
            except (psycopg.errors.UndefinedFunction, psycopg.errors.UndefinedTable):
                pass

    async def trigger_assist(self) -> dict[str, Any]:
        """触发普通求助（1-2 级告警并派单，不强制送医）。"""
        async with self.pool.connection() as conn:
            cur = await conn.execute("SELECT sw.demo_trigger_assist(%s::integer)", (self.elder_id,))
            row = await cur.fetchone()
            return dict(row[0]) if row and row[0] else {}

    async def set_elder_pos(self, x: float, y: float, step_seconds: float = 10.0) -> Any:
        """在救援护送/打车阶段直接更新老人位置并同步时钟。"""
        lon, lat = metric_to_lonlat(x, y)
        async with self.pool.connection() as conn:
            cur = await conn.execute(
                "SELECT sw.demo_set_elder_pos(%s::integer, %s::double precision, %s::double precision, %s::double precision)",
                (self.elder_id, lon, lat, step_seconds),
            )
            row = await cur.fetchone()
            ts = row[0] if row else None
            if ts is not None:
                self.snapshot = {**self.snapshot, "sim_time": ts.isoformat(), "offline": False}
            return ts

    async def set_worker_pos(self, worker_id: int, x: float, y: float) -> None:
        """更新指派救援网格员的实时坐标。"""
        lon, lat = metric_to_lonlat(x, y)
        async with self.pool.connection() as conn:
            await conn.execute(
                "SELECT sw.demo_set_worker_pos(%s::bigint, %s::double precision, %s::double precision)",
                (worker_id, lon, lat),
            )

    async def fetch_rescue_context(
        self,
        assist_type: Literal["normal", "sos"],
        preferred_worker_id: int | None = None,
    ) -> dict[str, Any] | None:
        """读取救援所需的老人坐标、最近/指派网格员、家/最近医院坐标及 pgRouting 路径。"""
        elder_user_id = 100 + self.elder_id
        async with self.pool.connection() as conn, conn.transaction(), conn.cursor() as cur:
            # 1) 以老人本人事务角色读取自身位置和家
            await cur.execute("SET LOCAL ROLE sw_elder")
            await cur.execute("SELECT set_config('app.current_user_id', %s, true)", (str(elder_user_id),))
            await cur.execute(
                """
                SELECT u.community,
                       ST_X(COALESCE(l.geom, h.geom)) AS ex,
                       ST_Y(COALESCE(l.geom, h.geom)) AS ey,
                       COALESCE(h.name, '家中') AS home_name,
                       ST_X(h.geom) AS hx, ST_Y(h.geom) AS hy
                FROM sw.elder e
                JOIN sw.app_user u ON u.user_id = e.user_id
                LEFT JOIN sw.elder_latest_state l ON l.elder_id = e.elder_id
                LEFT JOIN sw.familiar_place h ON h.elder_id = e.elder_id AND h.place_type = 'home'
                WHERE e.elder_id = %s
                LIMIT 1
                """,
                (self.elder_id,),
            )
            e_row = await cur.fetchone()
            if not e_row or e_row[1] is None or e_row[2] is None:
                return None
            district = str(e_row[0])
            elder_xy = (float(e_row[1]), float(e_row[2]))
            home_name = str(e_row[3] or "家中")
            home_xy = (float(e_row[4]), float(e_row[5])) if e_row[4] is not None and e_row[5] is not None else elder_xy

            # 2) 查询指派网格员或同区最近值班网格员
            worker_row = None
            if preferred_worker_id is not None:
                await cur.execute(
                    """
                    SELECT wl.user_id, u.name, ST_X(wl.geom), ST_Y(wl.geom)
                    FROM sw.worker_location wl JOIN sw.app_user u USING (user_id)
                    WHERE wl.user_id = %s LIMIT 1
                    """,
                    (preferred_worker_id,),
                )
                worker_row = await cur.fetchone()
            if worker_row is None:
                await cur.execute(
                    """
                    SELECT wl.user_id, u.name, ST_X(wl.geom), ST_Y(wl.geom)
                    FROM sw.worker_location wl JOIN sw.app_user u USING (user_id)
                    WHERE wl.on_duty = true AND u.community = %s
                    ORDER BY wl.geom <-> ST_SetSRID(ST_MakePoint(%s, %s), 4549)
                    LIMIT 1
                    """,
                    (district, elder_xy[0], elder_xy[1]),
                )
                worker_row = await cur.fetchone()
            if worker_row is None:
                return None
            worker_id = int(worker_row[0])
            worker_name = str(worker_row[1])
            worker_xy = (float(worker_row[2]), float(worker_row[3]))

            # 3) 确定目的地：普通求助回家，SOS/跌倒去最近杭州医院
            dest_type: Literal["home", "hospital"]
            dest_name: str
            dest_xy: tuple[float, float]
            if assist_type == "sos":
                dest_type = "hospital"
                h_row = None
                try:
                    async with conn.transaction():
                        await cur.execute(
                            """
                            SELECT name, ST_X(geom), ST_Y(geom)
                            FROM hangzhou_osm.hospital
                            WHERE kind IN ('综合医院', '中医院')
                              AND name !~ '美容|整形|口腔|牙科|眼科|皮肤|医美|妇产|妇幼|儿童|精神|心理|耳鼻喉|康复|肛肠|生殖|不孕|植发|体检|月子|护理|宠物|兽医'
                            ORDER BY geom <-> ST_SetSRID(ST_MakePoint(%s, %s), 4549)
                            LIMIT 1
                            """,
                            (elder_xy[0], elder_xy[1]),
                        )
                        h_row = await cur.fetchone()
                        if h_row is None:
                            await cur.execute(
                                """
                                SELECT name, ST_X(geom), ST_Y(geom)
                                FROM hangzhou_osm.hospital
                                ORDER BY geom <-> ST_SetSRID(ST_MakePoint(%s, %s), 4549)
                                LIMIT 1
                                """,
                                (elder_xy[0], elder_xy[1]),
                            )
                            h_row = await cur.fetchone()
                except (
                    psycopg.errors.UndefinedTable,
                    psycopg.errors.InvalidSchemaName,
                    psycopg.errors.InsufficientPrivilege,
                ):
                    h_row = None
                if h_row is not None:
                    dest_name = str(h_row[0])
                    dest_xy = (float(h_row[1]), float(h_row[2]))
                else:
                    elon, elat = metric_to_lonlat(*elder_xy)
                    nearest = query_local_nearest_hospitals(elon, elat, 1, emergency_only=True)
                    if nearest:
                        dest_name = nearest[0].name
                        dpt = lonlat_to_metric(nearest[0].lon, nearest[0].lat)
                        dest_xy = (float(dpt.x), float(dpt.y))
                    else:
                        dest_name = "附近医院"
                        dest_xy = (elder_xy[0] + 1500.0, elder_xy[1] + 900.0)
            else:
                dest_type = "home"
                dest_name = home_name
                dest_xy = home_xy

            # 4) 尝试用 pgRouting（局部步行图）与 PostGIS hangzhou_osm.road（全四区路网）计算真实沿路折线
            async def try_walk_path(orig: tuple[float, float], dst: tuple[float, float]) -> list[tuple[float, float]] | None:
                try:
                    async with conn.transaction():
                        await cur.execute("SET LOCAL ROLE sw_worker")
                        await cur.execute(
                            "SELECT ST_AsGeoJSON(sw.walk_path(%s, ST_SetSRID(ST_MakePoint(%s,%s),4549), ST_SetSRID(ST_MakePoint(%s,%s),4549)))",
                            (district, orig[0], orig[1], dst[0], dst[1]),
                        )
                        prow = await cur.fetchone()
                        if prow and prow[0]:
                            obj = json.loads(prow[0])
                            if obj.get("type") == "LineString" and len(obj.get("coordinates", [])) >= 2:
                                coords = [(float(c[0]), float(c[1])) for c in obj["coordinates"]]
                                return attach_endpoints(coords, orig, dst)
                except (
                    psycopg.errors.UndefinedFunction,
                    psycopg.errors.UndefinedTable,
                    psycopg.errors.InsufficientPrivilege,
                ):
                    pass
                return None

            async def try_road_path(
                orig: tuple[float, float],
                dst: tuple[float, float],
                *,
                mode: RouteMode,
            ) -> list[tuple[float, float]] | None:
                straight = math.hypot(dst[0] - orig[0], dst[1] - orig[1])
                if straight <= 25.0:
                    return [orig, dst]
                base_margin = max(1200.0, min(3000.0, straight * 0.5))
                cats = list(DRIVE_ROAD_CATEGORIES if mode == "drive" else WALK_ROAD_CATEGORIES)
                for margin in (base_margin, min(6000.0, base_margin * 2.0)):
                    try:
                        async with conn.transaction():
                            await cur.execute("SET LOCAL ROLE sw_worker")
                            await cur.execute(
                                """
                                SELECT r.category, ST_AsEWKB(r.geom)
                                FROM hangzhou_osm.road r
                                WHERE r.geom && ST_Expand(
                                    ST_Envelope(
                                        ST_MakeLine(
                                            ST_SetSRID(ST_MakePoint(%s, %s), 4549),
                                            ST_SetSRID(ST_MakePoint(%s, %s), 4549)
                                        )
                                    ),
                                    %s
                                )
                                  AND r.category = ANY(%s)
                                  AND coalesce(r.tags->>'access', '') <> 'no'
                                """,
                                (orig[0], orig[1], dst[0], dst[1], margin, cats),
                            )
                            rows = await cur.fetchall()
                    except (
                        psycopg.errors.UndefinedTable,
                        psycopg.errors.InvalidSchemaName,
                        psycopg.errors.InsufficientPrivilege,
                    ):
                        return route_from_local_osm(orig, dst, mode=mode)
                    if not rows:
                        continue
                    geoms = [(str(cat), shapely.from_wkb(bytes(wkb))) for cat, wkb in rows if wkb is not None]
                    route = route_from_road_geoms(geoms, orig, dst, mode=mode)
                    if route is not None:
                        return route
                return route_from_local_osm(orig, dst, mode=mode)

            approach = (await try_walk_path(worker_xy, elder_xy)) or (
                await try_road_path(worker_xy, elder_xy, mode="walk")
            )
            if dest_type == "hospital":
                transport = await try_road_path(elder_xy, dest_xy, mode="drive")
            else:
                transport = (await try_walk_path(elder_xy, dest_xy)) or (
                    await try_road_path(elder_xy, dest_xy, mode="walk")
                )

            return {
                "elder_xy": elder_xy,
                "worker_id": worker_id,
                "worker_name": worker_name,
                "worker_xy": worker_xy,
                "destination_type": dest_type,
                "destination_name": dest_name,
                "destination_xy": dest_xy,
                "approach_route": approach,
                "transport_route": transport,
            }
