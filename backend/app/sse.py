"""SSE 事件广播器（按订阅者身份实时过滤权限）。"""

import asyncio
import json
import logging
from dataclasses import dataclass, field
from typing import Any

logger = logging.getLogger(__name__)


@dataclass
class _Subscriber:
    """单个 SSE 订阅连接。"""

    user_id: int
    queue: asyncio.Queue[tuple[str, dict[str, Any]]] = field(default_factory=lambda: asyncio.Queue(maxsize=100))


class SSEBroadcaster:
    """管理 SSE 连接并按用户权限分发事件。"""

    def __init__(self) -> None:
        """初始化广播器。"""
        self._subscribers: list[_Subscriber] = []
        self._lock = asyncio.Lock()

    @property
    def has_subscribers(self) -> bool:
        """当前是否存在活跃 SSE 订阅连接。"""
        return bool(self._subscribers)

    async def subscriber_user_ids(self) -> set[int]:
        """返回当前所有已订阅连接去重后的 user_id 集合。"""
        async with self._lock:
            return {sub.user_id for sub in self._subscribers}

    async def subscribe(self, user_id: int) -> _Subscriber:
        """注册新的 SSE 订阅者。"""
        sub = _Subscriber(user_id=user_id)
        async with self._lock:
            self._subscribers.append(sub)
        return sub

    async def unsubscribe(self, sub: _Subscriber) -> None:
        """注销 SSE 订阅者。"""
        async with self._lock:
            if sub in self._subscribers:
                self._subscribers.remove(sub)

    async def publish_per_user(
        self,
        event_name: str,
        payload_builder: Any,
    ) -> None:
        """针对每个订阅者构建权限过滤后的载荷并推送。

        Args:
            event_name: SSE 事件名（tick/alert/task/status）。
            payload_builder: 接收 user_id 返回 dict | None 的协程或函数；返回 None 则不向该用户发送。
        """
        async with self._lock:
            subs = list(self._subscribers)
        payload_cache: dict[int, dict[str, Any] | None] = {}
        for sub in subs:
            if sub.user_id in payload_cache:
                payload = payload_cache[sub.user_id]
            else:
                try:
                    built = payload_builder(sub.user_id)
                    if asyncio.iscoroutine(built):
                        built = await built
                except Exception:
                    logger.exception("SSE 载荷构建失败: event=%s user_id=%s", event_name, sub.user_id)
                    payload_cache[sub.user_id] = None
                    continue
                payload = built
                payload_cache[sub.user_id] = payload
            if payload is None:
                continue
            try:
                sub.queue.put_nowait((event_name, payload))
            except asyncio.QueueFull:
                try:
                    sub.queue.get_nowait()
                    sub.queue.put_nowait((event_name, payload))
                except (asyncio.QueueEmpty, asyncio.QueueFull):
                    pass

    @staticmethod
    def format_sse(event_name: str, data: dict[str, Any]) -> str:
        """格式化标准 SSE 文本帧。"""
        body = json.dumps(data, ensure_ascii=False, default=str)
        return f"event: {event_name}\ndata: {body}\n\n"
