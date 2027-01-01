"""手表写入与独立于回放时钟的在线状态检查。"""

import asyncio
import logging
import secrets
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import APIRouter, HTTPException, Request
from psycopg import AsyncCursor
from pydantic import AwareDatetime, BaseModel, Field

from app.repositories.postgres_repo import PostgresPathGuardRepository
from app.sse import SSEBroadcaster

SCAN_SECONDS = 10
ID = Annotated[int, Field(gt=0, lt=2**63)]


class TripStart(BaseModel):
    binding_id: ID
    trip_id: ID
    route_name: str = Field(min_length=1, max_length=80, pattern=r"\S")
    started_at: AwareDatetime


class TripEnd(BaseModel):
    ended_at: AwareDatetime


class Sample(BaseModel):
    binding_id: ID
    recorded_at: AwareDatetime


class Fix(Sample):
    trip_id: ID
    lon: float = Field(ge=118, le=121)
    lat: float = Field(ge=29, le=31)
    battery: int = Field(ge=0, le=100)


class Pulse(Sample):
    bpm: int = Field(ge=1, le=300)


async def offline_ids(repo: PostgresPathGuardRepository) -> set[int]:
    async with repo.pool.connection() as conn:
        rows = await (await conn.execute("SELECT * FROM sw.offline_ids()")).fetchall()
        return {int(row[0]) for row in rows}


async def monitor(repo: PostgresPathGuardRepository, bus: SSEBroadcaster) -> None:
    previous: set[int] = set()
    while True:
        try:
            current = await offline_ids(repo)
            changed = current ^ previous
            if changed:

                async def payload(
                    uid: int, changed: set[int] = changed, current: set[int] = current
                ) -> dict[str, Any] | None:
                    user = await repo.lookup_user(uid)
                    if user is None:
                        return None
                    visible = []
                    for eid in changed:
                        scopes = await repo.get_user_effective_permissions(user, eid)
                        if "location" in scopes or "view_assigned_latest_location" in scopes:
                            visible.append({"elder_id": eid, "offline": eid in current})
                    return {"user_id": uid, "reason": "connectivity", "changes": visible} if visible else None

                await bus.publish_per_user("status", payload)
            previous = current
        except Exception:
            logging.exception("离线状态扫描失败，下一周期重试")
        await asyncio.sleep(SCAN_SECONDS)


def ingestion(repo: PostgresPathGuardRepository, bus: SSEBroadcaster) -> APIRouter:
    router = APIRouter(prefix="/api", tags=["device"])

    @asynccontextmanager
    async def writer(request: Request, bid: int) -> AsyncIterator[tuple[AsyncCursor[Any], int]]:
        device = request.headers.get("x-device-id", "")
        if not device.isascii() or not device.isdecimal() or len(device) > 19:
            raise HTTPException(401, "需要设备编号")
        key = request.app.state.container.settings.device_credentials.get(int(device))
        if (
            not key
            or not key.get_secret_value()
            or not secrets.compare_digest(
                request.headers.get("authorization", "").encode(), ("Bearer " + key.get_secret_value()).encode()
            )
        ):
            raise HTTPException(401, "设备凭据无效")
        async with repo.pool.connection() as conn, conn.transaction(), conn.cursor() as cur:
            await cur.execute("SET LOCAL ROLE sw_ingest")
            await cur.execute("SELECT set_config('app.device_id',%s,true)", (device,))
            await cur.execute("SELECT sw.ingest_binding(%s)", (bid,))
            row = await cur.fetchone()
            assert row is not None
            yield cur, int(row[0])
        await bus.publish_per_user("status", lambda uid: {"user_id": uid, "reason": "data_changed"})

    def check_time(at: datetime) -> None:
        if at > datetime.now(UTC):
            raise HTTPException(422, "上报时间不能在未来")

    @router.post("/trips", status_code=201)
    async def start(request: Request, data: TripStart) -> dict[str, int]:
        check_time(data.started_at)
        async with writer(request, data.binding_id) as (cur, _):
            await cur.execute(
                """INSERT INTO sw.trip(binding_id,trip_id,route_name,started_at)
                             VALUES(%s,%s,%s,%s)""",
                (data.binding_id, data.trip_id, data.route_name.strip(), data.started_at),
            )
        return {"binding_id": data.binding_id, "trip_id": data.trip_id}

    @router.patch("/trips/{binding_id}/{trip_id}/end")
    async def end(request: Request, binding_id: ID, trip_id: ID, data: TripEnd) -> dict[str, bool]:
        check_time(data.ended_at)
        async with writer(request, binding_id) as (cur, _):
            await cur.execute(
                "SELECT started_at FROM sw.trip WHERE binding_id=%s AND trip_id=%s AND ended_at IS NULL FOR UPDATE",
                (binding_id, trip_id),
            )
            if not await cur.fetchone():
                raise HTTPException(409, "行程不存在或已结束")
            await cur.execute(
                """UPDATE sw.trip SET ended_at=%s WHERE binding_id=%s AND trip_id=%s AND started_at<%s
                AND NOT EXISTS(SELECT FROM sw.location_log WHERE binding_id=%s AND trip_id=%s AND recorded_at>=%s)""",
                (data.ended_at, binding_id, trip_id, data.ended_at, binding_id, trip_id, data.ended_at),
            )
            if not cur.rowcount:
                raise HTTPException(409, "结束时间必须晚于行程开始及最后一次定位")
        return {"ok": True}

    @router.post("/locations", status_code=201)
    async def locations(
        request: Request, data: Fix | Annotated[list[Fix], Field(min_length=1, max_length=500)]
    ) -> dict[str, int]:
        batch = sorted(data if isinstance(data, list) else [data], key=lambda x: x.recorded_at)
        first = batch[0]
        check_time(batch[-1].recorded_at)
        if any((x.binding_id, x.trip_id) != (first.binding_id, first.trip_id) for x in batch):
            raise HTTPException(422, "批次必须属于同一绑定和行程")
        async with writer(request, first.binding_id) as (cur, _):
            await cur.execute(
                """SELECT started_at FROM sw.trip WHERE binding_id=%s AND trip_id=%s
                AND ended_at IS NULL AND started_at<=%s FOR UPDATE""",
                (first.binding_id, first.trip_id, first.recorded_at),
            )
            if not await cur.fetchone():
                raise HTTPException(409, "行程未开始或已结束")
            await cur.executemany(
                """INSERT INTO sw.location_log(binding_id,trip_id,recorded_at,geom,battery)
                VALUES (%s,%s,%s,ST_Transform(ST_SetSRID(ST_MakePoint(%s,%s),4326),4549),%s)""",
                [(x.binding_id, x.trip_id, x.recorded_at, x.lon, x.lat, x.battery) for x in batch],
            )
        return {"inserted": len(batch)}

    @router.post("/elders/{elder_id}/heart-rate", status_code=201)
    async def pulse(request: Request, elder_id: ID, data: Pulse) -> dict[str, bool]:
        check_time(data.recorded_at)
        async with writer(request, data.binding_id) as (cur, eid):
            if elder_id != eid:
                raise HTTPException(403, "绑定对象不匹配")
            await cur.execute(
                "INSERT INTO sw.device_event(binding_id,recorded_at,event_type,value) VALUES(%s,%s,'heart_rate',%s)",
                (data.binding_id, data.recorded_at, data.bpm),
            )
        return {"ok": True}

    return router
