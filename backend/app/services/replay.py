"""仅供独立演示库使用的事务式轨迹回放。"""

from typing import Any

import psycopg


class PostgresReplay:
    def __init__(self, url: str) -> None:
        self.url = url
        self.snapshot: dict[str, Any] = {}

    @property
    def disconnected(self) -> bool:
        return bool(self.snapshot.get("offline"))

    async def move(self, index: int | None, *, rebuild: bool = False, event: str | None = None) -> int:
        async with await psycopg.AsyncConnection.connect(self.url) as conn:
            cur = await conn.execute("SELECT sw.demo_replay(%s::integer, %s, %s::text)", (index, rebuild, event))
            row = await cur.fetchone()
            if row is None:
                raise RuntimeError("演示数据库未返回回放进度")
            snapshot = row[0]
        # 事务提交成功后再发布状态。
        self.snapshot = snapshot
        return int(self.snapshot["current_index"])
