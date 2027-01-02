"""后台模拟手表轨迹回放引擎。

支持按指定倍速回放路网行程，并支持漂移/断联/重连/普通求助/SOS/跌倒/
返回走廊等事件注入；求助或 SOS 触发后切换至动态救援状态机，
不再沿原预置路线前进，而是驱动网格员赶往现场并护送回家或打车送往最近医院。
"""

import asyncio
import logging
from collections.abc import Awaitable, Callable
from contextlib import suppress
from datetime import datetime
from typing import Literal

from fastapi import HTTPException

from app.constants import (
    BEIJING_TZ,
    DEMO_ELDER_ID,
    SIM_DEFAULT_SPEED,
    SIM_INTERVAL_SECONDS,
    SIM_TOTAL_POINTS,
    WORKER_TICK_MAX_MULTIPLIER,
)
from app.repositories.mock_repo import MockPathGuardRepository
from app.schemas import RescueStateOut, SimulationControlRequest, SimulationInjectRequest, SimulationStateOut
from app.services.replay import PostgresReplay
from app.services.rescue import RescueStateMachine
from app.sse import SSEBroadcaster


def _parse_sim_time(raw: object) -> datetime:
    if isinstance(raw, datetime):
        return raw
    if isinstance(raw, str):
        return datetime.fromisoformat(raw.replace("Z", "+00:00"))
    return datetime.now(BEIJING_TZ)


