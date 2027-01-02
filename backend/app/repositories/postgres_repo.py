"""PostgreSQL 16/18 + PostGIS 3.x 参数化 SQL 仓储实现。

完全对齐《知归_项目方案.md》中的 18 张表、RLS 行级安全策略与
security_invoker = true 视图设计：
- 每个事务内先执行 `SET LOCAL ROLE <sw_role>` 与 `SELECT set_config('app.current_user_id', %s, true)`
- 库内统一使用 EPSG:4549，接口统一经 ST_Transform 转换为 EPSG:4326 GeoJSON
- 使用 ST_Distance / ST_DWithin / ST_Covers / ST_Azimuth / ST_ClosestPoint / KNN <->
"""

import asyncio
import json
import math
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta
from typing import Any

import psycopg
from fastapi import HTTPException
from psycopg import sql
from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool

from app.constants import (
    BEIJING_TZ,
    DEFAULT_NEARBY_RADIUS_M,
    DEMO_ELDER_ID,
    NEARBY_REFRESH_SECONDS,
    ROLE_TO_PG_ROLE,
    SIM_DATE_STR,
    SIM_START_TIME,
    SRID_METRIC,
    SRID_WGS84,
    TASK_CANDIDATE_COUNT,
)
from app.schemas import (
    AcceptResultItem,
    AccessScope,
    AlertHistoryOut,
    AlertOut,
    AssistTaskOut,
    CareAccessGrantCreate,
    CareAccessOut,
    CircularFenceOut,
    ConcurrentAcceptDemoResponse,
    DemoUserOut,
    ElderOverviewOut,
    ElderPermissionsOut,
    ElderSummaryOut,
    FamiliarPlaceCreate,
    FamiliarPlaceOut,
    GeoJSONFeature,
    GeoJSONFeatureCollection,
    GeoJSONGeometry,
    GuidanceOut,
    HealthEventOut,
    LatestStateOut,
    MapLayersResponse,
    NearbyWorkerItem,
    NearbyWorkersResponse,
    NearestHospitalItem,
    NearestHospitalsResponse,
    TracksResponse,
    TrackSummaryOut,
)
from app.services.rescue import query_local_hospitals_bbox, query_local_nearest_hospitals
from app.spatial import azimuth_deg, circle_area_m2, direction_label_zh


def _parse_geojson(raw: str | dict[str, Any] | None) -> GeoJSONGeometry | None:
    """将 ST_AsGeoJSON 返回的文本或字典解析为 GeoJSONGeometry。"""
    if raw is None:
        return None
    obj = json.loads(raw) if isinstance(raw, str) else raw
    return GeoJSONGeometry(type=str(obj["type"]), coordinates=obj["coordinates"])


