"""管理员维护、时段走廊与 GeoJSON 输入校验。"""

from collections.abc import Awaitable, Callable
from datetime import time
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator
from shapely.geometry import LineString, Polygon

from app.auth import resolve_current_user
from app.ingest import ID
from app.repositories.postgres_repo import PostgresPathGuardRepository
from app.schemas import DemoUserOut, UserRole

Actor = Annotated[DemoUserOut, Depends(resolve_current_user)]
Name = Annotated[str, Field(min_length=1, max_length=80, pattern=r"\S")]
Point = tuple[Annotated[float, Field(ge=118, le=121)], Annotated[float, Field(ge=29, le=31)]]
Day = Literal["weekday", "weekend", "daily"]


def admin(user: Actor) -> None:
    if user.role != "admin":
        raise HTTPException(403, "仅管理员可维护")


class Profile(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: Name
    community: Name


class Account(Profile):
    user_id: ID
    role: UserRole
    elder_id: ID | None = None


class Binding(BaseModel):
    elder_id: ID
    device_id: ID
    bind_time: AwareDatetime


class Unbind(BaseModel):
    unbind_time: AwareDatetime


class Line(BaseModel):
    type: Literal["LineString"]
    coordinates: list[Point] = Field(min_length=2, max_length=5000)


class Walkway(BaseModel):
    name: Name
    geometry: Line


class Area(BaseModel):
    type: Literal["Polygon"]
    coordinates: list[list[Point]] = Field(min_length=1, max_length=100)


class PolygonZone(BaseModel):
    name: Name
    forbidden: bool
    geometry: Area

    def wkt(self) -> str:
        rings = self.geometry.coordinates
        if sum(map(len, rings)) > 5000 or any(len(r) < 4 or r[0] != r[-1] for r in rings):
            raise HTTPException(422, "多边形须闭合且总顶点数不超过 5000")
        geom = Polygon(rings[0], rings[1:])
        if not geom.is_valid or geom.area <= 0:
            raise HTTPException(422, "无效多边形")
        return str(geom.wkt)


class Schedule(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    route_name: Name
    day_type: Day
    start_time: time
    end_time: time

    @model_validator(mode="after")
    def valid_window(self) -> "Schedule":
        if self.start_time == self.end_time or self.start_time.tzinfo or self.end_time.tzinfo:
            raise ValueError("使用北京时间，开始和结束不可相同")
        return self


class Changes(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    route_name: Name | None = None
    day_type: Day | None = None
    start_time: time | None = None
    end_time: time | None = None


def management(repo: PostgresPathGuardRepository, changed: Callable[..., Awaitable[dict[str, bool]]]) -> APIRouter:
    router = APIRouter(prefix="/api/manage", dependencies=[Depends(admin)], tags=["management"])

    @router.post("/users", status_code=201)
    async def create_account(user: Actor, data: Account) -> dict[str, int]:
        if (data.role == "elder") != (data.elder_id is not None):
            raise HTTPException(422, "仅老人开户必须提供 elder_id")
        async with repo.scoped_cursor(user) as cur:
            await cur.execute(
                "INSERT INTO sw.app_user(user_id,name,role,community) VALUES(%s,%s,%s,%s)",
                (data.user_id, data.name, data.role, data.community),
            )
            if data.elder_id is not None:
                await cur.execute("INSERT INTO sw.elder(elder_id,user_id) VALUES(%s,%s)", (data.elder_id, data.user_id))
        return {"user_id": data.user_id}

    @router.put("/users/{uid}")
    async def update_account(user: Actor, uid: ID, data: Profile) -> dict[str, bool]:
        async with repo.scoped_cursor(user) as cur:
            await cur.execute(
                "UPDATE sw.app_user SET name=%s,community=%s WHERE user_id=%s", (data.name, data.community, uid)
            )
            if not cur.rowcount:
                raise HTTPException(404, "账号不存在")
        return await changed()

    @router.get("/bindings")
    async def bindings(user: Actor) -> list[dict[str, Any]]:
        async with repo.scoped_cursor(user) as cur:
            await cur.execute("SELECT * FROM sw.device_binding ORDER BY binding_id")
            return list(await cur.fetchall())

    @router.post("/bindings", status_code=201)
    async def bind(user: Actor, data: Binding) -> dict[str, Any]:
        async with repo.scoped_cursor(user) as cur:
            await cur.execute(
                "INSERT INTO sw.device_binding(device_id,elder_id,bind_time) VALUES(%s,%s,%s) RETURNING *",
                (data.device_id, data.elder_id, data.bind_time),
            )
            row = await cur.fetchone()
            assert row
        await changed()
        return row

    @router.patch("/bindings/{bid}")
    async def unbind(user: Actor, bid: ID, data: Unbind) -> dict[str, bool]:
        async with repo.scoped_cursor(user) as cur:
            await cur.execute(
                "UPDATE sw.device_binding SET unbind_time=%s WHERE binding_id=%s AND unbind_time IS NULL",
                (data.unbind_time, bid),
            )
            if not cur.rowcount:
                raise HTTPException(409, "绑定不存在或已解除")
        return await changed()

    @router.post("/walkways", status_code=201)
    @router.put("/walkways/{path_id}")
    async def walkway(user: Actor, data: Walkway, path_id: ID | None = None) -> dict[str, int]:
        line = LineString(data.geometry.coordinates)
        if not line.is_valid or not line.length:
            raise HTTPException(422, "步道长度必须大于零")
        async with repo.scoped_cursor(user) as cur:
            if path_id is None:
                await cur.execute(
                    "INSERT INTO sw.walkway(name,geom) VALUES(%s,ST_Transform(ST_GeomFromText(%s,4326),4549)) RETURNING path_id",
                    (data.name, line.wkt),
                )
            else:
                await cur.execute(
                    "UPDATE sw.walkway SET name=%s,geom=ST_Transform(ST_GeomFromText(%s,4326),4549) WHERE path_id=%s RETURNING path_id",
                    (data.name, line.wkt, path_id),
                )
            row = await cur.fetchone()
            if not row:
                raise HTTPException(404, "步道不存在")
        await changed()
        return {"path_id": row["path_id"]}

    return router


def corridors(repo: PostgresPathGuardRepository, changed: Callable[..., Awaitable[dict[str, bool]]]) -> APIRouter:
    router = APIRouter(prefix="/api", tags=["corridors"])

    async def authorize(user: Actor, elder_id: int) -> None:
        if user.role not in ("elder", "family") or "location" not in await repo.get_user_effective_permissions(
            user, elder_id
        ):
            raise HTTPException(403, "仅本人或获定位授权的家属可配置走廊")

    @router.get("/elders/{elder_id}/corridors")
    async def read(user: Actor, elder_id: ID) -> list[dict[str, Any]]:
        await authorize(user, elder_id)
        async with repo.scoped_cursor(user) as cur:
            await cur.execute(
                """SELECT corridor_id,elder_id,route_name,day_type,start_time,end_time,
                ST_Area(geom) AS area_m2,ST_AsGeoJSON(ST_Transform(geom,4326))::json AS geometry
                FROM sw.habit_corridor WHERE elder_id=%s ORDER BY corridor_id""",
                (elder_id,),
            )
            return list(await cur.fetchall())

    @router.post("/elders/{elder_id}/corridors", status_code=201)
    async def create(user: Actor, elder_id: ID, data: Schedule) -> dict[str, Any]:
        await authorize(user, elder_id)
        async with repo.scoped_cursor(user) as cur:
            await cur.execute(
                """INSERT INTO sw.habit_corridor(elder_id,route_name,day_type,start_time,end_time)
              VALUES(%s,%s,%s,%s,%s) RETURNING corridor_id""",
                (elder_id, data.route_name, data.day_type, data.start_time, data.end_time),
            )
            row = await cur.fetchone()
            assert row
            await cur.execute("SELECT sw.fn_rebuild_habit_corridor(%s)", (row["corridor_id"],))
        await changed(True, elder_id)
        return row

    @router.patch("/elders/{elder_id}/corridors/{cid}")
    async def update(user: Actor, elder_id: ID, cid: ID, data: Changes) -> dict[str, bool]:
        await authorize(user, elder_id)
        async with repo.scoped_cursor(user) as cur:
            await cur.execute(
                "SELECT route_name,day_type,start_time,end_time FROM sw.habit_corridor WHERE elder_id=%s AND corridor_id=%s FOR UPDATE",
                (elder_id, cid),
            )
            row = await cur.fetchone()
            if not row:
                raise HTTPException(404, "走廊不存在")
            try:
                values = Schedule.model_validate(row | data.model_dump(exclude_unset=True))
            except ValueError as exc:
                raise HTTPException(422, "走廊参数无效") from exc
            await cur.execute(
                "UPDATE sw.habit_corridor SET route_name=%s,day_type=%s,start_time=%s,end_time=%s WHERE corridor_id=%s",
                (values.route_name, values.day_type, values.start_time, values.end_time, cid),
            )
            await cur.execute("SELECT sw.fn_rebuild_habit_corridor(%s)", (cid,))
        return await changed(True, elder_id)

    @router.delete("/elders/{elder_id}/corridors/{cid}")
    async def remove(user: Actor, elder_id: ID, cid: ID) -> dict[str, bool]:
        await authorize(user, elder_id)
        async with repo.scoped_cursor(user) as cur:
            await cur.execute("DELETE FROM sw.habit_corridor WHERE elder_id=%s AND corridor_id=%s", (elder_id, cid))
            if not cur.rowcount:
                raise HTTPException(404, "走廊不存在")
        return await changed(True, elder_id)

    @router.post("/corridors/{cid}/rebuild")
    async def rebuild(user: Actor, cid: ID) -> dict[str, bool]:
        if user.role not in ("elder", "family"):
            raise HTTPException(403, "无权重算")
        async with repo.scoped_cursor(user) as cur:
            await cur.execute("SELECT elder_id FROM sw.habit_corridor WHERE corridor_id=%s FOR UPDATE", (cid,))
            row = await cur.fetchone()
            if not row:
                raise HTTPException(404, "走廊不可见")
            await cur.execute("SELECT sw.fn_rebuild_habit_corridor(%s)", (cid,))
        return await changed(True, row["elder_id"])

    return router
