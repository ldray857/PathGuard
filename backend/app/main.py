"""知归 PathGuard FastAPI 主应用入口。"""

import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress
from datetime import datetime
from typing import Annotated, Any, Literal

import psycopg
from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse

from app.auth import resolve_current_user, resolve_stream_user, session_active
from app.auth import router as auth_router
from app.config import get_settings
from app.constants import DEMO_ELDER_ID, SIM_TOTAL_POINTS, WORKER_TICK_MAX_MULTIPLIER
from app.ingest import ingestion, monitor
from app.operations import operations
from app.repositories.base import PathGuardRepository
from app.repositories.mock_repo import MockPathGuardRepository
from app.repositories.postgres_repo import PostgresPathGuardRepository
from app.schemas import (
    AccessScope,
    ActionMessageResponse,
    AdminElderOverviewOut,
    AlertHistoryOut,
    AlertOut,
    AssistTaskOut,
    CareAccessGrantCreate,
    CareAccessOut,
    ConcurrentAcceptDemoResponse,
    DemoAllControlRequest,
    DemoUserOut,
    DemoWalkerSummaryOut,
    ElderOverviewOut,
    ElderSettingsUpdate,
    ElderSummaryOut,
    FamiliarPlaceCreate,
    FamiliarPlaceOut,
    GeoJSONFeatureCollection,
    HealthEventOut,
    HealthResponse,
    MapLayersResponse,
    MeResponse,
    NearbyWorkersResponse,
    NearestHospitalsResponse,
    RescueStateOut,
    SimulationControlRequest,
    SimulationInjectRequest,
    SimulationStateOut,
    TaskFeedbackRequest,
    TracksResponse,
    WorkerDutyStateOut,
)
from app.services.replay import PostgresReplay
from app.services.simulator import TrajectorySimulator
from app.sse import SSEBroadcaster


class AppContainer:
    """运行期依赖容器。"""

    def __init__(self) -> None:
        """根据配置初始化 Mock 或 PostGIS 仓储与广播器。"""
        self.settings = get_settings()
        self.broadcaster = SSEBroadcaster()
        self.mock_repo: MockPathGuardRepository | None = None
        self.simulators: dict[int, TrajectorySimulator] = {}
        if self.settings.data_mode == "postgres":
            postgres = PostgresPathGuardRepository(self.settings.database_url, demo_replay=self.settings.demo_replay)
            self.repo: PathGuardRepository = postgres
            if self.settings.demo_replay:
                for person in range(2, 6):
                    self.simulators[person] = TrajectorySimulator(
                        PostgresReplay(postgres.pool, person),
                        self.broadcaster,
                        self.settings.simulation_default_speed,
                        can_view_rescue=self._can_view_rescue,
                        sync_workers_cb=self.sync_workers_for_elder,
                    )
        else:
            mock_repo = MockPathGuardRepository()
            self.mock_repo = mock_repo
            self.repo = mock_repo
            self.simulators[DEMO_ELDER_ID] = TrajectorySimulator(
                repo=mock_repo,
                broadcaster=self.broadcaster,
                default_speed=self.settings.simulation_default_speed,
                can_view_rescue=self._can_view_rescue,
                sync_workers_cb=self.sync_workers_for_elder,
            )

    async def publish_workers_for_elders(self, target_elders: set[int]) -> None:
        """按订阅者权限立即推送指定老人的周边网格员最新位置（SSE event: workers）。"""
        if not target_elders or not self.broadcaster.has_subscribers:
            return
        sub_uids = await self.broadcaster.subscriber_user_ids()
        user_elder_map: dict[int, dict[int, dict[str, Any]]] = {}
        for uid in sub_uids:
            if isinstance(self.repo, PostgresPathGuardRepository):
                user = await self.repo.lookup_user(uid)
            elif isinstance(self.repo, MockPathGuardRepository):
                user = self.repo._user_map.get(uid)
            else:
                continue
            if user is None or user.role == "admin":
                continue
            try:
                elders = await self.repo.list_elders(user)
            except HTTPException:
                continue
            for elder in elders:
                if elder.elder_id not in target_elders:
                    continue
                sim = self.simulators.get(elder.elder_id)
                assigned_id = (
                    sim.rescue.worker_id if (sim is not None and sim.rescue.active) else None
                )
                try:
                    resp = await self.repo.get_nearby_workers(
                        user, elder.elder_id, force=False, assigned_worker_id=assigned_id
                    )
                except HTTPException:
                    continue
                user_elder_map.setdefault(uid, {})[elder.elder_id] = {
                    "elder_id": elder.elder_id,
                    "computed_at": resp.computed_at.isoformat(),
                    "refresh_interval_seconds": resp.refresh_interval_seconds,
                    "workers": [w.model_dump(mode="json") for w in resp.workers],
                }
        if not user_elder_map:
            return
        snapshot_map = user_elder_map
        elder_ids = sorted({eid for by_eid in snapshot_map.values() for eid in by_eid})
        for eid in elder_ids:
            def _make_builder(
                target_eid: int,
                data: dict[int, dict[int, dict[str, Any]]] = snapshot_map,
            ) -> Any:
                def _builder(sub_uid: int) -> dict[str, Any] | None:
                    return data.get(sub_uid, {}).get(target_eid)
                return _builder
            await self.broadcaster.publish_per_user("workers", _make_builder(eid))

    async def sync_workers_for_elder(
        self, elder_id: int, sim_time: datetime | None, skip_user_ids: list[int]
    ) -> None:
        """拖动时间条/单步/重置/切换场景时确定性同步网格员位置并立即推送 SSE workers。"""
        if isinstance(self.repo, PostgresPathGuardRepository):
            if not self.settings.demo_replay:
                return
            await self.repo.sync_demo_workers_to_time(elder_id, sim_time, skip_user_ids)
            self.repo.invalidate_nearby_cache(elder_id)
        elif isinstance(self.repo, MockPathGuardRepository):
            self.repo.sync_workers_to_time(sim_time, skip_user_ids)
            self.repo.invalidate_nearby_cache(elder_id)
        else:
            return
        await self.publish_workers_for_elders({elder_id})

    async def _can_view_rescue(self, user_id: int, elder_id: int) -> bool:
        if isinstance(self.repo, PostgresPathGuardRepository):
            user = await self.repo.lookup_user(user_id)
            if user is None:
                return False
            if user.role in ("elder", "family"):
                scopes = await self.repo.get_user_effective_permissions(user, elder_id)
                return "location" in scopes
            if user.role == "worker":
                scopes = await self.repo.get_user_effective_permissions(user, elder_id)
                return "view_assigned_latest_location" in scopes
            return False
        assert isinstance(self.repo, MockPathGuardRepository)
        user = self.repo._user_map.get(user_id)
        if user is None:
            return False
        return self.repo._can_view_elder_latest(user, elder_id)

    @property
    def simulator(self) -> TrajectorySimulator | None:
        return self.simulators.get(DEMO_ELDER_ID)

    def for_elder(self, elder_id: int) -> TrajectorySimulator:
        if elder_id not in self.simulators:
            raise HTTPException(404, "该老人没有回放实例")
        return self.simulators[elder_id]