class PostgresPathGuardRepository:
    """基于 psycopg 3 的 PostGIS 生产仓储实现。

    该实现对应 db/schema.sql 中的 18 张表：
    app_user, elder, care_access, device, device_binding, trip, location_log,
    device_event, elder_latest_state, familiar_place, habit_corridor, danger_zone,
    walkway, worker_location, alert, alert_history, assist_task, task_candidate。
    """

    def __init__(self, database_url: str, *, demo_replay: bool = False) -> None:
        """初始化数据库连接配置。

        Args:
            database_url: PostgreSQL 连接字符串。
        """
        self.pool = AsyncConnectionPool(database_url, min_size=2, max_size=12, open=False)
        self.demo_replay = demo_replay
        self._nearby_cache: dict[tuple[int, int, int | None, bool], tuple[float, NearbyWorkersResponse]] = {}
        self._last_worker_pos: dict[int, tuple[float, float]] = {}
        # 缓存按城区构建的确定性陆地路网巡逻折线：elder_id -> [(uid, speed_mps, pts, cum_lens)]
        self._patrol_chains: dict[int, list[tuple[int, float, list[tuple[float, float]], list[float]]]] = {}
        self._worker_elapsed_s: dict[int, float] = {}

    def invalidate_nearby_cache(self, elder_id: int | None = None) -> None:
        """派单或重置后清空周边网格员 30 秒缓存。"""
        if elder_id is None:
            self._nearby_cache.clear()
            self._last_worker_pos.clear()
            return
        for key in [k for k in self._nearby_cache if k[0] == elder_id]:
            self._nearby_cache.pop(key, None)

    async def load_walk_accounts(self) -> dict[int, DemoUserOut]:
        return {u.user_id: u for u in await self.list_users()}

    async def lookup_user(self, uid: int) -> DemoUserOut | None:
        rows = await self.list_users(uid)
        return rows[0] if rows else None

    @asynccontextmanager
    async def scoped_cursor(
        self,
        user: DemoUserOut,
    ) -> AsyncIterator[psycopg.AsyncCursor[dict[str, Any]]]:
        """开启事务并设置当前请求对应的 PostgreSQL 业务角色与用户编号。"""
        pg_role = ROLE_TO_PG_ROLE.get(user.role)
        if pg_role is None:
            raise HTTPException(status_code=403, detail=f"未映射的数据库角色: {user.role}")
        async with (
            self.pool.connection() as conn,
            conn.transaction(),
            conn.cursor(row_factory=dict_row) as cur,
        ):
            await cur.execute(sql.SQL("SET LOCAL ROLE {}").format(sql.Identifier(pg_role)))
            await cur.execute("SELECT set_config('app.current_user_id', %s, true)", (str(int(user.user_id)),))
            yield cur

    async def ping(self) -> bool:
        """探测数据库连通性。"""
        async with (
            self.pool.connection() as conn,
            conn.cursor() as cur,
        ):
            await cur.execute("SELECT 1")
            row = await cur.fetchone()
            return row is not None and row[0] == 1

    async def list_users(self, uid: int | None = None) -> list[DemoUserOut]:
        async with self.pool.connection() as conn, conn.cursor(row_factory=dict_row) as cur:
            await cur.execute("SELECT * FROM sw.account_directory(%s::bigint)", (uid,))
            return [
                DemoUserOut(**r, description="", switchable=(str(r["role"]) != "worker"))
                for r in await cur.fetchall()
            ]

    async def get_user_effective_permissions(self, user: DemoUserOut, elder_id: int = DEMO_ELDER_ID) -> list[str]:
        """在事务角色上下文内读取有效权限摘要。"""
        if user.role == "elder":
            if user.elder_id != elder_id:
                return []
            return ["location", "tracks", "alert", "assist", "health", "manage_access", "sos"]
        if user.role == "admin":
            return ["manage_users", "manage_devices", "manage_public_map"]
        async with self.scoped_cursor(user) as cur:
            if user.role == "worker":
                await cur.execute("SELECT sw.fn_can_view_elder_latest(%s) AS can_loc", (elder_id,))
                row = await cur.fetchone()
                perms = ["view_invited_tasks"]
                if row and bool(row["can_loc"]):
                    perms.append("view_assigned_latest_location")
                return perms
            await cur.execute(
                """
                SELECT scope
                FROM sw.care_access
                WHERE elder_id = %s
                  AND user_id = %s
                  AND valid_from <= sw.elder_time(elder_id)
                  AND (valid_until IS NULL OR valid_until > sw.elder_time(elder_id))
                """,
                (elder_id, user.user_id),
            )
            scopes = [str(r["scope"]) for r in await cur.fetchall()]
            if "location" in scopes:
                scopes.append("tracks")
            return scopes

    async def list_elders(self, user: DemoUserOut) -> list[ElderSummaryOut]:
        """查询 elder / device_binding / device 可见老人列表（网格员不读取绑定表）。"""
        async with self.scoped_cursor(user) as cur:
            if user.role == "worker":
                await cur.execute(
                    """
                    SELECT
                        e.elder_id,
                        e.user_id,
                        u.name,
                        u.community,
                        e.auto_assist_enabled,
                        0 AS device_id,
                        'restricted' AS device_status
                    FROM sw.elder e
                    JOIN sw.app_user u ON u.user_id = e.user_id
                    ORDER BY e.elder_id
                    """
                )
            else:
                await cur.execute(
                    """
                    SELECT
                        e.elder_id,
                        e.user_id,
                        u.name,
                        u.community,
                        e.auto_assist_enabled,
                        db.device_id,
                        d.status AS device_status
                    FROM sw.elder e
                    JOIN sw.app_user u ON u.user_id = e.user_id
                    LEFT JOIN sw.device_binding db
                        ON db.elder_id = e.elder_id AND tstzrange(db.bind_time,db.unbind_time,'[)') @> sw.elder_time(db.elder_id)
                    LEFT JOIN sw.device d ON d.device_id = db.device_id
                    ORDER BY e.elder_id
                    """
                )
            rows = await cur.fetchall()
        return [
            ElderSummaryOut(
                elder_id=int(r["elder_id"]),
                user_id=int(r["user_id"]),
                name=str(r["name"]),
                community=str(r["community"]),
                auto_assist_enabled=bool(r["auto_assist_enabled"]),
                device_id=int(r["device_id"]) if r["device_id"] is not None else 0,
                device_status=str(r["device_status"] or "unknown"),
            )
            for r in rows
        ]

    async def get_elder_overview(
        self, user: DemoUserOut, elder_id: int, *, include_activity: bool = True
    ) -> ElderOverviewOut:
        """通过 security_invoker = true 视图获取老人总览（严格按角色与授权裁剪）。"""
        async with self.scoped_cursor(user) as cur:
            if user.role == "worker":
                await cur.execute(
                    """
                    SELECT e.elder_id, e.user_id, u.name, u.community, e.auto_assist_enabled,
                           0 AS device_id, 'restricted' AS device_status
                    FROM sw.elder e
                    JOIN sw.app_user u ON u.user_id = e.user_id
                    WHERE e.elder_id = %s
                    """,
                    (elder_id,),
                )
                elder_row = await cur.fetchone()
                if elder_row is None:
                    elder_row = {
                        "elder_id": elder_id,
                        "user_id": 0,
                        "name": "受护老人",
                        "community": "未授权",
                        "auto_assist_enabled": False,
                        "device_id": 0,
                        "device_status": "restricted",
                    }
            else:
                await cur.execute(
                    """
                    SELECT
                        e.elder_id, e.user_id, u.name, u.community, e.auto_assist_enabled,
                        db.device_id, d.status AS device_status
                    FROM sw.elder e
                    JOIN sw.app_user u ON u.user_id = e.user_id
                    LEFT JOIN sw.device_binding db ON db.elder_id = e.elder_id AND tstzrange(db.bind_time,db.unbind_time,'[)') @> sw.elder_time(db.elder_id)
                    LEFT JOIN sw.device d ON d.device_id = db.device_id
                    WHERE e.elder_id = %s
                    """,
                    (elder_id,),
                )
                elder_row = await cur.fetchone()
                if elder_row is None:
                    raise HTTPException(status_code=404, detail=f"未找到老人: {elder_id}")

            # 实时权限判断
            await cur.execute(
                """
                SELECT
                    sw.fn_can_view_elder_latest(%s) AS can_loc,
                    sw.fn_has_care_scope(%s, 'alert') AS has_alert,
                    sw.fn_has_care_scope(%s, 'assist') AS has_assist,
                    sw.fn_has_care_scope(%s, 'health') AS has_health
                """,
                (elder_id, elder_id, elder_id, elder_id),
            )
            p_row = await cur.fetchone()
            can_view_loc = bool(p_row["can_loc"]) if p_row else False
            has_alert = bool(p_row["has_alert"]) if p_row else False
            has_assist = bool(p_row["has_assist"]) if p_row else False
            has_health = bool(p_row["has_health"]) if p_row else False

            latest_state: LatestStateOut | None = None
            if can_view_loc and user.role in ("elder", "family", "worker"):
                await cur.execute(
                    """
                    SELECT
                        last_reported_at,
                        last_valid_at,
                        battery,
                        quality_flag,
                        ST_AsGeoJSON(ST_Transform(geom, %s)) AS geom_json,
                        (sw.elder_time(elder_id) - last_reported_at) > interval '2 minutes' AS offline
                    FROM sw.v_elder_latest_state
                    WHERE elder_id = %s
                    """,
                    (SRID_WGS84, elder_id),
                )
                ls_row = await cur.fetchone()
                if ls_row is not None:
                    latest_state = LatestStateOut(
                        last_reported_at=ls_row["last_reported_at"],
                        last_valid_at=ls_row["last_valid_at"],
                        geom=_parse_geojson(ls_row["geom_json"]),
                        battery=int(ls_row["battery"]) if ls_row["battery"] is not None else None,
                        quality_flag=ls_row["quality_flag"],
                        offline=bool(ls_row["offline"]),
                    )

            corridor_features: list[GeoJSONFeature] = []
            familiar_features: list[GeoJSONFeature] = []
            fence = None
            corridor_area_m2 = 0.0
            in_corridor: bool | None = None
            in_circular_fence: bool | None = None
            distance_to_corridor_m: float | None = None
            distance_to_danger_m: float | None = None
            distance_to_home_m: float | None = None

            if can_view_loc and user.role in ("elder", "family"):
                await cur.execute(
                    "SELECT ST_AsGeoJSON(ST_Transform(home,4326)) AS center, radius_m, area_m2 "
                    "FROM sw.v_elder_fence WHERE elder_id=%s", (elder_id,)
                )
                metrics = await cur.fetchone()
                if metrics:
                    corridor_area_m2 = round(float(metrics["area_m2"] or 0.0), 2)
                if metrics and metrics["radius_m"] is not None:
                    radius = float(metrics["radius_m"])
                    center = _parse_geojson(metrics["center"])
                    if center:
                        fence = CircularFenceOut(center=center, radius_m=radius, area_m2=round(circle_area_m2(radius), 2))
                if latest_state is not None and latest_state.last_valid_at is not None:
                    await cur.execute(
                        """
                        SELECT
                            (
                                SELECT bool_or(ST_Covers(hc.geom, els.geom))
                                FROM sw.habit_corridor hc
                                WHERE hc.elder_id = els.elder_id
                                  AND hc.geom IS NOT NULL AND NOT ST_IsEmpty(hc.geom)
                                  AND sw.fn_is_corridor_active_at(hc.day_type, hc.start_time, hc.end_time, els.last_valid_at, 15)
                            ) AS in_corridor,
                            (
                                SELECT MIN(ST_Distance(els.geom, hc.geom))
                                FROM sw.habit_corridor hc
                                WHERE hc.elder_id = els.elder_id
                                  AND hc.geom IS NOT NULL AND NOT ST_IsEmpty(hc.geom)
                                  AND sw.fn_is_corridor_active_at(hc.day_type, hc.start_time, hc.end_time, els.last_valid_at, 15)
                            ) AS distance_to_corridor_m,
                            CASE WHEN f.home IS NOT NULL AND f.radius_m IS NOT NULL
                                 THEN ST_DWithin(els.geom, f.home, f.radius_m) END AS in_circular_fence,
                            CASE WHEN f.home IS NOT NULL
                                 THEN ST_Distance(els.geom, f.home) END AS distance_to_home_m,
                            (
                                SELECT ST_Distance(els.geom, dz.geom)
                                FROM sw.danger_zone dz
                                ORDER BY dz.geom <-> els.geom
                                LIMIT 1
                            ) AS distance_to_danger_m
                        FROM sw.v_elder_latest_state els
                        LEFT JOIN sw.v_elder_fence f ON f.elder_id = els.elder_id
                        WHERE els.elder_id = %s AND els.geom IS NOT NULL
                        """,
                        (elder_id,),
                    )
                    sp_row = await cur.fetchone()
                    if sp_row is not None:
                        in_corridor = sp_row["in_corridor"]
                        in_circular_fence = sp_row["in_circular_fence"]
                        if sp_row["distance_to_corridor_m"] is not None:
                            distance_to_corridor_m = round(float(sp_row["distance_to_corridor_m"]), 2)
                        if sp_row["distance_to_danger_m"] is not None:
                            distance_to_danger_m = round(float(sp_row["distance_to_danger_m"]), 2)
                        if sp_row["distance_to_home_m"] is not None:
                            distance_to_home_m = round(float(sp_row["distance_to_home_m"]), 2)
                await cur.execute(
                    """
                    SELECT
                        corridor_id, route_name, day_type, start_time, end_time,
                        ST_Area(geom) AS area_m2,
                        ST_AsGeoJSON(ST_Transform(geom, %s)) AS geom_json
                    FROM sw.habit_corridor
                    WHERE elder_id = %s AND geom IS NOT NULL AND NOT ST_IsEmpty(geom)
                    ORDER BY corridor_id
                    """,
                    (SRID_WGS84, elder_id),
                )
                for c in await cur.fetchall():
                    geom = _parse_geojson(c["geom_json"])
                    if geom is None:
                        continue
                    corridor_features.append(
                        GeoJSONFeature(
                            id=int(c["corridor_id"]),
                            geometry=geom,
                            properties={
                                "corridor_id": int(c["corridor_id"]),
                                "route_name": str(c["route_name"]),
                                "day_type": str(c["day_type"]),
                                "start_time": str(c["start_time"]),
                                "end_time": str(c["end_time"]),
                                "area_m2": round(float(c["area_m2"]), 2),
                            },
                        )
                    )

                await cur.execute(
                    """
                    SELECT
                        place_id, name, place_type, radius_m, created_by,
                        ST_AsGeoJSON(ST_Transform(geom, %s)) AS geom_json
                    FROM sw.familiar_place
                    WHERE elder_id = %s
                    ORDER BY place_id
                    """,
                    (SRID_WGS84, elder_id),
                )
                for p in await cur.fetchall():
                    geom = _parse_geojson(p["geom_json"])
                    if geom is None:
                        continue
                    familiar_features.append(
                        GeoJSONFeature(
                            id=int(p["place_id"]),
                            geometry=geom,
                            properties={
                                "place_id": int(p["place_id"]),
                                "name": str(p["name"]),
                                "place_type": str(p["place_type"]),
                                "radius_m": float(p["radius_m"]),
                                "created_by": int(p["created_by"]),
                            },
                        )
                    )

        perms = ElderPermissionsOut(
            can_view_location=can_view_loc,
            can_view_tracks=can_view_loc and user.role in ("elder", "family"),
            can_view_health=(user.role == "elder") or (user.role == "family" and has_health),
            can_confirm_safe=(user.role == "elder") or (user.role == "family" and has_alert),
            can_manage_access=user.role == "elder",
            can_request_assist=(user.role == "elder") or (user.role == "family" and has_assist),
        )

        # 活动告警与活动任务（复用角色裁剪方法）
        active_alert: AlertOut | None = None
        if include_activity and user.role in ("elder", "family", "worker"):
            alerts = await self.list_alerts(user, elder_id=elder_id, active_only=True)
            active_alert = next((a for a in alerts if a.status != "closed"), None)

        active_task: AssistTaskOut | None = None
        if include_activity and user.role in ("elder", "family", "worker"):
            tasks = await self.list_tasks(user, elder_id=elder_id, active_only=True)
            active_task = next((t for t in tasks if t.elder_id == elder_id and t.end_time is None), None)

        return ElderOverviewOut(
            elder=ElderSummaryOut(
                elder_id=int(elder_row["elder_id"]),
                user_id=int(elder_row["user_id"]),
                name=str(elder_row["name"]),
                community=str(elder_row["community"]),
                auto_assist_enabled=bool(elder_row["auto_assist_enabled"]),
                device_id=int(elder_row["device_id"]) if elder_row["device_id"] is not None else 0,
                device_status=str(elder_row["device_status"] or "unknown"),
            ),
            latest_state=latest_state,
            habit_corridors=GeoJSONFeatureCollection(features=corridor_features),
            corridor_area_m2=corridor_area_m2,
            in_corridor=in_corridor,
            in_circular_fence=in_circular_fence,
            distance_to_corridor_m=distance_to_corridor_m,
            distance_to_danger_m=distance_to_danger_m,
            distance_to_home_m=distance_to_home_m,
            circular_fence=fence,
            familiar_places=GeoJSONFeatureCollection(features=familiar_features),
            active_alert=active_alert,
            active_task=active_task,
            permissions=perms,
        )

    async def get_elder_tracks(
        self,
        user: DemoUserOut,
        elder_id: int,
        trip_id: int | None = None,
        limit: int = 500,
    ) -> TracksResponse:
        """从 security_invoker 视图 v_location_corridor_match 读取轨迹。"""
        if user.role in ("worker", "admin"):
            raise HTTPException(status_code=403, detail="当前角色无权查看历史轨迹")

        async with self.scoped_cursor(user) as cur:
            if user.role == "family":
                await cur.execute("SELECT sw.fn_has_care_scope(%s, 'location') AS ok", (elder_id,))
                ok_row = await cur.fetchone()
                if not ok_row or not bool(ok_row["ok"]):
                    raise HTTPException(status_code=403, detail="家属无 location 授权，无法查看历史轨迹")

            await cur.execute(
                "SELECT ST_AsEWKB(home) AS home, radius_m, area_m2 FROM sw.v_elder_fence WHERE elder_id=%s",
                (elder_id,),
            )
            metrics = await cur.fetchone() or {}
            radius = metrics.get("radius_m")
            params: list[Any] = [elder_id]
            trip_clause = ""
            if trip_id is not None:
                trip_clause = "AND l.trip_id = %s"
                params.append(trip_id)
            params.extend([max(1, min(limit, 5000)), metrics.get("home"), radius, SRID_WGS84])

            await cur.execute(
                f"""
                WITH points AS MATERIALIZED (
                    SELECT l.* FROM sw.v_location_corridor_match l
                    WHERE l.elder_id = %s {trip_clause}
                    ORDER BY l.recorded_at DESC LIMIT %s
                )
                SELECT
                    l.recorded_at,
                    l.quality_flag,
                    l.battery,
                    l.in_corridor,
                    ST_DWithin(l.geom, ST_GeomFromEWKB(%s), %s::float8) AS in_circle,
                    CASE WHEN l.recorded_at - lag(l.recorded_at) OVER w <= interval '2 minutes'
                         THEN ST_Distance(l.geom, lag(l.geom) OVER w) /
                              EXTRACT(epoch FROM l.recorded_at - lag(l.recorded_at) OVER w) END AS speed_mps,
                    l.distance_to_corridor_m,
                    (
                        SELECT ST_Distance(l.geom, dz.geom)
                        FROM sw.danger_zone dz
                        ORDER BY dz.geom <-> l.geom LIMIT 1
                    ) AS distance_to_danger_m,
                    ST_AsGeoJSON(ST_Transform(l.geom, %s)) AS geom_json
                FROM points l
                WINDOW w AS (PARTITION BY l.binding_id, l.trip_id ORDER BY l.recorded_at)
                ORDER BY l.recorded_at
                """,
                params,
            )
            rows = await cur.fetchall()

        features: list[GeoJSONFeature] = []
        valid_count = 0
        pending_count = 0
        drift_count = 0
        outside_corridor = 0
        outside_circle = 0
        line_coords: list[list[float]] = []

        for idx, r in enumerate(rows, start=1):
            geom = _parse_geojson(r["geom_json"])
            if geom is None:
                continue
            qflag = str(r["quality_flag"])
            if qflag == "valid":
                valid_count += 1
                line_coords.append(list(geom.coordinates))
                if r["in_corridor"] is False:
                    outside_corridor += 1
                if r["in_circle"] is False:
                    outside_circle += 1
            elif qflag == "pending":
                pending_count += 1
            elif qflag == "drift":
                drift_count += 1
            features.append(
                GeoJSONFeature(
                    id=idx,
                    geometry=geom,
                    properties={
                        "recorded_at": r["recorded_at"].isoformat(),
                        "quality_flag": qflag,
                        "battery": int(r["battery"]),
                        "distance_to_corridor_m": (
                            round(float(r["distance_to_corridor_m"]), 2)
                            if r["distance_to_corridor_m"] is not None
                            else None
                        ),
                        "in_corridor": r["in_corridor"],
                        "in_circular_fence": r["in_circle"],
                        "distance_to_danger_m": (
                            round(float(r["distance_to_danger_m"]), 2)
                            if r["distance_to_danger_m"] is not None
                            else None
                        ),
                        "speed_mps": round(float(r["speed_mps"]), 3) if r["speed_mps"] is not None else None,
                    },
                )
            )

        line_feature = (
            GeoJSONFeature(
                id="track-line",
                geometry=GeoJSONGeometry(type="LineString", coordinates=line_coords),
                properties={"trip_id": trip_id, "point_count": len(line_coords)},
            )
            if len(line_coords) >= 2
            else None
        )
        return TracksResponse(
            points=GeoJSONFeatureCollection(features=features),
            line=line_feature,
            summary=TrackSummaryOut(
                total_points=len(features),
                valid_points=valid_count,
                pending_points=pending_count,
                drift_points=drift_count,
                outside_corridor_points=outside_corridor,
                outside_circular_fence_points=outside_circle,
                outside_corridor_count=outside_corridor,
                outside_circle_count=outside_circle,
                corridor_area_m2=round(float(metrics.get("area_m2") or 0), 2),
                circular_fence_area_m2=round(circle_area_m2(radius), 2) if radius else 0.0,
            ),
        )

    async def get_map_layers(self, user: DemoUserOut) -> MapLayersResponse:
        """读取 danger_zone、walkway 与 worker_location 公共地图图层（医生不查网格员位置）。"""
        async with self.scoped_cursor(user) as cur:
            await cur.execute(
                """
                SELECT zone_id, COALESCE(name, zone_type) AS name, zone_type, is_forbidden,
                       ST_AsGeoJSON(ST_Transform(geom, %s)) AS geom_json
                FROM sw.danger_zone
                ORDER BY zone_id
                """,
                (SRID_WGS84,),
            )
            dz_rows = await cur.fetchall()

            await cur.execute(
                """
                SELECT path_id, name,
                       ST_AsGeoJSON(ST_Transform(geom, %s)) AS geom_json
                FROM sw.walkway
                ORDER BY path_id
                """,
                (SRID_WGS84,),
            )
            ww_rows = await cur.fetchall()

            wl_rows: list[dict[str, Any]] = []
            await cur.execute(
                """
                SELECT wl.user_id, u.name, u.community, wl.on_duty, wl.recorded_at,
                       ST_AsGeoJSON(ST_Transform(wl.geom, %s)) AS geom_json
                FROM sw.worker_location wl
                JOIN sw.app_user u ON u.user_id = wl.user_id
                ORDER BY wl.user_id
                """,
                (SRID_WGS84,),
            )
            wl_rows = list(await cur.fetchall())

        dz_features: list[GeoJSONFeature] = []
        for r in dz_rows:
            dz_geom = _parse_geojson(r["geom_json"])
            if dz_geom is None:
                continue
            dz_features.append(
                GeoJSONFeature(
                    id=int(r["zone_id"]),
                    geometry=dz_geom,
                    properties={
                        "zone_id": int(r["zone_id"]),
                        "name": str(r["name"]),
                        "zone_type": str(r["zone_type"]),
                        "is_forbidden": bool(r["is_forbidden"]),
                    },
                )
            )
        ww_features: list[GeoJSONFeature] = []
        for r in ww_rows:
            ww_geom = _parse_geojson(r["geom_json"])
            if ww_geom is None:
                continue
            ww_features.append(
                GeoJSONFeature(
                    id=int(r["path_id"]),
                    geometry=ww_geom,
                    properties={"path_id": int(r["path_id"]), "name": str(r["name"])},
                )
            )
        wl_features: list[GeoJSONFeature] = []
        for r in wl_rows:
            wl_geom = _parse_geojson(r["geom_json"])
            if wl_geom is None:
                continue
            wl_features.append(
                GeoJSONFeature(
                    id=int(r["user_id"]),
                    geometry=wl_geom,
                    properties={
                        "user_id": int(r["user_id"]),
                        "name": str(r["name"]),
                        "community": str(r["community"]),
                        "on_duty": bool(r["on_duty"]),
                        "recorded_at": r["recorded_at"].isoformat(),
                    },
                )
            )
        return MapLayersResponse(
            danger_zones=GeoJSONFeatureCollection(features=dz_features),
            walkways=GeoJSONFeatureCollection(features=ww_features),
            workers=GeoJSONFeatureCollection(features=wl_features),
        )

    async def create_familiar_place(
        self,
        user: DemoUserOut,
        elder_id: int,
        payload: FamiliarPlaceCreate,
    ) -> FamiliarPlaceOut:
        """向 familiar_place 插入常去地点（ST_Transform WGS84 -> EPSG:4549）。"""
        async with self.scoped_cursor(user) as cur:
            await cur.execute(
                """
                INSERT INTO sw.familiar_place (elder_id, created_by, name, place_type, geom, radius_m)
                VALUES (
                    %s, %s, %s, %s,
                    ST_Transform(ST_SetSRID(ST_MakePoint(%s, %s), %s), %s),
                    %s
                )
                RETURNING place_id, ST_AsGeoJSON(ST_Transform(geom, %s)) AS geom_json
                """,
                (
                    elder_id,
                    user.user_id,
                    payload.name,
                    payload.place_type,
                    payload.lon,
                    payload.lat,
                    SRID_WGS84,
                    SRID_METRIC,
                    payload.radius_m,
                    SRID_WGS84,
                ),
            )
            row = await cur.fetchone()
            if row is None:
                raise HTTPException(status_code=403, detail="无权新增常去地点")
            created_geom = _parse_geojson(row["geom_json"])
            if created_geom is None:
                raise HTTPException(status_code=500, detail="常去地点几何转换失败")
            return FamiliarPlaceOut(
                place_id=int(row["place_id"]),
                elder_id=elder_id,
                name=payload.name,
                place_type=payload.place_type,
                radius_m=payload.radius_m,
                created_by=user.user_id,
                geom=created_geom,
            )

    async def delete_familiar_place(self, user: DemoUserOut, place_id: int) -> None:
        """删除自建常去地点。"""
        async with self.scoped_cursor(user) as cur:
            await cur.execute(
                "DELETE FROM sw.familiar_place WHERE place_id = %s RETURNING place_id",
                (place_id,),
            )
            if await cur.fetchone() is None:
                raise HTTPException(status_code=404, detail="未找到或无权删除该常去地点")

    async def update_elder_settings(
        self,
        user: DemoUserOut,
        elder_id: int,
        auto_assist_enabled: bool,
    ) -> ElderSummaryOut:
        """更新老人自动协助开关（仅老人本人）。"""
        if user.role != "elder":
            raise HTTPException(status_code=403, detail="仅老人本人可更新自动协助设置")
        async with self.scoped_cursor(user) as cur:
            await cur.execute(
                "UPDATE sw.elder SET auto_assist_enabled = %s WHERE elder_id = %s RETURNING elder_id",
                (auto_assist_enabled, elder_id),
            )
            if await cur.fetchone() is None:
                raise HTTPException(status_code=403, detail="仅老人本人可更新自动协助设置")
        elders = await self.list_elders(user)
        return elders[0]

    async def list_care_access(self, user: DemoUserOut, elder_id: int) -> list[CareAccessOut]:
        """查询 care_access 授权记录。"""
        if user.role not in ("elder", "family"):
            raise HTTPException(status_code=403, detail="无权查看照护授权记录")
        async with self.scoped_cursor(user) as cur:
            await cur.execute(
                """
                SELECT ca.elder_id, ca.user_id, u.name AS user_name, u.role AS user_role,
                       ca.scope, ca.valid_from, ca.valid_until
                FROM sw.care_access ca
                JOIN sw.app_user u ON u.user_id = ca.user_id
                WHERE ca.elder_id = %s
                ORDER BY ca.user_id, ca.scope
                """,
                (elder_id,),
            )
            rows = await cur.fetchall()
        return [
            CareAccessOut(
                elder_id=int(r["elder_id"]),
                user_id=int(r["user_id"]),
                user_name=str(r["user_name"]),
                user_role=r["user_role"],
                scope=r["scope"],
                valid_from=r["valid_from"],
                valid_until=r["valid_until"],
            )
            for r in rows
        ]

    async def grant_care_access(
        self,
        user: DemoUserOut,
        elder_id: int,
        payload: CareAccessGrantCreate,
    ) -> CareAccessOut:
        """新增或更新 care_access 授权（仅老人本人）。"""
        if user.role != "elder":
            raise HTTPException(status_code=403, detail="仅老人本人可修改授权")
        target = await self.lookup_user(payload.user_id)
        if not target:
            raise HTTPException(404, "授权对象不存在")
        if target.role != "family":
            raise HTTPException(422, "仅可向家属账号授予照护权限")
        async with self.scoped_cursor(user) as cur:
            await cur.execute(
                """
                INSERT INTO sw.care_access (elder_id, user_id, scope, valid_from, valid_until)
                VALUES (%s, %s, %s, COALESCE(%s, sw.elder_time(%s)), %s)
                ON CONFLICT (elder_id, user_id, scope)
                DO UPDATE SET valid_from = EXCLUDED.valid_from, valid_until = EXCLUDED.valid_until
                RETURNING elder_id, user_id, scope, valid_from, valid_until
                """,
                (elder_id, payload.user_id, payload.scope, payload.valid_from, elder_id, payload.valid_until),
            )
            row = await cur.fetchone()
            if row is None:
                raise HTTPException(status_code=403, detail="无权修改授权")
        return CareAccessOut(
            elder_id=int(row["elder_id"]),
            user_id=int(row["user_id"]),
            user_name=target.name,
            user_role=target.role,
            scope=row["scope"],
            valid_from=row["valid_from"],
            valid_until=row["valid_until"],
        )

    async def revoke_care_access(
        self,
        user: DemoUserOut,
        elder_id: int,
        target_user_id: int,
        scope: AccessScope,
    ) -> None:
        """撤销 care_access 授权（仅老人本人）。"""
        if user.role != "elder":
            raise HTTPException(status_code=403, detail="仅老人本人可撤销授权")
        async with self.scoped_cursor(user) as cur:
            await cur.execute(
                """
                DELETE FROM sw.care_access
                WHERE elder_id = %s AND user_id = %s AND scope = %s
                RETURNING user_id
                """,
                (elder_id, target_user_id, scope),
            )
            if await cur.fetchone() is None:
                raise HTTPException(status_code=404, detail="未找到或无权撤销该授权")

    async def list_alerts(
        self, user: DemoUserOut, elder_id: int | None = None, *, alert_id: int | None = None, active_only: bool = False
    ) -> list[AlertOut]:
        """单条推送和总览在数据库内过滤。网格员无 geom 列读取权限。"""
        if user.role == "admin":
            return []
        geometry = sql.SQL("NULL") if user.role == "worker" else sql.SQL(
            """CASE WHEN sw.fn_can_view_elder_latest(a.elder_id)
                    THEN ST_AsGeoJSON(ST_Transform(a.geom, %(srid)s)) END"""
        )
        async with self.scoped_cursor(user) as cur:
            await cur.execute(
                sql.SQL("""
                    SELECT a.alert_id, a.elder_id, u.name AS elder_name, {} AS geom_json,
                           a.level, a.reason, a.status, a.created_at, a.updated_at, t.task_id
                    FROM sw.alert a
                    JOIN sw.elder e ON e.elder_id = a.elder_id
                    JOIN sw.app_user u ON u.user_id = e.user_id
                    LEFT JOIN sw.assist_task t ON t.alert_id = a.alert_id AND t.end_time IS NULL
                    WHERE (%(elder)s::bigint IS NULL OR a.elder_id = %(elder)s)
                      AND (%(alert)s::bigint IS NULL OR a.alert_id = %(alert)s)
                      AND (NOT %(active)s OR a.status <> 'closed')
                    ORDER BY a.alert_id DESC
                """).format(geometry),
                {"srid": SRID_WGS84, "elder": elder_id, "alert": alert_id, "active": active_only},
            )
            rows = await cur.fetchall()
        return [
            AlertOut(
                alert_id=int(r["alert_id"]),
                elder_id=int(r["elder_id"]),
                elder_name=str(r["elder_name"]),
                geom=_parse_geojson(r["geom_json"]),
                level=int(r["level"]),
                reason=list(r["reason"] or []),
                status="open" if str(r["status"]) != "closed" else "closed",
                created_at=r["created_at"],
                updated_at=r["updated_at"],
                task_id=int(r["task_id"]) if r["task_id"] is not None else None,
                active_task_id=int(r["task_id"]) if r["task_id"] is not None else None,
            )
            for r in rows
        ]

    async def get_alert_history(self, user: DemoUserOut, alert_id: int) -> list[AlertHistoryOut]:
        """查询 alert_history 时间线。"""
        if user.role == "admin":
            raise HTTPException(status_code=403, detail="当前角色无权查看告警时间线")
        async with self.scoped_cursor(user) as cur:
            await cur.execute(
                """
                SELECT h.history_id, h.alert_id, h.changed_at, h.level,
                       h.reason, h.action, h.actor_id, u.name AS actor_name, h.note
                FROM sw.alert_history h
                LEFT JOIN sw.app_user u ON u.user_id = h.actor_id
                WHERE h.alert_id = %s
                ORDER BY h.history_id
                """,
                (alert_id,),
            )
            rows = await cur.fetchall()
        return [
            AlertHistoryOut(
                history_id=int(r["history_id"]),
                alert_id=int(r["alert_id"]),
                changed_at=r["changed_at"],
                level=int(r["level"]),
                reason=list(r["reason"] or []),
                action=str(r["action"]),
                actor_id=int(r["actor_id"]) if r["actor_id"] is not None else None,
                actor_name=str(r["actor_name"]) if r["actor_name"] is not None else "系统",
                note=str(r["note"]) if r["note"] is not None else None,
            )
            for r in rows
        ]

    async def confirm_safe(self, user: DemoUserOut, alert_id: int) -> AlertOut:
        """调用安全函数关闭告警并同步结束任务。"""
        if user.role not in ("elder", "family"):
            raise HTTPException(status_code=403, detail="仅老人本人或获授权家属可确认平安")
        async with self.scoped_cursor(user) as cur:
            try:
                await cur.execute("SELECT sw.fn_confirm_safe(%s)", (alert_id,))
            except psycopg.errors.NoDataFound as exc:
                raise HTTPException(404, "未找到告警") from exc
            except psycopg.errors.InsufficientPrivilege as exc:
                raise HTTPException(status_code=403, detail=str(exc)) from exc
        alerts = await self.list_alerts(user, alert_id=alert_id)
        match = alerts[0] if alerts else None
        if match is None:
            raise HTTPException(status_code=404, detail=f"未找到告警: {alert_id}")
        return match

    async def list_health_events(self, user: DemoUserOut, elder_id: int) -> list[HealthEventOut]:
        """从 security_invoker 视图 v_health_events 读取健康记录（不含任何空间坐标）。"""
        if user.role not in ("elder", "family"):
            raise HTTPException(status_code=403, detail="仅老人本人或获健康授权的家属可查看健康事件")
        async with self.scoped_cursor(user) as cur:
            await cur.execute(
                """
                SELECT event_id, binding_id, elder_id, recorded_at, event_type, value, note
                FROM sw.v_health_events
                WHERE elder_id = %s
                ORDER BY recorded_at DESC
                """,
                (elder_id,),
            )
            rows = await cur.fetchall()
        return [
            HealthEventOut(
                event_id=int(r["event_id"]),
                binding_id=int(r["binding_id"]),
                elder_id=int(r["elder_id"]),
                recorded_at=r["recorded_at"],
                event_type=str(r["event_type"]),
                value=float(r["value"]) if r["value"] is not None else None,
                note=str(r["note"]) if r["note"] is not None else None,
            )
            for r in rows
        ]

    async def trigger_device_event(
        self,
        user: DemoUserOut | None,
        elder_id: int,
        event_type: str,
        recorded_at: datetime | None = None,
        note: str | None = None,
    ) -> AlertOut:
        """向 device_event 写入 SOS 或跌倒事件（触发器立即生成三级告警）。"""
        caller = user or next((u for u in await self.list_users() if u.elder_id==elder_id and u.role=="elder"), None)
        if caller is None:
            raise HTTPException(404, "老人不存在")
        if caller.role != "elder":
            raise HTTPException(status_code=403, detail="仅老人本人设备可主动上报 SOS/跌倒事件")
        async with self.scoped_cursor(caller) as cur:
            await cur.execute(
                """
                INSERT INTO sw.device_event (binding_id, recorded_at, event_type, value, note)
                SELECT db.binding_id, COALESCE(%s, sw.elder_time(db.elder_id)), %s, 1, %s
                FROM sw.device_binding db
                WHERE db.elder_id = %s AND tstzrange(db.bind_time,db.unbind_time,'[)') @> sw.elder_time(db.elder_id)
                RETURNING event_id
                """,
                (recorded_at, event_type, note, elder_id),
            )
            if await cur.fetchone() is None:
                raise HTTPException(status_code=403, detail="无权上报设备事件")
        alerts = await self.list_alerts(caller, elder_id=elder_id)
        if not alerts:
            raise HTTPException(status_code=500, detail="设备事件未生成告警")
        return alerts[0]

    async def list_tasks(
        self, user: DemoUserOut, *, alert_id: int | None = None, task_id: int | None = None,
        elder_id: int | None = None, active_only: bool = False,
    ) -> list[AssistTaskOut]:
        """查询任务列表，并使用 ST_Azimuth / ST_ClosestPoint / KNN <-> 为接单人计算指引。"""
        if user.role == "admin":
            return []
        async with self.scoped_cursor(user) as cur:
            await cur.execute(
                """
                SELECT
                    t.task_id, t.alert_id, a.elder_id, t.community,
                    a.level AS alert_level, a.reason AS alert_reason,
                    t.requested_by, u_req.name AS requested_by_name,
                    t.assignee_id, u_ass.name AS assignee_name,
                    t.created_at, t.accepted_at, t.end_time, t.result,
                    sw.fn_is_task_candidate(t.task_id) AS is_candidate,
                    (t.assignee_id = %(uid)s) AS is_assignee,
                    CASE WHEN t.assignee_id = %(uid)s AND t.end_time IS NULL AND sw.fn_can_view_elder_latest(a.elder_id)
                         THEN ST_AsGeoJSON(ST_Transform(els.geom, %(srid)s))
                         ELSE NULL END AS elder_geom_json,
                    CASE WHEN (t.assignee_id = %(uid)s AND t.end_time IS NULL) OR %(role)s IN ('elder', 'family')
                         THEN u_eld.name
                         ELSE NULL END AS elder_name,
                    (sw.elder_time(a.elder_id) - els.last_reported_at) > interval '2 minutes' AS offline,
                    els.last_reported_at,
                    els.last_valid_at,
                    els.battery,
                    els.quality_flag,
                    ARRAY(
                        SELECT tc.user_id
                        FROM sw.task_candidate tc
                        WHERE tc.task_id = t.task_id
                        ORDER BY tc.user_id
                    ) AS candidate_ids
                FROM sw.assist_task t
                JOIN sw.alert a ON a.alert_id = t.alert_id
                LEFT JOIN sw.elder e ON e.elder_id = a.elder_id
                LEFT JOIN sw.app_user u_eld ON u_eld.user_id = e.user_id
                LEFT JOIN sw.app_user u_req ON u_req.user_id = t.requested_by
                LEFT JOIN sw.app_user u_ass ON u_ass.user_id = t.assignee_id
                LEFT JOIN sw.elder_latest_state els ON els.elder_id = a.elder_id
                WHERE (%(task)s::bigint IS NULL OR t.task_id = %(task)s)
                  AND (%(alert)s::bigint IS NULL OR t.alert_id = %(alert)s)
                  AND (%(elder)s::bigint IS NULL OR a.elder_id = %(elder)s)
                  AND (NOT %(active)s OR t.end_time IS NULL)
                ORDER BY t.task_id DESC
                """,
                {
                    "uid": user.user_id, "srid": SRID_WGS84, "role": user.role,
                    "alert": alert_id, "task": task_id, "elder": elder_id, "active": active_only,
                },
            )
            rows = await cur.fetchall()

            results: list[AssistTaskOut] = []
            for r in rows:
                is_assignee = bool(r["is_assignee"])
                active = r["end_time"] is None
                guidance: GuidanceOut | None = None
                if active and user.role == "worker" and is_assignee and r["elder_geom_json"] is not None:
                    await cur.execute(
                        """
                        WITH route AS MATERIALIZED (
                            SELECT wl.geom AS origin, els.geom, sw.walk_path(%s,wl.geom,els.geom) AS path
                            FROM sw.worker_location wl
                            JOIN sw.elder_latest_state els ON els.elder_id = %s
                            WHERE wl.user_id = %s
                        )
                        SELECT
                            degrees(ST_Azimuth(els.origin, els.geom)) AS bearing_deg,
                            ST_Distance(els.origin, els.geom) AS distance_m,
                            ST_AsGeoJSON(ST_Transform(els.path,4326)) AS path_json,
                            ST_Length(els.path) AS path_m,
                            ww.name AS walkway_name,
                            ST_Distance(ww.geom, els.geom) AS walkway_distance_m,
                            ST_AsGeoJSON(ST_Transform(ST_ClosestPoint(ww.geom, els.geom), %s)) AS closest_json
                        FROM route els
                        CROSS JOIN LATERAL (
                            SELECT name, geom
                            FROM sw.walkway
                            ORDER BY geom <-> els.geom
                            LIMIT 1
                        ) ww
                        """,
                        (r["community"], int(r["elder_id"]), user.user_id, SRID_WGS84),
                    )
                    g_row = await cur.fetchone()
                    if g_row is not None:
                        bearing = float(g_row["bearing_deg"] or 0.0)
                        dist_m = float(g_row["distance_m"] or 0.0)
                        ww_dist = float(g_row["walkway_distance_m"] or 0.0)
                        ww_name = str(g_row["walkway_name"])
                        dir_txt = direction_label_zh(bearing)
                        closest_pt = _parse_geojson(g_row["closest_json"])
                        if closest_pt is not None:
                            guidance = GuidanceOut(
                                azimuth_deg=round(bearing, 1),
                                direction_zh=dir_txt,
                                distance_m=round(dist_m, 2),
                                nearest_walkway_name=ww_name,
                                distance_to_walkway_m=round(ww_dist, 2),
                                nearest_walkway_point=closest_pt,
                                walk_path=_parse_geojson(g_row["path_json"]),
                                walk_path_m=round(g_row["path_m"], 1) if g_row["path_m"] is not None else None,
                                summary_text=f"老人在{dir_txt}方向约 {round(dist_m)} 米，距{ww_name} {round(ww_dist)} 米",
                            )

                latest_out = (
                    LatestStateOut(
                        last_reported_at=r["last_reported_at"],
                        last_valid_at=r["last_valid_at"],
                        geom=_parse_geojson(r["elder_geom_json"]),
                        battery=int(r["battery"]) if r["battery"] is not None else None,
                        quality_flag=r["quality_flag"],
                        offline=bool(r["offline"]),
                    )
                    if r["elder_geom_json"] is not None
                    else None
                )
                task_status = "closed" if not active else ("accepted" if r["assignee_id"] is not None else "pending")
                results.append(
                    AssistTaskOut(
                        task_id=int(r["task_id"]),
                        alert_id=int(r["alert_id"]),
                        elder_id=int(r["elder_id"]),
                        elder_name=str(r["elder_name"]) if r["elder_name"] is not None else None,
                        community=str(r["community"]),
                        alert_level=int(r["alert_level"]),
                        alert_reason=list(r["alert_reason"] or []),
                        level=int(r["alert_level"]),
                        reasons=list(r["alert_reason"] or []),
                        status=task_status,
                        requested_by=int(r["requested_by"]) if r["requested_by"] is not None else None,
                        requested_by_name=str(r["requested_by_name"]) if r["requested_by_name"] is not None else None,
                        assignee_id=int(r["assignee_id"]) if r["assignee_id"] is not None else None,
                        assignee_name=str(r["assignee_name"]) if r["assignee_name"] is not None else None,
                        candidate_ids=[int(uid) for uid in (r["candidate_ids"] or [])],
                        created_at=r["created_at"],
                        accepted_at=r["accepted_at"],
                        end_time=r["end_time"],
                        result=str(r["result"]) if r["result"] is not None else None,
                        is_candidate=bool(r["is_candidate"]),
                        is_assignee=is_assignee,
                        elder_latest=latest_out,
                        guidance=guidance,
                    )
                )
        return results

    async def request_assist(self, user: DemoUserOut, alert_id: int) -> AssistTaskOut:
        """按同社区 KNN <-> 选取最近两名值班网格员创建协助任务。"""
        if user.role not in ("elder", "family"):
            raise HTTPException(status_code=403, detail="无权发起社区协助")
        async with self.scoped_cursor(user) as cur:
            try:
                await cur.execute(
                    "SELECT sw.fn_request_assist(%s, %s) AS task_id",
                    (alert_id, TASK_CANDIDATE_COUNT),
                )
            except psycopg.errors.NoDataFound as exc:
                raise HTTPException(404, "未找到告警") from exc
            except psycopg.errors.ObjectNotInPrerequisiteState as exc:
                raise HTTPException(409, "该告警已关闭，无法派单") from exc
            except psycopg.errors.UniqueViolation as exc:
                raise HTTPException(status_code=409, detail="该告警已有进行中的协助任务") from exc
            except psycopg.errors.InsufficientPrivilege as exc:
                raise HTTPException(status_code=403, detail=str(exc)) from exc
            row = await cur.fetchone()
            if row is None or row["task_id"] is None:
                raise HTTPException(status_code=409, detail="无可用定位或同社区无值班网格员")
            task_id = int(row["task_id"])
        tasks = await self.list_tasks(user, task_id=task_id)
        task = tasks[0] if tasks else None
        if task is None:
            raise HTTPException(status_code=404, detail="任务创建后不可见")
        return task

    async def accept_task(self, user: DemoUserOut, task_id: int) -> AssistTaskOut:
        """事务内条件更新原子抢单：仅更新未接单且未结束的任务。"""
        if user.role != "worker":
            raise HTTPException(status_code=403, detail="仅受邀候选网格员可接单")
        async with self.scoped_cursor(user) as cur:
            try:
                await cur.execute("SELECT sw.fn_accept_task(%s)", (task_id,))
            except psycopg.errors.InsufficientPrivilege as exc:
                raise HTTPException(403, "仅受邀候选网格员可接单") from exc
            except (psycopg.errors.UniqueViolation, psycopg.errors.SerializationFailure) as exc:
                raise HTTPException(status_code=409, detail="该任务已被其他网格员接单或已结束") from exc
            if await cur.fetchone() is None:
                raise HTTPException(status_code=409, detail="该任务已被其他网格员接单或已结束")
        tasks = await self.list_tasks(user, task_id=task_id)
        task = tasks[0] if tasks else None
        if task is None:
            raise HTTPException(status_code=404, detail=f"未找到任务: {task_id}")
        return task

    async def concurrent_accept_demo(self, task_id: int) -> ConcurrentAcceptDemoResponse:
        """使用两条独立事务模拟该任务实际受邀的两位网格员并发抢单。"""

        accounts = await self.load_walk_accounts()
        async def _attempt(worker_id: int) -> AcceptResultItem:
            worker = accounts[worker_id]
            try:
                out = await self.accept_task(worker, task_id)
                return AcceptResultItem(
                    user_id=worker.user_id,
                    name=worker.name,
                    status_code=200,
                    accepted=True,
                    message=out.guidance.summary_text if out.guidance else "接单成功",
                )
            except HTTPException as exc:
                return AcceptResultItem(
                    user_id=worker.user_id,
                    name=worker.name,
                    status_code=exc.status_code,
                    accepted=False,
                    message=str(exc.detail),
                )

        invited = []
        for worker in accounts.values():
            if worker.role == "worker":
                async with self.scoped_cursor(worker) as cur:
                    await cur.execute("SELECT sw.fn_is_task_candidate(%s) AS invited", (task_id,))
                    row = await cur.fetchone()
                    if row and row["invited"]:
                        invited.append(worker.user_id)
        if len(invited) != 2:
            raise HTTPException(409, "需要两名受邀网格员才能演示并发接单")
        results = await asyncio.gather(*(_attempt(uid) for uid in invited))
        winner = next((item for item in results if item.accepted), None)
        return ConcurrentAcceptDemoResponse(
            task_id=task_id,
            winner_id=winner.user_id if winner is not None else None,
            winner_name=winner.name if winner is not None else None,
            results=list(results),
        )

    async def submit_task_feedback(self, user: DemoUserOut, task_id: int, result: str) -> AssistTaskOut:
        """接单网格员提交处置反馈。"""
        if user.role != "worker":
            raise HTTPException(status_code=403, detail="仅接单网格员可提交反馈")
        async with self.scoped_cursor(user) as cur:
            await cur.execute(
                """
                UPDATE sw.assist_task
                SET result = %s
                WHERE task_id = %s AND assignee_id = %s AND end_time IS NULL
                RETURNING task_id
                """,
                (result, task_id, user.user_id),
            )
            if await cur.fetchone() is None:
                # 仅向实际接单人说明结单状态，其他人统一按无权限处理。
                await cur.execute(
                    "SELECT 1 FROM sw.assist_task WHERE task_id = %s AND assignee_id = %s AND end_time IS NOT NULL",
                    (task_id, user.user_id),
                )
                if await cur.fetchone() is not None:
                    raise HTTPException(409, "任务已结束，无法修改反馈")
                raise HTTPException(status_code=403, detail="仅接单网格员可提交反馈")
        tasks = await self.list_tasks(user, task_id=task_id)
        task = tasks[0] if tasks else None
        if task is None:
            raise HTTPException(status_code=404, detail=f"未找到任务: {task_id}")
        return task

    async def build_sse_tick_payload(self, user_id: int, sim_state: dict[str, Any]) -> dict[str, Any]:
        """Postgres 模式下按调用者角色查询实时状态构建 SSE tick。"""
        user = await self.lookup_user(user_id)
        if user is None:
            return {"simulation": sim_state, "latest_state": None}
        elder_id = int(sim_state.get("elder_id") or DEMO_ELDER_ID)
        try:
            overview = await self.get_elder_overview(user, elder_id, include_activity=False)
        except HTTPException as exc:
            if exc.status_code in (403, 404):
                return {"simulation": sim_state, "latest_state": None}
            raise
        return {
            "simulation": sim_state,
            "latest_state": overview.latest_state.model_dump(mode="json") if overview.latest_state else None,
        }

    async def build_sse_alert_payload(self, user_id: int, alert_id: int) -> dict[str, Any] | None:
        """Postgres 模式下按调用者权限构建 SSE alert。"""
        user = await self.lookup_user(user_id)
        if user is None:
            return None
        alerts = await self.list_alerts(user, alert_id=alert_id)
        match = alerts[0] if alerts else None
        return match.model_dump(mode="json") if match else None

    async def build_sse_task_payload(self, user_id: int, task_id: int) -> dict[str, Any] | None:
        """Postgres 模式下按调用者权限构建 SSE task。"""
        user = await self.lookup_user(user_id)
        if user is None:
            return None
        tasks = await self.list_tasks(user, task_id=task_id)
        match = tasks[0] if tasks else None
        return match.model_dump(mode="json") if match else None

    async def _ensure_patrol_chains(
        self, elder_id: int
    ) -> list[tuple[int, float, list[tuple[float, float]], list[float]]]:
        """从 sw.demo_patrol_snapshot 一次性构建某老人所在城区的连通陆地路网巡逻链。"""
        cached = self._patrol_chains.get(elder_id)
        if cached is not None:
            return cached
        district_map = {2: "拱墅区", 3: "上城区", 4: "西湖区", 5: "滨江区"}
        district = district_map.get(elder_id)
        if district is None:
            return []
        async with self.pool.connection() as conn, conn.cursor() as cur:
            await cur.execute("SELECT sw.demo_patrol_snapshot(%s)", (district,))
            row = await cur.fetchone()
        if not row or not row[0]:
            return []
        snap = row[0]
        workers = snap.get("workers") or []
        edges_raw = snap.get("edges") or []
        edge_by_id: dict[int, dict[str, Any]] = {int(e["id"]): e for e in edges_raw}
        adj: dict[int, list[int]] = {}
        for e in edges_raw:
            eid = int(e["id"])
            adj.setdefault(int(e["s"]), []).append(eid)
            adj.setdefault(int(e["t"]), []).append(eid)

        chains: list[tuple[int, float, list[tuple[float, float]], list[float]]] = []
        for w in workers:
            if not w.get("on_duty"):
                continue
            uid = int(w["user_id"])
            speed = float(w.get("speed_mps") or 0.0)
            start_eid = int(w["edge_id"])
            start_prog = float(w.get("progress") or 0.5)
            start_fwd = bool(w.get("forward", True))
            start_edge = edge_by_id.get(start_eid)
            if start_edge is None or speed <= 0.0:
                continue
            must_route = (uid % 10) in (1, 2) and bool(start_edge.get("r"))

            ax, ay = float(start_edge["ax"]), float(start_edge["ay"])
            bx, by = float(start_edge["bx"]), float(start_edge["by"])
            sx = ax + (bx - ax) * start_prog
            sy = ay + (by - ay) * start_prog
            pts: list[tuple[float, float]] = [(sx, sy)]
            cur_node = int(start_edge["t"]) if start_fwd else int(start_edge["s"])
            pts.append((bx, by) if start_fwd else (ax, ay))
            cur_len = math.hypot(pts[-1][0] - pts[-2][0], pts[-1][1] - pts[-2][1])
            cum_lens: list[float] = [0.0, cur_len]
            visited_edges: set[int] = {start_eid}
            prev_eid = start_eid

            for hop in range(80):
                if cur_len >= 1600.0:
                    break
                cands = [
                    eid
                    for eid in adj.get(cur_node, [])
                    if eid != prev_eid and (not must_route or bool(edge_by_id[eid].get("r")))
                ]
                if not cands:
                    break
                unvisited = [eid for eid in cands if eid not in visited_edges]
                pool = unvisited or cands
                def _edge_sort_key(eid: int, u: int = uid, h: int = hop) -> int:
                    return abs((eid * 2654435761 ^ u * 31 ^ h) % 9973)

                pool.sort(key=_edge_sort_key)
                nxt_eid = pool[0]
                nxt = edge_by_id[nxt_eid]
                visited_edges.add(nxt_eid)
                prev_eid = nxt_eid
                if int(nxt["s"]) == cur_node:
                    nxt_pt = (float(nxt["bx"]), float(nxt["by"]))
                    cur_node = int(nxt["t"])
                else:
                    nxt_pt = (float(nxt["ax"]), float(nxt["ay"]))
                    cur_node = int(nxt["s"])
                seg = math.hypot(nxt_pt[0] - pts[-1][0], nxt_pt[1] - pts[-1][1])
                if seg > 0.1:
                    pts.append(nxt_pt)
                    cur_len += seg
                    cum_lens.append(cur_len)

            if len(pts) >= 2 and cur_len > 1.0:
                chains.append((uid, speed, pts, cum_lens))

        self._patrol_chains[elder_id] = chains
        return chains

    @staticmethod
    def _sample_chain(
        pts: list[tuple[float, float]], cum_lens: list[float], dist_m: float
    ) -> tuple[float, float]:
        total = cum_lens[-1]
        if total <= 1e-6:
            return pts[0]
        s = dist_m % (2.0 * total)
        if s > total:
            s = 2.0 * total - s
        lo, hi = 0, len(cum_lens) - 1
        while lo + 1 < hi:
            mid = (lo + hi) // 2
            if cum_lens[mid] <= s:
                lo = mid
            else:
                hi = mid
        seg = cum_lens[hi] - cum_lens[lo]
        t = (s - cum_lens[lo]) / seg if seg > 1e-6 else 0.0
        return (
            pts[lo][0] + (pts[hi][0] - pts[lo][0]) * t,
            pts[lo][1] + (pts[hi][1] - pts[lo][1]) * t,
        )

    async def _write_chains_offset(
        self,
        chains: list[tuple[int, float, list[tuple[float, float]], list[float]]],
        offset_s: float,
        skip_user_ids: list[int] | None,
        recorded_at: datetime | None = None,
    ) -> None:
        skip = set(skip_user_ids or [])
        items: list[dict[str, Any]] = []
        for uid, speed, pts, cum_lens in chains:
            if uid in skip:
                continue
            x, y = self._sample_chain(pts, cum_lens, speed * max(0.0, offset_s))
            items.append({"user_id": uid, "x": round(x, 3), "y": round(y, 3)})
        if not items:
            return
        async with self.pool.connection() as conn, conn.transaction():
            await conn.execute(
                "SELECT sw.demo_set_workers_batch(%s::jsonb, %s::timestamptz)",
                (json.dumps(items), recorded_at),
            )

    async def sync_demo_workers_to_time(
        self,
        elder_id: int,
        sim_time: datetime | None,
        skip_user_ids: list[int] | None = None,
    ) -> bool:
        """按演示时间轴（相对 08:00:00 的秒数）确定性同步某城区全部在岗网格员到对应陆地道路位置。"""
        if not self.demo_replay:
            return False
        start_ts = datetime.combine(date.fromisoformat(SIM_DATE_STR), SIM_START_TIME, tzinfo=BEIJING_TZ)
        target_ts = sim_time or start_ts
        offset_s = max(0.0, min(86400.0, (target_ts - start_ts).total_seconds()))
        try:
            chains = await self._ensure_patrol_chains(elder_id)
            if not chains:
                return False
            self._worker_elapsed_s[elder_id] = offset_s
            await self._write_chains_offset(chains, offset_s, skip_user_ids, target_ts)
            return True
        except (psycopg.errors.UndefinedFunction, psycopg.errors.UndefinedTable):
            return False

    async def tick_demo_workers(
        self,
        step_seconds: float = 1.0,
        skip_user_ids: list[int] | None = None,
        *,
        elder_ids: list[int] | None = None,
    ) -> None:
        """演示模式下按秒平滑推进在岗网格员陆地道路巡逻位置（与拖动时间条共享同一条确定性巡逻链）。"""
        if not self.demo_replay:
            return
        if elder_ids is not None:
            try:
                any_used = False
                for eid in elder_ids:
                    chains = await self._ensure_patrol_chains(eid)
                    if not chains:
                        continue
                    next_s = self._worker_elapsed_s.get(eid, 0.0) + max(0.0, step_seconds)
                    self._worker_elapsed_s[eid] = next_s
                    await self._write_chains_offset(chains, next_s, skip_user_ids)
                    any_used = True
                if any_used:
                    return
            except (psycopg.errors.UndefinedFunction, psycopg.errors.UndefinedTable):
                pass
        try:
            skip_ids = list(skip_user_ids or [])
            async with self.pool.connection() as conn, conn.transaction():
                await conn.execute(
                    "SELECT sw.demo_tick_workers(%s::double precision, %s::bigint[])",
                    (step_seconds, skip_ids),
                )
        except (psycopg.errors.UndefinedFunction, psycopg.errors.UndefinedTable):
            pass

    async def get_nearby_workers(
        self,
        user: DemoUserOut,
        elder_id: int,
        *,
        radius_m: float = DEFAULT_NEARBY_RADIUS_M,
        force: bool = False,
        assigned_worker_id: int | None = None,
    ) -> NearbyWorkersResponse:
        """使用 PostGIS ST_DWithin（EPSG:4549）查询老人周边网格员，含 30 秒重算窗口。"""
        can_live_loc = False
        if user.role == "family":
            scopes = await self.get_user_effective_permissions(user, elder_id)
            if not any(s in scopes for s in ("location", "alert", "assist")):
                raise HTTPException(status_code=403, detail="无权查看该老人周边网格员")
            can_live_loc = "location" in scopes
        elif user.role == "elder":
            if user.elder_id != elder_id:
                raise HTTPException(status_code=403, detail="仅可查看本人周边网格员")
            can_live_loc = True
        elif user.role == "worker":
            perms = await self.get_user_effective_permissions(user, elder_id)
            if "view_assigned_latest_location" not in perms:
                raise HTTPException(status_code=403, detail="仅接单期间可查看该老人周边网格员")
            can_live_loc = True
        elif user.role == "admin":
            raise HTTPException(status_code=403, detail="管理员无权查看老人周边位置")

        cache_key = (elder_id, int(round(radius_m)), assigned_worker_id, can_live_loc)
        now_mono = time.monotonic()
        cached = self._nearby_cache.get(cache_key)
        if not force and cached is not None:
            cached_at, cached_resp = cached
            elapsed = now_mono - cached_at
            if elapsed < NEARBY_REFRESH_SECONDS:
                secs_left = max(1, int(math.ceil(NEARBY_REFRESH_SECONDS - elapsed)))
                return cached_resp.model_copy(update={"next_refresh_seconds": secs_left})

        # 网格员巡逻位置仅由 main.py 的 1 Hz 调度器在播放运行期间推进；查询接口保持只读，避免静止状态偷动或 2x 叠加位移

        async with self.scoped_cursor(user) as cur:
            await cur.execute(
                """
                WITH origin AS (
                    SELECT COALESCE(
                        (SELECT geom FROM sw.elder_latest_state WHERE elder_id = %s AND geom IS NOT NULL),
                        (SELECT geom FROM sw.familiar_place WHERE elder_id = %s AND place_type = 'home' LIMIT 1)
                    ) AS geom
                )
                SELECT
                    ST_X(ST_Transform(o.geom, 4326)) AS elder_lon,
                    ST_Y(ST_Transform(o.geom, 4326)) AS elder_lat,
                    wl.user_id, u.name, u.community, wl.on_duty, wl.recorded_at,
                    ST_X(wl.geom) AS wx, ST_Y(wl.geom) AS wy,
                    ST_X(ST_Transform(wl.geom, 4326)) AS wlon,
                    ST_Y(ST_Transform(wl.geom, 4326)) AS wlat,
                    ST_Distance(wl.geom, o.geom) AS distance_m
                FROM origin o
                JOIN sw.worker_location wl ON (
                    o.geom IS NOT NULL AND (
                        ST_DWithin(wl.geom, o.geom, %s)
                        OR (%s::bigint IS NOT NULL AND wl.user_id = %s::bigint)
                    )
                )
                JOIN sw.app_user u ON u.user_id = wl.user_id
                ORDER BY (wl.user_id = %s::bigint) DESC, distance_m ASC
                """,
                (elder_id, elder_id, radius_m, assigned_worker_id, assigned_worker_id, assigned_worker_id),
            )
            rows = list(await cur.fetchall())

            # 若该老人无附近网格员，优先保留其最新定位，再回退到常去地点中的家。
            elder_lon: float
            elder_lat: float
            if rows:
                elder_lon = float(rows[0]["elder_lon"])
                elder_lat = float(rows[0]["elder_lat"])
            else:
                await cur.execute(
                    """
                    SELECT ST_X(ST_Transform(geom, 4326)) AS lon, ST_Y(ST_Transform(geom, 4326)) AS lat
                    FROM sw.elder_latest_state WHERE elder_id = %s AND geom IS NOT NULL
                    """,
                    (elder_id,),
                )
                origin_row = await cur.fetchone()
                if origin_row is None:
                    await cur.execute(
                        """
                        SELECT ST_X(ST_Transform(geom, 4326)) AS lon, ST_Y(ST_Transform(geom, 4326)) AS lat
                        FROM sw.familiar_place WHERE elder_id = %s AND place_type = 'home' LIMIT 1
                        """,
                        (elder_id,),
                    )
                    origin_row = await cur.fetchone()
                if origin_row:
                    elder_lon, elder_lat = float(origin_row["lon"]), float(origin_row["lat"])
                else:
                    elder_lon, elder_lat = 120.132773, 30.308495

        items: list[NearbyWorkerItem] = []
        for r in rows:
            uid = int(r["user_id"])
            wx, wy = float(r["wx"]), float(r["wy"])
            prev = self._last_worker_pos.get(uid)
            heading = 0.0
            if prev is not None and math.hypot(wx - prev[0], wy - prev[1]) > 0.5:
                from shapely.geometry import Point as ShpPoint

                heading = round(azimuth_deg(ShpPoint(*prev), ShpPoint(wx, wy)), 1)
            self._last_worker_pos[uid] = (wx, wy)
            items.append(
                NearbyWorkerItem(
                    user_id=uid,
                    name=str(r["name"]),
                    community=str(r["community"]),
                    on_duty=bool(r["on_duty"]),
                    lon=round(float(r["wlon"]), 6),
                    lat=round(float(r["wlat"]), 6),
                    distance_m=round(float(r["distance_m"]), 1),
                    recorded_at=r["recorded_at"],
                    heading_deg=heading,
                    assigned=(assigned_worker_id is not None and uid == assigned_worker_id),
                )
            )

        now_dt = datetime.now().astimezone()
        resp = NearbyWorkersResponse(
            elder_id=elder_id,
            elder_lon=round(elder_lon, 6),
            elder_lat=round(elder_lat, 6),
            radius_m=radius_m,
            computed_at=now_dt,
            next_refresh_at=now_dt + timedelta(seconds=NEARBY_REFRESH_SECONDS),
            next_refresh_seconds=NEARBY_REFRESH_SECONDS,
            refresh_interval_seconds=NEARBY_REFRESH_SECONDS,
            workers=items,
        )
        self._nearby_cache[cache_key] = (now_mono, resp)
        return resp

    async def get_hospitals_in_bbox(
        self,
        user: DemoUserOut,
        west: float,
        south: float,
        east: float,
        north: float,
        zoom: int,
    ) -> GeoJSONFeatureCollection:
        """按缩放级别与视窗返回杭州医院 POI（zoom < 13 返回空集合）。"""
        if zoom < 13:
            return GeoJSONFeatureCollection(features=[])
        q_west = max(west, 119.5)
        q_south = max(south, 29.8)
        q_east = min(east, 121.0)
        q_north = min(north, 30.8)
        if q_west >= q_east or q_south >= q_north:
            return GeoJSONFeatureCollection(features=[])
        try:
            async with self.scoped_cursor(user) as cur:
                await cur.execute(
                    """
                    SELECT id, name, district, address, category, kind, source,
                           ST_X(ST_Transform(geom, 4326)) AS lon,
                           ST_Y(ST_Transform(geom, 4326)) AS lat
                    FROM hangzhou_osm.hospital
                    WHERE ST_Intersects(geom, ST_Transform(ST_MakeEnvelope(%s,%s,%s,%s,4326),4549))
                      AND EXISTS (
                          SELECT 1 FROM (SELECT ST_Union(b.geom) AS geom FROM hangzhou_osm.boundary b) u
                          WHERE ST_Covers(u.geom, hangzhou_osm.hospital.geom)
                      )
                    ORDER BY id
                    LIMIT 200
                    """,
                    (q_west, q_south, q_east, q_north),
                )
                rows = list(await cur.fetchall())
            return GeoJSONFeatureCollection(
                features=[
                    GeoJSONFeature(
                        id=str(r["id"]),
                        geometry=GeoJSONGeometry(type="Point", coordinates=[round(float(r["lon"]), 6), round(float(r["lat"]), 6)]),
                        properties={
                            "id": str(r["id"]),
                            "name": str(r["name"]),
                            "district": str(r["district"] or ""),
                            "address": str(r["address"] or ""),
                            "kind": str(r["kind"] or "医院"),
                            "category": str(r["category"] or "hospital"),
                            "source": str(r["source"] or "osm"),
                        },
                    )
                    for r in rows
                ]
            )
        except (
            psycopg.errors.UndefinedTable,
            psycopg.errors.InvalidSchemaName,
            psycopg.errors.InsufficientPrivilege,
        ):
            return query_local_hospitals_bbox(q_west, q_south, q_east, q_north, zoom)

    async def get_nearest_hospitals(
        self,
        user: DemoUserOut,
        *,
        elder_id: int | None = None,
        lon: float | None = None,
        lat: float | None = None,
        limit: int = 3,
        emergency_only: bool = False,
    ) -> NearestHospitalsResponse:
        """使用 PostGIS KNN <-> 在 EPSG:4549 下查询最近杭州医院。"""
        origin_lon = lon
        origin_lat = lat
        if (origin_lon is None or origin_lat is None) and elder_id is not None:
            async with self.scoped_cursor(user) as cur:
                await cur.execute(
                    """
                    SELECT ST_X(ST_Transform(geom, 4326)) AS lon, ST_Y(ST_Transform(geom, 4326)) AS lat
                    FROM sw.elder_latest_state WHERE elder_id = %s AND geom IS NOT NULL
                    """,
                    (elder_id,),
                )
                row = await cur.fetchone()
                if row is None:
                    await cur.execute(
                        """
                        SELECT ST_X(ST_Transform(geom, 4326)) AS lon, ST_Y(ST_Transform(geom, 4326)) AS lat
                        FROM sw.familiar_place WHERE elder_id = %s AND place_type = 'home' LIMIT 1
                        """,
                        (elder_id,),
                    )
                    row = await cur.fetchone()
                if row is not None:
                    origin_lon, origin_lat = float(row["lon"]), float(row["lat"])
        if origin_lon is None or origin_lat is None:
            raise HTTPException(status_code=422, detail="请提供 elder_id 或经纬度坐标")
        safe_limit = max(1, min(limit, 20))
        try:
            rows: list[dict[str, Any]] = []
            async with self.scoped_cursor(user) as cur:
                if emergency_only:
                    await cur.execute(
                        """
                        WITH origin AS (
                            SELECT ST_Transform(ST_SetSRID(ST_MakePoint(%s, %s), 4326), 4549) AS geom
                        )
                        SELECT h.id, h.name, h.district, h.address, h.kind,
                               ST_X(ST_Transform(h.geom, 4326)) AS lon,
                               ST_Y(ST_Transform(h.geom, 4326)) AS lat,
                               ST_Distance(h.geom, o.geom) AS distance_m
                        FROM hangzhou_osm.hospital h CROSS JOIN origin o
                        WHERE h.kind IN ('综合医院', '中医院')
                          AND h.name !~ '美容|整形|口腔|牙科|眼科|皮肤|医美|妇产|妇幼|儿童|精神|心理|耳鼻喉|康复|肛肠|生殖|不孕|植发|体检|月子|护理|宠物|兽医'
                          AND EXISTS (
                              SELECT 1 FROM (SELECT ST_Union(b.geom) AS geom FROM hangzhou_osm.boundary b) u
                              WHERE ST_Covers(u.geom, h.geom)
                          )
                        ORDER BY h.geom <-> o.geom
                        LIMIT %s
                        """,
                        (origin_lon, origin_lat, safe_limit),
                    )
                    rows = list(await cur.fetchall())
                if not rows:
                    await cur.execute(
                        """
                        WITH origin AS (
                            SELECT ST_Transform(ST_SetSRID(ST_MakePoint(%s, %s), 4326), 4549) AS geom
                        )
                        SELECT h.id, h.name, h.district, h.address, h.kind,
                               ST_X(ST_Transform(h.geom, 4326)) AS lon,
                               ST_Y(ST_Transform(h.geom, 4326)) AS lat,
                               ST_Distance(h.geom, o.geom) AS distance_m
                        FROM hangzhou_osm.hospital h CROSS JOIN origin o
                        WHERE EXISTS (
                            SELECT 1 FROM (SELECT ST_Union(b.geom) AS geom FROM hangzhou_osm.boundary b) u
                            WHERE ST_Covers(u.geom, h.geom)
                        )
                        ORDER BY h.geom <-> o.geom
                        LIMIT %s
                        """,
                        (origin_lon, origin_lat, safe_limit),
                    )
                    rows = list(await cur.fetchall())
            return NearestHospitalsResponse(
                origin_lon=round(origin_lon, 6),
                origin_lat=round(origin_lat, 6),
                hospitals=[
                    NearestHospitalItem(
                        id=str(r["id"]),
                        name=str(r["name"]),
                        district=str(r["district"] or ""),
                        address=str(r["address"] or ""),
                        kind=str(r["kind"] or "医院"),
                        lon=round(float(r["lon"]), 6),
                        lat=round(float(r["lat"]), 6),
                        distance_m=round(float(r["distance_m"]), 1),
                    )
                    for r in rows
                ],
            )
        except (
            psycopg.errors.UndefinedTable,
            psycopg.errors.InvalidSchemaName,
            psycopg.errors.InsufficientPrivilege,
        ):
            return NearestHospitalsResponse(
                origin_lon=round(origin_lon, 6),
                origin_lat=round(origin_lat, 6),
                hospitals=query_local_nearest_hospitals(
                    origin_lon, origin_lat, safe_limit, emergency_only=emergency_only
                ),
            )
