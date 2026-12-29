"""仅供独立演示库使用的事务式轨迹回放。"""

from typing import Any

from fastapi import HTTPException
from psycopg.errors import NoDataFound
from psycopg_pool import AsyncConnectionPool


class PostgresReplay:
    """用共享连接池逐事务推进单个老人的回放。"""

    def __init__(self, pool: AsyncConnectionPool, elder_id: int = 1) -> None:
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