def create_app() -> FastAPI:
    """创建并配置 FastAPI 应用实例。"""
    container = AppContainer()

    async def run_worker_ticker() -> None:
        """仅在播放运行中每秒（1 Hz）平滑推进对应城区在岗网格员陆地道路位置，并按权限推送 SSE workers 事件。"""
        log = logging.getLogger(__name__)
        while True:
            await asyncio.sleep(1.0)
            try:
                running_elders = {
                    eid for eid, sim in container.simulators.items() if sim.is_running
                }
                if not running_elders:
                    continue
                skip_set: set[int] = {
                    sim.rescue.worker_id
                    for sim in container.simulators.values()
                    if sim.rescue.active and sim.rescue.worker_id is not None
                }
                # 跳过未处于播放状态（初始/暂停/结束）城区的全部网格员，确保静止时不发生任何位移
                for eid in container.simulators:
                    if eid not in running_elders:
                        base_uid = 300 + 10 * (eid - 1)
                        skip_set.update(range(base_uid + 1, base_uid + 8))
                skip_ids = sorted(skip_set)
                if isinstance(container.repo, PostgresPathGuardRepository):
                    if not container.settings.demo_replay:
                        continue
                    # 平时巡逻与救援统一按 1 Hz 推进并封顶 3× 时间加速比，确保电动车巡逻节奏清晰且不瞬移
                    step_groups: dict[float, list[int]] = {}
                    for eid in sorted(running_elders):
                        sim_speed = container.simulators[eid].speed
                        step_s = 1.0 * min(max(1.0, sim_speed), WORKER_TICK_MAX_MULTIPLIER)
                        step_groups.setdefault(step_s, []).append(eid)
                    for step_s, group_eids in step_groups.items():
                        await container.repo.tick_demo_workers(
                            step_s, skip_ids, elder_ids=group_eids
                        )
                elif isinstance(container.repo, MockPathGuardRepository):
                    mock_sim = container.simulators.get(DEMO_ELDER_ID)
                    mock_speed = mock_sim.speed if mock_sim is not None else 1.0
                    mock_step_s = 1.0 * min(max(1.0, mock_speed), WORKER_TICK_MAX_MULTIPLIER)
                    container.repo.tick_workers(mock_step_s, skip_user_ids=skip_ids)
                else:
                    continue
                for eid in running_elders:
                    container.repo.invalidate_nearby_cache(eid)
                await container.publish_workers_for_elders(running_elders)
            except asyncio.CancelledError:
                raise
            except Exception:
                log.debug("1 Hz 网格员位置更新跳过本次周期", exc_info=True)

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        watcher = None
        worker_ticker = None
        try:
            if isinstance(container.repo, PostgresPathGuardRepository):
                await container.repo.pool.open(wait=True)
            for simulator in container.simulators.values():
                await simulator.initialize()
            if isinstance(container.repo, PostgresPathGuardRepository) and not container.settings.demo_replay:
                watcher = asyncio.create_task(monitor(container.repo, container.broadcaster))
            if container.settings.data_mode == "mock" or container.settings.demo_replay:
                worker_ticker = asyncio.create_task(run_worker_ticker())
            yield
        finally:
            if worker_ticker:
                worker_ticker.cancel()
                with suppress(asyncio.CancelledError):
                    await worker_ticker
            if watcher:
                watcher.cancel()
                with suppress(asyncio.CancelledError):
                    await watcher
            for simulator in container.simulators.values():
                await simulator.shutdown()
            if isinstance(container.repo, PostgresPathGuardRepository):
                await container.repo.pool.close()

    app = FastAPI(
        title="知归 PathGuard API",
        version="0.1.0",
        description="基于个人时空习惯走廊的老年人防走失智能守护系统后端接口",
        lifespan=lifespan,
    )
    app.state.container = container
    app.include_router(auth_router)
    if isinstance(container.repo, PostgresPathGuardRepository):
        if not container.settings.demo_replay:
            app.include_router(ingestion(container.repo, container.broadcaster))
        app.include_router(operations(container.repo, container.broadcaster, container.simulators))

    @app.exception_handler(psycopg.IntegrityError)
    async def integrity(_request: Request, exc: psycopg.IntegrityError) -> JSONResponse:
        if isinstance(exc, psycopg.errors.CheckViolation):
            return JSONResponse({"detail": "数据不符合时段、角色或绑定约束"}, 422)
        return JSONResponse({"detail": "记录重复、绑定重叠、行程未结束或关联记录冲突"}, 409)

    @app.exception_handler(psycopg.errors.InsufficientPrivilege)
    async def forbidden(_request: Request, _exc: psycopg.errors.InsufficientPrivilege) -> JSONResponse:
        return JSONResponse({"detail": "当前身份或设备绑定无权执行该操作"}, 403)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=container.settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    def get_repo() -> PathGuardRepository:
        return container.repo

    RepoDep = Annotated[PathGuardRepository, Depends(get_repo)]
    CurrentUserDep = Annotated[DemoUserOut, Depends(resolve_current_user)]
    StreamUserDep = Annotated[DemoUserOut, Depends(resolve_stream_user)]

    async def permissions_for(user: DemoUserOut, person: int) -> list[str]:
        if isinstance(container.repo, PostgresPathGuardRepository):
            return await container.repo.get_user_effective_permissions(user, person)
        return await container.repo.get_user_effective_permissions(user)

    async def broadcast_alert_and_task(alert_id: int | None, task_id: int | None) -> None:
        if alert_id is not None:
            await container.broadcaster.publish_per_user(
                "alert",
                lambda uid: container.repo.build_sse_alert_payload(uid, alert_id),
            )
        if task_id is not None:
            await container.broadcaster.publish_per_user(
                "task",
                lambda uid: container.repo.build_sse_task_payload(uid, task_id),
            )

    # ------------------------------------------------------------------
    # 基础健康检查与身份接口
    # ------------------------------------------------------------------

    @app.get("/api/health", response_model=HealthResponse, tags=["system"])
    async def health() -> HealthResponse:
        """健康检查接口，返回当前 data_mode。"""
        return HealthResponse(status="ok", data_mode=container.settings.data_mode)

    @app.get("/api/users", response_model=list[DemoUserOut], tags=["auth"])
    async def list_users(repo: RepoDep, user: CurrentUserDep) -> list[DemoUserOut]:
        """获取演示账号信息。"""
        users = await repo.list_users()
        if isinstance(repo, PostgresPathGuardRepository) and not repo.demo_replay and user.role != "admin":
            return [
                u
                for u in users
                if u.user_id == user.user_id or (user.role == "elder" and u.role == "family")
            ]
        return users

    @app.get("/api/me", response_model=MeResponse, tags=["auth"])
    async def get_me(user: CurrentUserDep, repo: RepoDep, elder_id: int = DEMO_ELDER_ID) -> MeResponse:
        """获取当前用户身份、实时有效权限和数据模式。"""
        perms = await permissions_for(user, elder_id)
        return MeResponse(user=user, permissions=perms, data_mode=container.settings.data_mode)

    # ------------------------------------------------------------------
    # 老人、总览、轨迹与空间图层
    # ------------------------------------------------------------------

    @app.get("/api/elders", response_model=list[ElderSummaryOut], tags=["elders"])
    async def list_elders(user: CurrentUserDep, repo: RepoDep) -> list[ElderSummaryOut]:
        """获取当前角色可见的老人列表。"""
        return await repo.list_elders(user)

    @app.get("/api/elders/{elder_id}/overview", response_model=ElderOverviewOut, tags=["elders"])
    async def get_elder_overview(
        elder_id: int, user: CurrentUserDep, repo: RepoDep, include_activity: bool = True
    ) -> ElderOverviewOut:
        """获取老人总览信息（严格按角色与实时授权裁剪）。"""
        if isinstance(repo, PostgresPathGuardRepository):
            overview = await repo.get_elder_overview(user, elder_id, include_activity=include_activity)
        else:
            overview = await repo.get_elder_overview(user, elder_id)
        sim = container.simulators.get(elder_id)
        if sim is not None and overview.permissions.can_view_location:
            overview = overview.model_copy(update={"rescue": sim.rescue.to_schema()})
        return overview

    @app.get("/api/elders/{elder_id}/nearby-workers", response_model=NearbyWorkersResponse, tags=["elders"])
    async def get_nearby_workers(
        elder_id: int,
        user: CurrentUserDep,
        repo: RepoDep,
        radius_m: float = Query(default=5000.0, ge=100.0, le=50000.0),
        force: bool = Query(default=False),
    ) -> NearbyWorkersResponse:
        """查询老人周边动态移动的网格员（默认 5km，30 秒重算窗口）。"""
        sim = container.simulators.get(elder_id)
        assigned_id = sim.rescue.worker_id if (sim is not None and sim.rescue.active) else None
        if isinstance(repo, PostgresPathGuardRepository):
            return await repo.get_nearby_workers(
                user, elder_id, radius_m=radius_m, force=force, assigned_worker_id=assigned_id
            )
        assert isinstance(repo, MockPathGuardRepository)
        return await repo.get_nearby_workers(
            user, elder_id, radius_m=radius_m, force=force, assigned_worker_id=assigned_id
        )

    @app.get("/api/hospitals", response_model=GeoJSONFeatureCollection, tags=["map"])
    async def list_hospitals(
        user: CurrentUserDep,
        repo: RepoDep,
        bbox: str | None = Query(default=None, description="minLon,minLat,maxLon,maxLat"),
        zoom: int = Query(default=14, ge=0, le=22),
    ) -> GeoJSONFeatureCollection:
        """按视窗与缩放级别查询杭州医院 POI（zoom < 13 返回空集合）。"""
        if zoom < 13:
            return GeoJSONFeatureCollection(features=[])
        west, south, east, north = 119.8, 29.95, 120.5, 30.5
        if bbox:
            try:
                parts = [float(x) for x in bbox.split(",")]
                if len(parts) != 4:
                    raise ValueError
                west, south, east, north = parts
            except ValueError as exc:
                raise HTTPException(status_code=422, detail="bbox 格式应为 minLon,minLat,maxLon,maxLat") from exc
            if not (-180 <= west < east <= 180 and -85 <= south < north <= 85):
                raise HTTPException(status_code=422, detail="无效的经纬度范围")
        if isinstance(repo, PostgresPathGuardRepository):
            return await repo.get_hospitals_in_bbox(user, west, south, east, north, zoom)
        assert isinstance(repo, MockPathGuardRepository)
        return await repo.get_hospitals_in_bbox(user, west, south, east, north, zoom)

    @app.get("/api/hospitals/nearest", response_model=NearestHospitalsResponse, tags=["map"])
    async def nearest_hospitals(
        user: CurrentUserDep,
        repo: RepoDep,
        elder_id: int | None = Query(default=None),
        lon: float | None = Query(default=None, ge=-180.0, le=180.0),
        lat: float | None = Query(default=None, ge=-85.0, le=85.0),
        limit: int = Query(default=3, ge=1, le=20),
        emergency_only: bool = Query(default=False),
    ) -> NearestHospitalsResponse:
        """查询距离老人或指定坐标最近的杭州医院（emergency_only=true 优先综合医院/中医院）。"""
        if isinstance(repo, PostgresPathGuardRepository):
            return await repo.get_nearest_hospitals(
                user, elder_id=elder_id, lon=lon, lat=lat, limit=limit, emergency_only=emergency_only
            )
        assert isinstance(repo, MockPathGuardRepository)
        return await repo.get_nearest_hospitals(
            user, elder_id=elder_id, lon=lon, lat=lat, limit=limit, emergency_only=emergency_only
        )

    @app.get("/api/elders/{elder_id}/tracks", response_model=TracksResponse, tags=["elders"])
    async def get_elder_tracks(
        elder_id: int,
        user: CurrentUserDep,
        repo: RepoDep,
        trip_id: int | None = Query(default=None),
        limit: int = Query(default=500, ge=1, le=5000),
    ) -> TracksResponse:
        """获取老人轨迹（网格员、医生、管理员及撤销授权家属返回 403）。"""
        return await repo.get_elder_tracks(user, elder_id, trip_id=trip_id, limit=limit)

    @app.get("/api/map/layers", response_model=MapLayersResponse, tags=["map"])
    async def get_map_layers(user: CurrentUserDep, repo: RepoDep) -> MapLayersResponse:
        """获取危险区、步道与网格员位置公共图层。"""
        return await repo.get_map_layers(user)

    @app.post("/api/elders/{elder_id}/familiar-places", response_model=FamiliarPlaceOut, tags=["elders"])
    async def create_familiar_place(
        elder_id: int,
        payload: FamiliarPlaceCreate,
        user: CurrentUserDep,
        repo: RepoDep,
    ) -> FamiliarPlaceOut:
        """新增常去地点（仅获授权家属）。"""
        return await repo.create_familiar_place(user, elder_id, payload)

    @app.delete("/api/familiar-places/{place_id}", response_model=ActionMessageResponse, tags=["elders"])
    async def delete_familiar_place(place_id: int, user: CurrentUserDep, repo: RepoDep) -> ActionMessageResponse:
        """删除自建常去地点。"""
        await repo.delete_familiar_place(user, place_id)
        return ActionMessageResponse(message="常去地点已删除")

    @app.patch("/api/elders/{elder_id}/settings", response_model=ElderSummaryOut, tags=["elders"])
    async def update_elder_settings(
        elder_id: int,
        payload: ElderSettingsUpdate,
        user: CurrentUserDep,
        repo: RepoDep,
    ) -> ElderSummaryOut:
        """开关三级告警自动协助（仅老人本人）。"""
        return await repo.update_elder_settings(user, elder_id, payload.auto_assist_enabled)

    # ------------------------------------------------------------------
    # 授权管理
    # ------------------------------------------------------------------

    @app.get("/api/elders/{elder_id}/access", response_model=list[CareAccessOut], tags=["access"])
    async def list_care_access(elder_id: int, user: CurrentUserDep, repo: RepoDep) -> list[CareAccessOut]:
        """查询照护授权列表。"""
        return await repo.list_care_access(user, elder_id)

    @app.post("/api/elders/{elder_id}/access", response_model=CareAccessOut, tags=["access"])
    async def grant_care_access(
        elder_id: int,
        payload: CareAccessGrantCreate,
        user: CurrentUserDep,
        repo: RepoDep,
    ) -> CareAccessOut:
        """授予或更新照护权限（仅老人本人）。"""
        result = await repo.grant_care_access(user, elder_id, payload)
        if isinstance(repo, (PostgresPathGuardRepository, MockPathGuardRepository)):
            repo.invalidate_nearby_cache(elder_id)
        await container.broadcaster.publish_per_user(
            "status",
            lambda uid: {"user_id": uid, "reason": "access_changed"},
        )
        return result

    @app.delete(
        "/api/elders/{elder_id}/access/{target_user_id}/{scope}",
        response_model=ActionMessageResponse,
        tags=["access"],
    )
    async def revoke_care_access(
        elder_id: int,
        target_user_id: int,
        scope: AccessScope,
        user: CurrentUserDep,
        repo: RepoDep,
    ) -> ActionMessageResponse:
        """撤销照护权限（仅老人本人，立即生效）。"""
        await repo.revoke_care_access(user, elder_id, target_user_id, scope)
        if isinstance(repo, (PostgresPathGuardRepository, MockPathGuardRepository)):
            repo.invalidate_nearby_cache(elder_id)
        await container.broadcaster.publish_per_user(
            "status",
            lambda uid: {"user_id": uid, "reason": "access_revoked"},
        )
        return ActionMessageResponse(message=f"已撤销用户 {target_user_id} 的 {scope} 权限")

    # ------------------------------------------------------------------
    # 告警与健康事件
    # ------------------------------------------------------------------

    @app.get("/api/alerts", response_model=list[AlertOut], tags=["alerts"])
    async def list_alerts(
        user: CurrentUserDep,
        repo: RepoDep,
        elder_id: int | None = Query(default=None),
    ) -> list[AlertOut]:
        """查询当前角色可见的告警列表。"""
        return await repo.list_alerts(user, elder_id=elder_id)

    @app.get("/api/alerts/{alert_id}/history", response_model=list[AlertHistoryOut], tags=["alerts"])
    async def get_alert_history(alert_id: int, user: CurrentUserDep, repo: RepoDep) -> list[AlertHistoryOut]:
        """查询告警时间线。"""
        return await repo.get_alert_history(user, alert_id)

    @app.post("/api/alerts/{alert_id}/confirm-safe", response_model=AlertOut, tags=["alerts"])
    async def confirm_safe(alert_id: int, user: CurrentUserDep, repo: RepoDep) -> AlertOut:
        """确认平安并同步关闭关联任务，立即收回网格员位置可见性。"""
        alert = await repo.confirm_safe(user, alert_id)
        sim = container.simulators.get(alert.elder_id)
        if sim is not None:
            await sim.stop_rescue()
        if isinstance(repo, (PostgresPathGuardRepository, MockPathGuardRepository)):
            repo.invalidate_nearby_cache(alert.elder_id)
        tasks = await repo.list_tasks(user, alert_id=alert_id)
        linked_task_id = tasks[0].task_id if tasks else alert.task_id
        await broadcast_alert_and_task(alert.alert_id, linked_task_id)
        await container.broadcaster.publish_per_user(
            "status",
            lambda uid: {"user_id": uid, "reason": "confirm_safe"},
        )
        return alert

    @app.get("/api/elders/{elder_id}/health-events", response_model=list[HealthEventOut], tags=["health"])
    async def list_health_events(elder_id: int, user: CurrentUserDep, repo: RepoDep) -> list[HealthEventOut]:
        """查询心率、跌倒、SOS 健康事件（不含坐标）。"""
        return await repo.list_health_events(user, elder_id)

    @app.post("/api/elders/{elder_id}/sos", response_model=AlertOut, tags=["health"])
    async def trigger_sos(elder_id: int, user: CurrentUserDep, repo: RepoDep) -> AlertOut:
        """触发一键 SOS 求助（立即三级告警，并启动网格员汇合打车送医）。"""
        alert = await repo.trigger_device_event(user, elder_id, "sos")
        sim = container.simulators.get(elder_id)
        if sim is not None:
            await sim.start_rescue("sos", auto_run=False)
        if isinstance(repo, (PostgresPathGuardRepository, MockPathGuardRepository)):
            repo.invalidate_nearby_cache(elder_id)
        await broadcast_alert_and_task(alert.alert_id, alert.task_id)
        return alert

    @app.post("/api/elders/{elder_id}/fall", response_model=AlertOut, tags=["health"])
    async def trigger_fall(elder_id: int, user: CurrentUserDep, repo: RepoDep) -> AlertOut:
        """上报跌倒事件（立即三级告警，并启动网格员汇合打车送医）。"""
        alert = await repo.trigger_device_event(user, elder_id, "fall")
        sim = container.simulators.get(elder_id)
        if sim is not None:
            await sim.start_rescue("sos", auto_run=False)
        if isinstance(repo, (PostgresPathGuardRepository, MockPathGuardRepository)):
            repo.invalidate_nearby_cache(elder_id)
        await broadcast_alert_and_task(alert.alert_id, alert.task_id)
        return alert

    # ------------------------------------------------------------------
    # 社区协助任务与并发抢单
    # ------------------------------------------------------------------

    @app.get("/api/tasks", response_model=list[AssistTaskOut], tags=["tasks"])
    async def list_tasks(user: CurrentUserDep, repo: RepoDep) -> list[AssistTaskOut]:
        """查询协助任务（接单前无老人位置，仅接单人活动期间可见位置与指引）。"""
        return await repo.list_tasks(user)

    @app.post("/api/alerts/{alert_id}/request-assist", response_model=AssistTaskOut, tags=["tasks"])
    async def request_assist(alert_id: int, user: CurrentUserDep, repo: RepoDep) -> AssistTaskOut:
        """人工发起社区协助申请（自动启动动态救援，不再沿原路线前行）。"""
        task = await repo.request_assist(user, alert_id)
        sim = container.simulators.get(task.elder_id)
        if sim is not None and not sim.rescue.active:
            assist_kind: Literal["normal", "sos"] = "sos" if any(r in ("sos", "fall") for r in task.alert_reason) else "normal"
            await sim.start_rescue(assist_kind, auto_run=False)
        if isinstance(repo, (PostgresPathGuardRepository, MockPathGuardRepository)):
            repo.invalidate_nearby_cache(task.elder_id)
        await broadcast_alert_and_task(task.alert_id, task.task_id)
        return task

    @app.post("/api/tasks/{task_id}/accept", response_model=AssistTaskOut, tags=["tasks"])
    async def accept_task(task_id: int, user: CurrentUserDep, repo: RepoDep) -> AssistTaskOut:
        """原子接单（仅受邀候选网格员，先到先得）。"""
        task = await repo.accept_task(user, task_id)
        sim = container.simulators.get(task.elder_id)
        if sim is not None:
            assist_kind: Literal["normal", "sos"] = "sos" if any(r in ("sos", "fall") for r in task.alert_reason) else "normal"
            await sim.start_rescue(assist_kind, preferred_worker_id=user.user_id, auto_run=False)
        if isinstance(repo, (PostgresPathGuardRepository, MockPathGuardRepository)):
            repo.invalidate_nearby_cache(task.elder_id)
        await broadcast_alert_and_task(task.alert_id, task.task_id)
        return task

    @app.post(
        "/api/tasks/{task_id}/concurrent-accept-demo",
        response_model=ConcurrentAcceptDemoResponse,
        tags=["tasks"],
    )
    async def concurrent_accept_demo(task_id: int, repo: RepoDep, user: CurrentUserDep) -> ConcurrentAcceptDemoResponse:
        """以两名受邀网格员演示并发接单。"""
        if isinstance(repo, PostgresPathGuardRepository) and not repo.demo_replay:
            raise HTTPException(403, "正式模式禁用代接单演示")
        task = next((t for t in await repo.list_tasks(user) if t.task_id == task_id), None)
        if (
            not task
            or user.role not in ("elder", "family")
            or "location" not in await permissions_for(user, task.elder_id or DEMO_ELDER_ID)
        ):
            raise HTTPException(403, "仅老人或获定位授权的家属可运行抢单演示")
        if task.end_time or task.assignee_id:
            raise HTTPException(409, "没有可操作的待接单任务")
        result = await repo.concurrent_accept_demo(task_id)
        sim = container.simulators.get(task.elder_id)
        if sim is not None and result.winner_id is not None:
            assist_kind: Literal["normal", "sos"] = (
                "sos" if any(r in ("sos", "fall") for r in task.alert_reason) else "normal"
            )
            await sim.start_rescue(assist_kind, preferred_worker_id=result.winner_id, auto_run=False)
        if isinstance(repo, (PostgresPathGuardRepository, MockPathGuardRepository)):
            repo.invalidate_nearby_cache(task.elder_id)
        await container.broadcaster.publish_per_user(
            "task",
            lambda uid: repo.build_sse_task_payload(uid, task_id),
        )
        return result

    @app.post("/api/tasks/{task_id}/feedback", response_model=AssistTaskOut, tags=["tasks"])
    async def submit_task_feedback(
        task_id: int,
        payload: TaskFeedbackRequest,
        user: CurrentUserDep,
        repo: RepoDep,
    ) -> AssistTaskOut:
        """接单网格员提交任务反馈。"""
        task = await repo.submit_task_feedback(user, task_id, payload.result)
        await broadcast_alert_and_task(task.alert_id, task.task_id)
        return task

    # ------------------------------------------------------------------
    # 模拟回放控制与 SSE 流
    # ------------------------------------------------------------------

    async def visible_state(user: DemoUserOut, state: SimulationStateOut) -> SimulationStateOut:
        if user.role in ("elder", "family"):
            scopes = await permissions_for(user, state.elder_id)
            if "location" in scopes:
                if "alert" not in scopes:
                    return state.model_copy(update={"active_alert_level": None})
                if container.settings.data_mode == "postgres":
                    # 接单、确认平安和 SOS 可以在暂停期间改变告警。
                    alerts = await container.repo.list_alerts(user, state.elder_id)
                    level = next((a.level for a in alerts if a.status == "open"), None)
                    return state.model_copy(update={"active_alert_level": level})
                return state
        return state.model_copy(
            update={
                "in_corridor": None,
                "in_circular_fence": None,
                "distance_to_home_m": None,
                "distance_to_corridor_m": None,
                "distance_to_danger_m": None,
                "active_alert_level": None,
                "last_reported_at": None,
                "offline": False,
                "corridor_area_m2": 0.0,
                "circular_fence_area_m2": 0.0,
                "rescue": RescueStateOut(),
            }
        )

    @app.get("/api/demo/walkers-summary", response_model=list[DemoWalkerSummaryOut], tags=["simulation"])
    async def demo_walkers_summary(user: CurrentUserDep, repo: RepoDep) -> list[DemoWalkerSummaryOut]:
        """演示模式下返回老人实时汇总（家属严格仅返回本人授权老人，管理员可查看四位老人）。"""
        if not (container.settings.demo_replay or container.settings.data_mode == "mock"):
            raise HTTPException(status_code=404, detail="仅演示模式可用")
        if user.role == "worker":
            raise HTTPException(status_code=403, detail="无权查看老人全局汇总")
        allowed_ids: set[int]
        if user.role == "admin":
            allowed_ids = set(container.simulators.keys())
        elif user.role == "elder":
            allowed_ids = {user.elder_id} if user.elder_id in container.simulators else set()
        else:
            elders = await repo.list_elders(user)
            allowed_ids = {e.elder_id for e in elders if e.elder_id in container.simulators}

        items: list[DemoWalkerSummaryOut] = []
        if isinstance(repo, PostgresPathGuardRepository):
            async with repo.pool.connection() as conn, conn.cursor() as cur:
                await cur.execute(
                    "SELECT elder_id, name, community, point, level, offline FROM sw.demo_walkers_overview()"
                )
                rows = await cur.fetchall()
            for eid, name, community, pt_json, alert_level, is_off in rows:
                if eid not in allowed_ids:
                    continue
                sim = container.simulators[eid]
                st = sim.get_state()
                from app.schemas import GeoJSONGeometry

                geom = GeoJSONGeometry(type=pt_json["type"], coordinates=pt_json["coordinates"]) if pt_json else None
                items.append(
                    DemoWalkerSummaryOut(
                        elder_id=int(eid),
                        name=str(name),
                        community=str(community),
                        status=st.status,
                        scenario=st.scenario,
                        current_index=st.current_index,
                        total_points=st.total_points,
                        sim_time=st.sim_time,
                        active_alert_level=int(alert_level) if alert_level is not None else None,
                        offline=bool(is_off) if is_off is not None else False,
                        rescue=st.rescue,
                        point=geom,
                    )
                )
            return items

        assert isinstance(repo, MockPathGuardRepository)
        elders_by_id = {e.elder_id: e for e in await repo.list_elders(user)}
        for eid in sorted(allowed_ids):
            sim = container.simulators[eid]
            st = sim.get_state()
            latest = repo._build_latest_state_out()
            elder_info = elders_by_id.get(eid)
            items.append(
                DemoWalkerSummaryOut(
                    elder_id=eid,
                    name=elder_info.name if elder_info else f"老人 #{eid}",
                    community=elder_info.community if elder_info else "",
                    status=st.status,
                    scenario=st.scenario,
                    current_index=st.current_index,
                    total_points=st.total_points,
                    sim_time=st.sim_time,
                    active_alert_level=st.active_alert_level,
                    offline=st.offline,
                    rescue=st.rescue,
                    point=latest.geom if latest else None,
                )
            )
        return items

    if not isinstance(container.repo, PostgresPathGuardRepository):

        @app.get("/api/manage/elders-overview", response_model=list[AdminElderOverviewOut], tags=["management"])
        async def mock_admin_elders_overview(user: CurrentUserDep, repo: RepoDep) -> list[AdminElderOverviewOut]:
            """Mock 模式下的管理员老人与设备概览。"""
            if user.role != "admin":
                raise HTTPException(status_code=403, detail="当前账号无此操作权限")
            assert isinstance(repo, MockPathGuardRepository)
            elders = await repo.list_elders(user)
            out: list[AdminElderOverviewOut] = []
            for e in elders:
                sim = container.simulators.get(e.elder_id)
                st = sim.get_state() if sim is not None else None
                latest = repo._build_latest_state_out()
                out.append(
                    AdminElderOverviewOut(
                        elder_id=e.elder_id,
                        name=e.name,
                        community=e.community,
                        device_id=e.device_id,
                        device_status=e.device_status,
                        bound=e.device_id > 0,
                        auto_assist_enabled=e.auto_assist_enabled,
                        status=st.status if st is not None else "idle",
                        scenario=st.scenario if st is not None else 0,
                        current_index=st.current_index if st is not None else 0,
                        total_points=st.total_points if st is not None else 1,
                        sim_time=st.sim_time if st is not None else None,
                        active_alert_level=st.active_alert_level if st is not None else None,
                        offline=st.offline if st is not None else False,
                        rescue=st.rescue if st is not None else RescueStateOut(),
                        point=latest.geom if latest else None,
                    )
                )
            return out

        @app.get("/api/manage/duty", response_model=WorkerDutyStateOut, tags=["management"])
        async def mock_worker_duty(user: CurrentUserDep, repo: RepoDep) -> WorkerDutyStateOut:
            """Mock 模式下的网格员在岗登记状态查询。"""
            if user.role != "worker":
                raise HTTPException(status_code=403, detail="当前账号无此操作权限")
            layers = await repo.get_map_layers(user)
            self_feat = next((f for f in layers.workers.features if f.properties.get("user_id") == user.user_id), None)
            if self_feat is None:
                return WorkerDutyStateOut(registered=False, on_duty=False)
            coords = self_feat.geometry.coordinates
            return WorkerDutyStateOut(
                registered=True,
                on_duty=bool(self_feat.properties.get("on_duty", False)),
                lon=float(coords[0]),
                lat=float(coords[1]),
                recorded_at=self_feat.properties.get("recorded_at"),
            )

    @app.post("/api/simulation/demo-all", response_model=ActionMessageResponse, tags=["simulation"])
    async def control_demo_all(payload: DemoAllControlRequest, user: CurrentUserDep, repo: RepoDep) -> ActionMessageResponse:
        """演示模式一键并发启动/暂停/重置四位老人（不放宽家属 RLS 读取权限）。"""
        if not (container.settings.demo_replay or container.settings.data_mode == "mock"):
            raise HTTPException(status_code=403, detail="仅演示模式可用")
        if user.role == "worker":
            raise HTTPException(status_code=403, detail="无权控制全局演示")
        sim_items = sorted(container.simulators.items())
        if payload.action == "reset":
            await asyncio.gather(
                *(
                    sim.control(SimulationControlRequest(action="reset", elder_id=eid))
                    for eid, sim in sim_items
                )
            )
            msg = "已重置全部演示老人"
        elif payload.action == "pause":
            await asyncio.gather(
                *(
                    sim.control(SimulationControlRequest(action="pause", elder_id=eid))
                    for eid, sim in sim_items
                )
            )
            msg = "已暂停全部演示老人"
        else:
            if payload.mixed and isinstance(repo, PostgresPathGuardRepository):
                await asyncio.gather(
                    *(
                        sim.control(
                            SimulationControlRequest(
                                action="scene", elder_id=eid, scenario=(eid - 2) % 4
                            )
                        )
                        for eid, sim in sim_items
                    )
                )
            await asyncio.gather(
                *(
                    sim.control(
                        SimulationControlRequest(
                            action="start", elder_id=eid, speed=payload.speed or 60.0
                        )
                    )
                    for eid, sim in sim_items
                )
            )
            msg = "已启动四人并发演示" if len(sim_items) >= 4 else "已启动演示回放"
        if isinstance(repo, (PostgresPathGuardRepository, MockPathGuardRepository)):
            repo.invalidate_nearby_cache()
        walkers = [await sim.progress_for_user(user.user_id) for _, sim in sim_items]
        return ActionMessageResponse(ok=True, message=msg, data={"walkers": walkers})

    @app.get("/api/simulation/state", response_model=SimulationStateOut, tags=["simulation"])
    async def get_simulation_state(user: CurrentUserDep, elder_id: int = DEMO_ELDER_ID) -> SimulationStateOut:
        """获取当前模拟回放状态。"""
        if container.simulator is None:
            return SimulationStateOut(
                elder_id=elder_id,
                playback_enabled=False,
                status="idle",
                speed=container.settings.simulation_default_speed,
                current_index=0,
                total_points=SIM_TOTAL_POINTS,
                circular_fence_area_m2=0.0,
                corridor_area_m2=0.0,
            )
        return await visible_state(user, container.for_elder(elder_id).get_state())

    @app.post("/api/simulation/control", response_model=SimulationStateOut, tags=["simulation"])
    async def control_simulation(payload: SimulationControlRequest, user: CurrentUserDep) -> SimulationStateOut:
        """控制模拟轨迹回放（start/pause/resume/reset/step/seek）。"""
        if container.simulator is None:
            raise HTTPException(status_code=501, detail="postgres 模式下请通过数据写入脚本推送轨迹")
        if payload.action == "scene" and (
            user.role != "family" or "location" not in await permissions_for(user, payload.elder_id)
        ):
            raise HTTPException(403, "仅有目标老人定位授权的演示家属可切换场景")
        if container.settings.demo_replay and (
            user.role not in ("elder", "family") or "location" not in await permissions_for(user, payload.elder_id)
        ):
            raise HTTPException(403, "仅本人或有定位授权的家属可控制该回放")
        result = await container.for_elder(payload.elder_id).control(payload)
        if payload.action in ("reset", "scene", "seek") and isinstance(
            container.repo, (PostgresPathGuardRepository, MockPathGuardRepository)
        ):
            container.repo.invalidate_nearby_cache(payload.elder_id)
        return await visible_state(user, result)

    @app.post("/api/simulation/inject", response_model=ActionMessageResponse, tags=["simulation"])
    async def inject_simulation_event(payload: SimulationInjectRequest, user: CurrentUserDep) -> ActionMessageResponse:
        """注入演示事件（drift/disconnect/reconnect/assist/sos/fall/return_corridor）。"""
        if container.simulator is None:
            raise HTTPException(status_code=501, detail="postgres 模式下请通过数据写入脚本注入事件")
        person = payload.elder_id
        if user.role not in ("elder", "family") or "location" not in await permissions_for(user, person):
            raise HTTPException(status_code=403, detail="仅老人或已授权定位的家属可注入演示事件")
        message, state = await container.for_elder(person).inject(payload, person)
        if payload.type in ("assist", "sos", "fall") and isinstance(
            container.repo, (PostgresPathGuardRepository, MockPathGuardRepository)
        ):
            container.repo.invalidate_nearby_cache(person)
        return ActionMessageResponse(
            ok=True, message=message, data=(await visible_state(user, state)).model_dump(mode="json")
        )

    @app.get("/api/stream", tags=["stream"])
    async def stream_events(request: Request, user: StreamUserDep) -> StreamingResponse:
        """SSE 实时推送端点（按 user_id 实时过滤位置与告警权限）。"""
        subscriber = await container.broadcaster.subscribe(user.user_id)

        async def event_generator() -> AsyncIterator[str]:
            try:
                init_state: dict[str, Any]
                for simulator in container.simulators.values():
                    init_state = await simulator.progress_for_user(user.user_id)
                    yield container.broadcaster.format_sse(
                        "status", {"user_id": user.user_id, "simulation": init_state}
                    )
                if not container.simulators:
                    init_state = {"status": "idle", "total_points": SIM_TOTAL_POINTS, "elder_id": DEMO_ELDER_ID}
                    yield container.broadcaster.format_sse(
                        "status", {"user_id": user.user_id, "simulation": init_state}
                    )
                while session_active(request):
                    try:
                        event_name, payload = await asyncio.wait_for(subscriber.queue.get(), timeout=15.0)
                        if not session_active(request):
                            break
                        yield container.broadcaster.format_sse(event_name, payload)
                    except TimeoutError:
                        yield ": keep-alive\n\n"
            finally:
                await container.broadcaster.unsubscribe(subscriber)

        return StreamingResponse(
            event_generator(),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
                "X-Accel-Buffering": "no",
            },
        )

    return app


app = create_app()
