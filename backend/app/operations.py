"""PostGIS 维护接口，所有读写沿用仓储的事务角色和 RLS。"""

from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.auth import resolve_current_user
from app.repositories.postgres_repo import PostgresPathGuardRepository
from app.schemas import DemoUserOut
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
    repo: PostgresPathGuardRepository, bus: SSEBroadcaster, simulator: TrajectorySimulator | None
) -> APIRouter:
    router = APIRouter(prefix="/api/manage", tags=["management"])

    def require(actor: DemoUserOut, role: str) -> None:
        if actor.role != role:
            raise HTTPException(403, "当前账号无此操作权限")

    async def changed(geometry: bool = False) -> dict[str, bool]:
        if geometry and simulator:
            await simulator.refresh_geometry()
        await bus.publish_per_user("status", lambda uid: {"user_id": uid, "reason": "data_changed"})
        return {"ok": True}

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
                WHERE b.elder_id=%s AND t.ended_at <= sw.business_time() AND l.quality_flag='valid'
                  AND NOT (%s AND t.binding_id=1001 AND t.trip_id=6)
                GROUP BY t.binding_id,t.trip_id HAVING count(*)>=2 ORDER BY t.started_at DESC
            """,
                (elder_id, repo.demo_replay),
            )
            return list(await cur.fetchall())

    @router.put("/trips/{binding}/{trip}")
    async def review(binding: int, trip: int, confirmed: bool, actor: Actor) -> dict[str, bool]:
        require(actor, "family")
        if repo.demo_replay and (binding, trip) == (1001, 6):
            raise HTTPException(409, "当前回放不能作为历史样本")
        async with repo.scoped_cursor(actor) as cur:
            await cur.execute(
                """
                UPDATE sw.trip t SET is_habit_sample=%s,confirmed_by=%s
                FROM sw.device_binding b WHERE t.binding_id=b.binding_id AND t.binding_id=%s
                AND t.trip_id=%s AND t.ended_at<=sw.business_time()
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
        return await changed(True)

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
    async def zone(payload: Zone, actor: Actor) -> dict[str, bool]:
        require(actor, "admin")
        async with repo.scoped_cursor(actor) as cur:
            await cur.execute(
                """
                INSERT INTO sw.danger_zone(name,zone_type,is_forbidden,geom)
                VALUES (%s,'community',%s,ST_Buffer(ST_Transform(ST_SetSRID(ST_MakePoint(%s,%s),4326),4549),%s))
            """,
                (payload.name.strip(), payload.forbidden, payload.lon, payload.lat, payload.radius),
            )
        return await changed(True)

    @router.delete("/zones/{zone_id}")
    async def delete_zone(zone_id: int, actor: Actor) -> dict[str, bool]:
        require(actor, "admin")
        async with repo.scoped_cursor(actor) as cur:
            await cur.execute(
                "DELETE FROM sw.danger_zone WHERE zone_id=%s AND zone_type='community' RETURNING zone_id", (zone_id,)
            )
            if not await cur.fetchone():
                raise HTTPException(404, "仅可移除新建的社区风险区")
        return await changed(True)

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

    return router
