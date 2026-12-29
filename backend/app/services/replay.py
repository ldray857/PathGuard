"""仅供独立演示库使用的事务式轨迹回放。"""

from typing import Any

import psycopg


class PostgresReplay:
    def __init__(self, url: str, elder_id: int = 1) -> None:
        self.url = url
        self.elder_id = elder_id
        self.snapshot: dict[str, Any] = {}

    @property
    def disconnected(self) -> bool:
        return bool(self.snapshot.get("offline"))

    async def move(self, index: int | None, *, rebuild: bool = False, event: str | None = None) -> int:
        async with await psycopg.AsyncConnection.connect(self.url) as conn:
            cur = await conn.execute("SELECT sw.demo_replay(%s::integer, %s, %s::text,%s::int)", (index, rebuild, event,self.elder_id))
            row = await cur.fetchone()
            if row is None:
                raise RuntimeError("演示数据库未返回回放进度")
            snapshot = row[0]
        # 事务提交成功后再发布状态。
        self.snapshot = snapshot
        return int(self.snapshot["current_index"])

    async def select_scene(self, person: int, mode: int) -> int:
        if person != self.elder_id:
            raise ValueError("回放对象不一致")
        async with await psycopg.AsyncConnection.connect(self.url) as conn:
            cur = await conn.execute("SELECT sw.switch_walk(%s::int,%s::int)", (person, mode))
            row = await cur.fetchone()
            if row is None:
                raise RuntimeError("未找到演示路线")
        self.snapshot = row[0]
        return int(self.snapshot["current_index"])
