"""后台模拟手表轨迹回放引擎。

支持按指定倍速回放第 5.2 节的 181 点轨迹（默认 30 倍速，10 秒间隔下
约 0.33 秒推送一点，1 分钟演完半小时），并支持漂移/断联/重连/SOS/跌倒/
返回走廊等异常事件注入，通过 SSE 实时向不同角色广播权限过滤后的载荷。
"""

import asyncio
import logging
from contextlib import suppress

from fastapi import HTTPException

from app.constants import DEMO_ELDER_ID, SIM_DEFAULT_SPEED, SIM_INTERVAL_SECONDS, SIM_TOTAL_POINTS
from app.repositories.mock_repo import MockPathGuardRepository
from app.schemas import SimulationControlRequest, SimulationInjectRequest, SimulationStateOut
from app.services.replay import PostgresReplay
from app.sse import SSEBroadcaster


class TrajectorySimulator:
    """181 点轨迹异步回放控制器。"""

    def __init__(
        self,
        repo: MockPathGuardRepository | PostgresReplay,
        broadcaster: SSEBroadcaster,
        default_speed: float = SIM_DEFAULT_SPEED,
    ) -> None:
        """初始化仿真控制器。"""
        self._repo = repo
        self._broadcaster = broadcaster
        self._speed = default_speed
        self._status = "idle"
        self._current_index = -1
        self._task: asyncio.Task[None] | None = None
        self._lock = asyncio.Lock()

    @property
    def total(self) -> int:
        if isinstance(self._repo, PostgresReplay):
            return int(self._repo.snapshot["total_points"])
        return SIM_TOTAL_POINTS

    async def initialize(self) -> None:
        if isinstance(self._repo, PostgresReplay):
            self._current_index = await self._repo.move(None)
            self._status = (
                "finished"
                if self._current_index == self.total - 1
                else "paused"
                if self._current_index >= 0
                else "idle"
            )

    async def refresh_geometry(self) -> None:
        async with self._lock:
            if isinstance(self._repo, PostgresReplay):
                self._current_index = await self._repo.move(None)

    async def _reset(self) -> None:
        if isinstance(self._repo, PostgresReplay):
            await self._repo.move(-1, rebuild=True)
        else:
            self._repo.reset_runtime_state()
        self._current_index = -1

    def get_state(self) -> SimulationStateOut:
        """返回当前仿真状态快照。"""
        if isinstance(self._repo, PostgresReplay):
            return SimulationStateOut.model_validate(
                {
                    **self._repo.snapshot,
                    "total_points": self.total,
                    "current_index": max(0, self._current_index),
                    "status": self._status,
                    "speed": self._speed,
                }
            )
        snap = self._repo.get_simulation_snapshot(
            status=self._status,
            speed=self._speed,
            current_index=self._current_index,
        )
        return SimulationStateOut.model_validate(snap)

    async def _broadcast_tick(self, alert_id: int | None = None, task_id: int | None = None) -> None:
        # SSE 只发送进度，敏感字段由客户端通过带身份的 REST 请求获取。
        await self._broadcast_status("tick")
        if isinstance(self._repo, MockPathGuardRepository):
            repo = self._repo
            if alert_id is not None:
                await self._broadcaster.publish_per_user(
                    "alert", lambda uid: repo.build_sse_alert_payload(uid, alert_id)
                )
            if task_id is not None:
                await self._broadcaster.publish_per_user("task", lambda uid: repo.build_sse_task_payload(uid, task_id))

    async def _broadcast_status(self, event: str = "status") -> None:
        snap = self.public_progress()
        await self._broadcaster.publish_per_user(event, lambda uid: {"user_id": uid, "simulation": snap})

    def public_progress(self) -> dict[str, object]:
        return self.get_state().model_dump(
            mode="json", include={"elder_id", "scenario", "speed", "current_index", "total_points", "status", "sim_time"}
        )

    async def _ingest_index(self, idx: int) -> None:
        if isinstance(self._repo, PostgresReplay):
            self._current_index = await self._repo.move(idx)
            await self._broadcast_tick()
            return
        pt = self._repo.trajectory[idx]
        outcome = await self._repo.ingest_location(
            point=pt.point,
            recorded_at=pt.recorded_at,
            battery=pt.battery,
            is_demo_index=idx,
        )
        self._current_index = idx
        await self._broadcast_tick(outcome.alert_changed_id, outcome.task_changed_id)

    async def _run_loop(self) -> None:
        try:
            while self._status == "running":
                if self._repo.disconnected:
                    await asyncio.sleep(0.25)
                    continue
                next_idx = self._current_index + 1
                if next_idx >= self.total:
                    self._status = "finished"
                    await self._broadcast_status()
                    break
                sleep_s = max(0.05, SIM_INTERVAL_SECONDS / max(0.5, self._speed))
                await asyncio.sleep(sleep_s)
                async with self._lock:
                    if self._status == "running" and not self._repo.disconnected:
                        await self._ingest_index(self._current_index + 1)
        except asyncio.CancelledError:
            pass
        except Exception:
            logging.getLogger(__name__).exception("轨迹回放中断")
            self._status = "paused"
            await self._broadcast_status()

    async def _stop_task(self) -> None:
        if self._task is not None and not self._task.done():
            self._task.cancel()
            with suppress(asyncio.CancelledError):
                await self._task
        self._task = None
        if self._status == "running":
            self._status = "paused"

    async def control(self, req: SimulationControlRequest) -> SimulationStateOut:
        """执行仿真控制命令：start/pause/resume/reset/step/seek。"""
        async with self._lock:
            if self._repo.disconnected and req.action in ("step", "start", "resume"):
                raise HTTPException(status_code=409, detail="手表已离线，请先恢复连接")
            if req.speed is not None:
                self._speed = req.speed

            if req.action == "scene":
                if not isinstance(self._repo, PostgresReplay) or (req.elder_id == 1 and req.scenario):
                    raise HTTPException(422, "此模式不支持所选场景")
                await self._stop_task()
                self._current_index = await self._repo.select_scene(req.elder_id, req.scenario)
                self._status = "paused"
                await self._broadcast_status()
                return self.get_state()

            if req.action == "reset":
                await self._stop_task()
                await self._reset()
                self._status = "idle"
                await self._broadcast_status()
                return self.get_state()

            if req.action == "pause":
                if self._status == "running":
                    self._status = "paused"
                    await self._stop_task()
                    await self._broadcast_status()
                return self.get_state()

            if req.action == "start":
                await self._stop_task()
                if self._current_index >= self.total - 1:
                    await self._reset()
                self._status = "running"
                if self._current_index < 0:
                    await self._ingest_index(0)
                await self._broadcast_status()
                self._task = asyncio.create_task(self._run_loop())
                return self.get_state()

            if req.action == "resume":
                if self._status == "paused":
                    self._status = "running"
                    await self._broadcast_status()
                    self._task = asyncio.create_task(self._run_loop())
                return self.get_state()

            if req.action == "step":
                await self._stop_task()
                next_idx = min(self.total - 1, self._current_index + 1)
                if next_idx > self._current_index:
                    await self._ingest_index(next_idx)
                self._status = "finished" if next_idx >= self.total - 1 else "paused"
                await self._broadcast_status()
                return self.get_state()

            if req.action == "seek":
                target = 0 if req.index is None else max(0, min(self.total - 1, req.index))
                await self._stop_task()
                if isinstance(self._repo, PostgresReplay):
                    self._current_index = await self._repo.move(target, rebuild=True)
                    self._status = "finished" if target == self.total - 1 else "paused"
                    await self._broadcast_status()
                    return self.get_state()
                await self._reset()
                last_alert_id: int | None = None
                last_task_id: int | None = None
                for idx in range(target + 1):
                    pt = self._repo.trajectory[idx]
                    outcome = await self._repo.ingest_location(
                        point=pt.point,
                        recorded_at=pt.recorded_at,
                        battery=pt.battery,
                        is_demo_index=idx,
                    )
                    self._current_index = idx
                    if outcome.alert_changed_id is not None:
                        last_alert_id = outcome.alert_changed_id
                    if outcome.task_changed_id is not None:
                        last_task_id = outcome.task_changed_id
                self._status = "finished" if target >= self.total - 1 else "paused"
                await self._broadcast_tick(last_alert_id, last_task_id)
                await self._broadcast_status()
                return self.get_state()

        return self.get_state()

    async def inject(self, req: SimulationInjectRequest, expected_elder: int | None = None) -> tuple[str, SimulationStateOut]:
        """注入指定异常或演示事件。"""
        async with self._lock:
            if isinstance(self._repo, PostgresReplay):
                if expected_elder is not None and expected_elder != self.get_state().elder_id:
                    raise HTTPException(409, "回放对象已切换，请刷新")
                if self._repo.disconnected != (req.type == "reconnect"):
                    raise HTTPException(
                        status_code=409, detail="请先恢复手表连接" if self._repo.disconnected else "手表已在线"
                    )
                self._current_index = await self._repo.move(None, event=req.type)
                if self._status == "idle":
                    self._status = "paused"
                await self._broadcast_tick()
                messages = {
                    "disconnect": "已模拟 130 秒断联，停止上报",
                    "reconnect": "手表恢复上报，重新累计定位窗口",
                    "drift": "跳点已复核为漂移，位置已回落",
                    "return_corridor": "连续 3 点回到走廊，仅一级偏离自动解除",
                    "sos": "SOS 已写入，触发三级告警",
                    "fall": "跌倒已写入，触发三级告警",
                }
                return messages[req.type], self.get_state()
            if req.type == "drift":
                outcome = await self._repo.inject_drift_burst()
                await self._broadcast_tick(outcome.alert_changed_id, outcome.task_changed_id)
                return "已注入单点 GPS 漂移跳变并回落（标记为 drift，不触发告警）", self.get_state()

            if req.type == "disconnect":
                await self._repo.set_disconnected(True)
                await self._broadcast_status()
                return "已模拟手表断联（超过 2 分钟无上报，停止累计滞留）", self.get_state()

            if req.type == "reconnect":
                await self._repo.set_disconnected(False)
                await self._broadcast_status()
                return "已恢复手表连接，重新开始累计新段", self.get_state()

            if req.type in ("sos", "fall"):
                alert = await self._repo.trigger_device_event(
                    user=None,
                    elder_id=DEMO_ELDER_ID,
                    event_type=req.type,
                )
                await self._broadcast_tick(alert.alert_id, alert.task_id)
                label = "SOS 求助" if req.type == "sos" else "跌倒"
                return f"已注入{label}事件，已升级为三级告警", self.get_state()

            if req.type == "return_corridor":
                outcomes = await self._repo.inject_return_corridor()
                alert_id = next((o.alert_changed_id for o in reversed(outcomes) if o.alert_changed_id), None)
                await self._broadcast_tick(alert_id, None)
                return "已连续写入 3 个走廊内有效点（一级告警将自动关闭）", self.get_state()

        return "未处理的事件类型", self.get_state()

    async def shutdown(self) -> None:
        """应用关闭时停止后台回放任务。"""
        await self._stop_task()