class TrajectorySimulator:
    """路网轨迹与动态救援异步控制器。"""

    def __init__(
        self,
        repo: MockPathGuardRepository | PostgresReplay,
        broadcaster: SSEBroadcaster,
        default_speed: float = SIM_DEFAULT_SPEED,
        can_view_rescue: Callable[[int, int], Awaitable[bool]] | None = None,
        sync_workers_cb: Callable[[int, datetime | None, list[int]], Awaitable[None]] | None = None,
    ) -> None:
        """初始化仿真控制器。"""
        self._repo = repo
        self._broadcaster = broadcaster
        self._speed = default_speed
        self._can_view_rescue = can_view_rescue
        self._sync_workers_cb = sync_workers_cb
        self._status = "idle"
        self._current_index = -1
        self._task: asyncio.Task[None] | None = None
        self._lock = asyncio.Lock()
        self.rescue = RescueStateMachine()

    async def _sync_workers_to_current_time(self) -> None:
        """拖动时间条/单步/重置/切换场景时同步该城区网格员至对应 sim_time 并立即广播。"""
        if self._sync_workers_cb is None:
            return
        state = self.get_state()
        skip = [self.rescue.worker_id] if (self.rescue.active and self.rescue.worker_id is not None) else []
        await self._sync_workers_cb(state.elder_id, state.sim_time, skip)

    @property
    def is_running(self) -> bool:
        """当前仿真或动态救援是否处于主动播放推进中。"""
        return self._status == "running"

    @property
    def speed(self) -> float:
        """返回当前配置的回放倍速。"""
        return self._speed

    @property
    def total(self) -> int:
        if isinstance(self._repo, PostgresReplay):
            return int(self._repo.snapshot.get("total_points", SIM_TOTAL_POINTS))
        return len(self._repo.trajectory)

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
        self.rescue.reset()
        if isinstance(self._repo, PostgresReplay):
            await self._repo.move(-1, rebuild=True)
        else:
            self._repo.reset_runtime_state()
        self._current_index = -1

    def get_state(self) -> SimulationStateOut:
        """返回当前仿真状态快照（含实时救援进度）。"""
        rescue_out = self.rescue.to_schema()
        if isinstance(self._repo, PostgresReplay):
            return SimulationStateOut.model_validate(
                {
                    **self._repo.snapshot,
                    "total_points": self.total,
                    "current_index": max(0, self._current_index),
                    "status": self._status,
                    "speed": self._speed,
                    "rescue": rescue_out,
                }
            )
        snap = self._repo.get_simulation_snapshot(
            status=self._status,
            speed=self._speed,
            current_index=self._current_index,
        )
        snap["rescue"] = rescue_out
        return SimulationStateOut.model_validate(snap)

    async def _broadcast_tick(self, alert_id: int | None = None, task_id: int | None = None) -> None:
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
        state = self.get_state()
        base_snap = state.model_dump(
            mode="json",
            include={"elder_id", "scenario", "speed", "current_index", "total_points", "status", "sim_time"},
        )
        base_snap["rescue"] = RescueStateOut().model_dump(mode="json")
        full_snap = {**base_snap, "rescue": state.rescue.model_dump(mode="json")}

        async def _for_user(uid: int) -> dict[str, object]:
            allowed = await self._is_rescue_visible(uid, state.elder_id)
            return {"user_id": uid, "simulation": full_snap if allowed else base_snap}

        await self._broadcaster.publish_per_user(event, _for_user)

    async def _is_rescue_visible(self, user_id: int, elder_id: int) -> bool:
        if self._can_view_rescue is not None:
            return await self._can_view_rescue(user_id, elder_id)
        if isinstance(self._repo, MockPathGuardRepository):
            user = self._repo._user_map.get(user_id)
            if user is None:
                return False
            return self._repo._can_view_elder_latest(user, elder_id)
        return False

    def public_progress(self, *, include_rescue: bool = False) -> dict[str, object]:
        fields = {"elder_id", "scenario", "speed", "current_index", "total_points", "status", "sim_time"}
        if include_rescue:
            fields.add("rescue")
        return self.get_state().model_dump(mode="json", include=fields)

    async def progress_for_user(self, user_id: int) -> dict[str, object]:
        state = self.get_state()
        allowed = await self._is_rescue_visible(user_id, state.elder_id)
        snap = state.model_dump(
            mode="json",
            include={"elder_id", "scenario", "speed", "current_index", "total_points", "status", "sim_time"},
        )
        snap["rescue"] = state.rescue.model_dump(mode="json") if allowed else RescueStateOut().model_dump(mode="json")
        return snap

    async def _tick_ambient_workers(self) -> None:
        """环境网格员位置由 main.py 的 1 Hz 后台调度器统一推进，避免高倍速回放时跳变。"""
        return

    async def _ingest_index(self, idx: int) -> None:
        await self._tick_ambient_workers()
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

    async def _advance_rescue_step(self, step_seconds: float | None = None) -> bool:
        """推进一次救援状态机；若仍在进行中返回 True，若已抵达终点返回 False。"""
        dt = float(SIM_INTERVAL_SECONDS) if step_seconds is None else max(1.0, step_seconds)
        await self._tick_ambient_workers()
        now_sim = _parse_sim_time(
            self._repo.snapshot.get("sim_time")
            if isinstance(self._repo, PostgresReplay)
            else self._repo.get_simulation_snapshot(self._status, self._speed, self._current_index).get("sim_time")
        )
        elder_xy, worker_xy, _changed = self.rescue.advance(dt, now_sim)
        new_ts: datetime | None = None
        if isinstance(self._repo, PostgresReplay):
            target_elder_xy = elder_xy if elder_xy is not None else self.rescue.elder_xy
            if target_elder_xy is not None:
                raw_ts = await self._repo.set_elder_pos(target_elder_xy[0], target_elder_xy[1], dt)
                if raw_ts is not None:
                    new_ts = _parse_sim_time(raw_ts)
            if self.rescue.worker_id is not None and worker_xy is not None:
                await self._repo.set_worker_pos(self.rescue.worker_id, worker_xy[0], worker_xy[1])
        else:
            target_elder_xy = elder_xy if elder_xy is not None else self.rescue.elder_xy
            new_ts = self._repo.set_elder_and_worker_pos(
                target_elder_xy, self.rescue.worker_id, worker_xy, dt
            )
        if self.rescue.completed_at is not None and new_ts is not None:
            self.rescue.completed_at = new_ts
        await self._broadcast_tick()
        return self.rescue.moving

    async def _start_rescue_locked(
        self,
        assist_type: Literal["normal", "sos"],
        preferred_worker_id: int | None = None,
    ) -> bool:
        ctx = (
            await self._repo.fetch_rescue_context(assist_type, preferred_worker_id)
            if isinstance(self._repo, PostgresReplay)
            else self._repo.fetch_rescue_context(assist_type, preferred_worker_id)
        )
        if ctx is None:
            return False
        self.rescue.start(
            assist_type=assist_type,
            elder_xy=ctx["elder_xy"],
            worker_id=ctx["worker_id"],
            worker_name=ctx["worker_name"],
            worker_xy=ctx["worker_xy"],
            destination_type=ctx["destination_type"],
            destination_name=ctx["destination_name"],
            destination_xy=ctx["destination_xy"],
            approach_route=ctx.get("approach_route"),
            transport_route=ctx.get("transport_route"),
        )
        return True

    async def stop_rescue(self) -> None:
        """确认平安后终止进行中的动态救援并清空救援状态。"""
        async with self._lock:
            if not self.rescue.active:
                return
            await self._stop_task()
            self.rescue.reset()
            await self._broadcast_status()

    async def start_rescue(
        self,
        assist_type: Literal["normal", "sos"],
        *,
        preferred_worker_id: int | None = None,
        auto_run: bool = True,
    ) -> SimulationStateOut:
        """外部入口：触发或切换至指定救援流程（护送回家 / 打车送医）。"""
        async with self._lock:
            started = await self._start_rescue_locked(assist_type, preferred_worker_id)
            if started and auto_run:
                await self._stop_task()
                self._status = "running"
                await self._broadcast_status()
                self._task = asyncio.create_task(self._run_loop())
            elif started:
                await self._broadcast_status()
            return self.get_state()

    async def _run_loop(self) -> None:
        try:
            while self._status == "running":
                if self._repo.disconnected and not self.rescue.overrides_route:
                    await asyncio.sleep(0.25)
                    continue
                if not self.rescue.overrides_route and self._current_index + 1 >= self.total:
                    self._status = "finished"
                    await self._broadcast_status()
                    break
                if self.rescue.overrides_route:
                    # 救援阶段固定 1 Hz 推进并限制最大时间加速比为 3×，避免高倍速（30×/60×）下出现狂飙/瞬移
                    await asyncio.sleep(1.0)
                    rescue_step_s = 1.0 * min(max(1.0, self._speed), WORKER_TICK_MAX_MULTIPLIER)
                    async with self._lock:
                        if self._status != "running":
                            break
                        still_moving = await self._advance_rescue_step(rescue_step_s)
                        if not still_moving:
                            self._status = "paused"
                            await self._broadcast_status()
                            break
                    continue
                sleep_s = max(0.05, SIM_INTERVAL_SECONDS / max(0.5, self._speed))
                await asyncio.sleep(sleep_s)
                async with self._lock:
                    if self._status != "running":
                        break
                    if self.rescue.overrides_route:
                        continue
                    if not self._repo.disconnected:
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
        """执行仿真控制命令：start/pause/resume/reset/step/seek/scene。"""
        async with self._lock:
            if self._repo.disconnected and not self.rescue.overrides_route and req.action in ("step", "start", "resume"):
                raise HTTPException(status_code=409, detail="手表已离线，请先恢复连接")
            if req.speed is not None:
                self._speed = req.speed

            if req.action == "scene":
                if not isinstance(self._repo, PostgresReplay):
                    raise HTTPException(422, "此模式不支持所选场景")
                await self._stop_task()
                self.rescue.reset()
                self._current_index = await self._repo.select_scene(req.elder_id, req.scenario)
                self._status = "paused"
                await self._sync_workers_to_current_time()
                await self._broadcast_status()
                return self.get_state()

            if req.action == "reset":
                await self._stop_task()
                await self._reset()
                self._status = "idle"
                await self._sync_workers_to_current_time()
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
                if self.rescue.moving:
                    self._status = "running"
                    await self._broadcast_status()
                    self._task = asyncio.create_task(self._run_loop())
                    return self.get_state()
                if self._current_index >= self.total - 1 or self.rescue.overrides_route:
                    await self._reset()
                self._status = "running"
                if self._current_index < 0:
                    await self._ingest_index(0)
                await self._broadcast_status()
                self._task = asyncio.create_task(self._run_loop())
                return self.get_state()

            if req.action == "resume":
                if self._status == "paused":
                    if self.rescue.overrides_route and not self.rescue.moving:
                        return self.get_state()
                    self._status = "running"
                    await self._broadcast_status()
                    self._task = asyncio.create_task(self._run_loop())
                return self.get_state()

            if req.action == "step":
                await self._stop_task()
                if self.rescue.overrides_route:
                    if self.rescue.moving:
                        await self._advance_rescue_step()
                    self._status = "paused"
                    await self._broadcast_status()
                    return self.get_state()
                next_idx = min(self.total - 1, self._current_index + 1)
                if next_idx > self._current_index:
                    await self._ingest_index(next_idx)
                self._status = "finished" if next_idx >= self.total - 1 else "paused"
                await self._sync_workers_to_current_time()
                await self._broadcast_status()
                return self.get_state()

            if req.action == "seek":
                target = 0 if req.index is None else max(0, min(self.total - 1, req.index))
                await self._stop_task()
                self.rescue.reset()
                if isinstance(self._repo, PostgresReplay):
                    self._current_index = await self._repo.move(target, rebuild=True)
                    self._status = "finished" if target == self.total - 1 else "paused"
                    await self._sync_workers_to_current_time()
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
                await self._sync_workers_to_current_time()
                await self._broadcast_tick(last_alert_id, last_task_id)
                await self._broadcast_status()
                return self.get_state()

        return self.get_state()

    async def inject(self, req: SimulationInjectRequest, expected_elder: int | None = None) -> tuple[str, SimulationStateOut]:
        """注入指定异常或求助事件。"""
        async with self._lock:
            if isinstance(self._repo, PostgresReplay):
                if expected_elder is not None and expected_elder != self.get_state().elder_id:
                    raise HTTPException(409, "回放对象已切换，请刷新")
                if req.type == "assist":
                    if self._current_index < 0:
                        self._current_index = await self._repo.move(0)
                    await self._repo.trigger_assist()
                    started = await self._start_rescue_locked("normal")
                    if started:
                        await self._stop_task()
                        self._status = "running"
                        self._task = asyncio.create_task(self._run_loop())
                    elif self._status == "idle":
                        self._status = "paused"
                    await self._broadcast_tick()
                    return "已发起普通求助，网格员骑电动车赶往汇合后护送回家", self.get_state()

                if req.type in ("sos", "fall"):
                    if self._repo.disconnected:
                        self._current_index = await self._repo.move(None, event="reconnect")
                    self._current_index = await self._repo.move(None, event=req.type)
                    started = await self._start_rescue_locked("sos")
                    if started:
                        await self._stop_task()
                        self._status = "running"
                        self._task = asyncio.create_task(self._run_loop())
                    elif self._status == "idle":
                        self._status = "paused"
                    await self._broadcast_tick()
                    dest = self.rescue.destination_name or "最近医院"
                    label = "SOS 求助" if req.type == "sos" else "跌倒告警"
                    return f"{label}已触发，网格员骑电动车赶往汇合后打车送往{dest}", self.get_state()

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
                    "return_corridor": "连续 3 点回到走廊，一级偏离已解除",
                }
                return messages[req.type], self.get_state()

            # Mock 模式
            if req.type == "assist":
                if self._current_index < 0:
                    await self._ingest_index(0)
                info = await self._repo.trigger_assist_alert(DEMO_ELDER_ID)
                started = await self._start_rescue_locked("normal")
                if started:
                    await self._stop_task()
                    self._status = "running"
                    self._task = asyncio.create_task(self._run_loop())
                await self._broadcast_tick(info.get("alert_id"), info.get("task_id"))
                return "已发起普通求助，网格员骑电动车赶往汇合后护送回家", self.get_state()

            if req.type == "drift":
                if self._current_index < 0:
                    await self._ingest_index(0)
                outcome = await self._repo.inject_drift_burst()
                await self._broadcast_tick(outcome.alert_changed_id, outcome.task_changed_id)
                return "已注入单点 GPS 漂移跳变并回落", self.get_state()

            if req.type == "disconnect":
                if self._repo.disconnected:
                    raise HTTPException(status_code=409, detail="手表已离线，请先恢复连接")
                await self._repo.set_disconnected(True)
                await self._broadcast_status()
                return "已模拟手表断联（超过 2 分钟无上报）", self.get_state()

            if req.type == "reconnect":
                if not self._repo.disconnected:
                    raise HTTPException(status_code=409, detail="手表已在线")
                await self._repo.set_disconnected(False)
                await self._broadcast_status()
                return "已恢复手表连接", self.get_state()

            if req.type in ("sos", "fall"):
                if self._current_index < 0:
                    await self._ingest_index(0)
                alert = await self._repo.trigger_device_event(
                    user=None,
                    elder_id=DEMO_ELDER_ID,
                    event_type=req.type,
                )
                started = await self._start_rescue_locked("sos")
                if started:
                    await self._stop_task()
                    self._status = "running"
                    self._task = asyncio.create_task(self._run_loop())
                await self._broadcast_tick(alert.alert_id, alert.task_id)
                dest = self.rescue.destination_name or "最近医院"
                label = "SOS 求助" if req.type == "sos" else "跌倒告警"
                return f"{label}已触发，网格员骑电动车赶往汇合后打车送往{dest}", self.get_state()

            if req.type == "return_corridor":
                outcomes = await self._repo.inject_return_corridor()
                alert_id = next((o.alert_changed_id for o in reversed(outcomes) if o.alert_changed_id), None)
                await self._broadcast_tick(alert_id, None)
                return "已连续写入 3 个走廊内有效点，一级偏离已解除", self.get_state()

        return "未处理的事件类型", self.get_state()

    async def shutdown(self) -> None:
        """应用关闭时停止后台回放任务。"""
        await self._stop_task()
