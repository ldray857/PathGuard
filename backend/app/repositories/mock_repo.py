"""内存 Mock 仓储实现（完整 EPSG:4549 空间精度与 RLS 权限模拟）。

在本地未安装 PostgreSQL 时提供与 PostGIS 设计完全一致的几何计算、
规则引擎、状态机与角色行级可见性隔离。
"""

import asyncio
import json
import math
import time as monotonic_time
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Any, Literal

from fastapi import HTTPException
from shapely.geometry import LineString, Point

from app.constants import (
    BEIJING_TZ,
    CORRIDOR_BUFFER_M,
    DEFAULT_NEARBY_RADIUS_M,
    DEMO_COMMUNITY,
    DEMO_DEVICE_ID,
    DEMO_ELDER_ID,
    NEARBY_REFRESH_SECONDS,
    SIM_DATE_STR,
    SIM_INTERVAL_SECONDS,
    SIM_START_TIME,
    TASK_CANDIDATE_COUNT,
)
from app.rules import (
    CorridorSpec,
    DangerZoneSpec,
    FamiliarPlaceSpec,
    TrackSample,
    calculate_speed_mps,
    classify_initial_quality,
    compute_alert_level,
    evaluate_valid_point,
    get_active_corridors,
    is_in_familiar_places,
    review_pending_point,
)
from app.schemas import (
    AcceptResultItem,
    AccessScope,
    AlertHistoryOut,
    AlertOut,
    AssistTaskOut,
    CareAccessGrantCreate,
    CareAccessOut,
    CircularFenceOut,
    ConcurrentAcceptDemoResponse,
    DemoUserOut,
    ElderOverviewOut,
    ElderPermissionsOut,
    ElderSummaryOut,
    FamiliarPlaceCreate,
    FamiliarPlaceOut,
    GeoJSONFeature,
    GeoJSONFeatureCollection,
    GuidanceOut,
    HealthEventOut,
    LatestStateOut,
    MapLayersResponse,
    NearbyWorkerItem,
    NearbyWorkersResponse,
    NearestHospitalsResponse,
    TracksResponse,
    TrackSummaryOut,
)
from app.seed_data import (
    SimulatedTrackPoint,
    build_demo_trajectory,
    build_endpoints,
    build_habit_sample_lines,
    build_initial_health_events,
    build_mock_patrol_roads,
    build_walkway_line,
    build_worker_initial_states,
    get_demo_users,
)
from app.services.rescue import (
    compute_local_road_route,
    query_local_hospitals_bbox,
    query_local_nearest_hospitals,
)
from app.spatial import (
    azimuth_deg,
    build_habit_corridor_geometry,
    circle_area_m2,
    compute_guidance,
    lonlat_to_metric,
    metric_geom_to_geojson,
    metric_point_to_geojson,
    metric_to_lonlat,
)

DEMO_LIVE_TRIP_ID = 6


@dataclass
class _ElderRecord:
    """老人实体记录。"""

    elder_id: int
    user_id: int
    name: str
    community: str
    auto_assist_enabled: bool
    device_id: int
    device_status: str


@dataclass
class _AccessGrant:
    """照护授权记录。"""

    elder_id: int
    user_id: int
    scope: AccessScope
    valid_from: datetime
    valid_until: datetime | None = None


@dataclass
class _LocationLog:
    """历史定位记录（坐标为 EPSG:4549）。"""

    binding_id: int
    trip_id: int
    recorded_at: datetime
    received_at: datetime
    geom: Point
    battery: int
    quality_flag: str
    speed_mps: float = 0.0
    distance_to_corridor_m: float | None = None
    in_corridor: bool | None = None
    in_circular_fence: bool = True
    distance_to_danger_m: float | None = None


@dataclass
class _LatestState:
    """老人最新状态记录。"""

    last_reported_at: datetime | None = None
    last_valid_at: datetime | None = None
    geom: Point | None = None
    battery: int | None = None
    quality_flag: str | None = None


@dataclass
class _WalkwayRecord:
    """步道要素。"""

    path_id: int
    name: str
    geom: LineString


@dataclass
class _WorkerLocationRecord:
    """网格员值班位置记录。"""

    user_id: int
    recorded_at: datetime
    geom: Point
    on_duty: bool = True
    heading_deg: float = 0.0
    speed_mps: float = 6.2
    road_idx: int = 0
    progress: float = 0.5
    forward: bool = True


@dataclass
class _AlertRecord:
    """告警实体。"""

    alert_id: int
    elder_id: int
    geom: Point | None
    level: int
    reason: list[str]
    status: str
    created_at: datetime
    updated_at: datetime


@dataclass
class _AlertHistoryRecord:
    """告警时间线记录。"""

    history_id: int
    alert_id: int
    changed_at: datetime
    level: int
    reason: list[str]
    action: str
    actor_id: int | None
    note: str | None = None


@dataclass
class _TaskRecord:
    """社区协助任务实体。"""

    task_id: int
    alert_id: int
    elder_id: int
    community: str
    requested_by: int | None
    assignee_id: int | None
    created_at: datetime
    accepted_at: datetime | None = None
    end_time: datetime | None = None
    result: str | None = None
    candidate_ids: list[int] = field(default_factory=list)


@dataclass
class _HealthEventRecord:
    """健康与设备事件（不含坐标）。"""

    event_id: int
    binding_id: int
    elder_id: int
    recorded_at: datetime
    event_type: str
    value: float | None = None
    note: str | None = None


@dataclass
class IngestOutcome:
    """定位入库处理结果，用于仿真器广播 SSE。"""

    log: _LocationLog
    alert_changed_id: int | None = None
    task_changed_id: int | None = None


class MockPathGuardRepository:
    """完整内存空间仓储实现。"""

    def __init__(self) -> None:
        """初始化种子数据和运行时状态。"""
        self._lock = asyncio.Lock()
        self._users: list[DemoUserOut] = get_demo_users()
        self._user_map: dict[int, DemoUserOut] = {u.user_id: u for u in self._users}
        self._trajectory: list[SimulatedTrackPoint] = build_demo_trajectory()
        self._home_point, self._destination_point = build_endpoints()

        zones = json.loads((Path(__file__).resolve().parents[3] / "db/sample_zones.json").read_text(encoding="utf8"))
        self._danger_zones = [
            DangerZoneSpec(zone_id=i, name=z["name"], zone_type="community", is_forbidden=z["forbidden"],
                           geom=lonlat_to_metric(*z["point"]).buffer(8))
            for i,z in enumerate(zones,1) if z["district"]==DEMO_COMMUNITY
        ]
        self._walkways: list[_WalkwayRecord] = [_WalkwayRecord(path_id=1, name="路口步道", geom=build_walkway_line())]
        self._patrol_roads: list[LineString] = build_mock_patrol_roads()
        self._habit_sample_lines = build_habit_sample_lines()
        forbidden = [z.geom for z in self._danger_zones if z.is_forbidden]
        corridor_geom = build_habit_corridor_geometry(
            [item[3] for item in self._habit_sample_lines],
            forbidden,
            buffer_m=CORRIDOR_BUFFER_M,
        )
        self._radius = max(self._home_point.distance(pt.point) for pt in self._trajectory) + CORRIDOR_BUFFER_M
        self._circular_fence_area_m2 = circle_area_m2(self._radius)
        self._corridors: list[CorridorSpec] = [
            CorridorSpec(
                corridor_id=1,
                route_name="公园路线",
                day_type="daily",
                start_time=time(8, 0, 0),
                end_time=time(10, 0, 0),
                geom=corridor_geom,
            )
        ]
        self._corridor_area_m2 = float(corridor_geom.area) if corridor_geom is not None else 0.0

        self._elders: dict[int, _ElderRecord] = {}
        self._access_grants: list[_AccessGrant] = []
        self._familiar_places: list[FamiliarPlaceSpec] = []
        self._familiar_place_owners: dict[int, int] = {}
        self._worker_locations: dict[int, _WorkerLocationRecord] = {}
        self._location_logs: list[_LocationLog] = []
        self._segment_valid_samples: list[TrackSample] = []
        self._pending_log_index: int | None = None
        self._pre_jump_valid_log: _LocationLog | None = None
        self._latest_state: _LatestState = _LatestState()
        self._disconnected: bool = False
        self._current_sim_time: datetime | None = None
        self._current_index: int = -1

        self._alerts: list[_AlertRecord] = []
        self._alert_history: list[_AlertHistoryRecord] = []
        self._tasks: list[_TaskRecord] = []
        self._health_events: list[_HealthEventRecord] = []

        self._next_place_id = 1
        self._next_alert_id = 1
        self._next_history_id = 1
        self._next_task_id = 1
        self._next_event_id = 1
        self._nearby_cache: dict[tuple[int, int, int | None, bool], tuple[float, NearbyWorkersResponse]] = {}

        self.reset_runtime_state()

    def invalidate_nearby_cache(self, elder_id: int | None = None) -> None:
        """清空周边网格员 30 秒缓存。"""
        if elder_id is None:
            self._nearby_cache.clear()
            return
        for key in [k for k in self._nearby_cache if k[0] == elder_id]:
            self._nearby_cache.pop(key, None)

    @property
    def trajectory(self) -> list[SimulatedTrackPoint]:
        """返回预置的 路网演示轨迹。"""
        return self._trajectory

    @property
    def corridor_area_m2(self) -> float:
        """返回公园习惯走廊面积（平方米）。"""
        return self._corridor_area_m2

    @property
    def circular_fence_area_m2(self) -> float:
        """返回对照圆形围栏面积（平方米）。"""
        return self._circular_fence_area_m2

    @property
    def disconnected(self) -> bool:
        """当前是否处于模拟断联状态。"""
        return self._disconnected

    def reset_runtime_state(self) -> None:
        """重置动态业务状态至初始演示基线（保留静态空间配置）。"""
        base_grant_time = datetime(2026, 12, 1, 0, 0, 0, tzinfo=BEIJING_TZ)
        self._elders = {
            DEMO_ELDER_ID: _ElderRecord(
                elder_id=DEMO_ELDER_ID,
                user_id=102,
                name="陈奶奶",
                community=DEMO_COMMUNITY,
                auto_assist_enabled=True,
                device_id=DEMO_DEVICE_ID,
                device_status="online",
            )
        }
        self._access_grants = [
            _AccessGrant(DEMO_ELDER_ID, 202, "location", base_grant_time),
            _AccessGrant(DEMO_ELDER_ID, 202, "alert", base_grant_time),
            _AccessGrant(DEMO_ELDER_ID, 202, "assist", base_grant_time),
            _AccessGrant(DEMO_ELDER_ID, 202, "health", base_grant_time),
        ]
        self._familiar_places = [
            FamiliarPlaceSpec(1, "长征桥", "home", self._home_point, 25.0),
            FamiliarPlaceSpec(2, "江墅铁路遗址公园", "destination", self._destination_point, 25.0),
        ]
        self._familiar_place_owners = {1: 102, 2: 102}
        self._next_place_id = 3

        worker_states = build_worker_initial_states()
        sim_start_ts = self._trajectory[0].recorded_at
        self._worker_locations = {}
        self._worker_initial_patrol: dict[int, tuple[int, float, bool]] = {}
        self._worker_elapsed_s: dict[int, float] = {}
        for uid, (pt, on_duty, heading, speed) in worker_states.items():
            best_road = min(
                range(len(self._patrol_roads)),
                key=lambda i: self._patrol_roads[i].distance(pt),
            )
            road = self._patrol_roads[best_road]
            proj = float(road.project(pt, normalized=True))
            snapped = road.interpolate(proj, normalized=True)
            init_fwd = uid % 2 == 1
            self._worker_initial_patrol[uid] = (best_road, proj, init_fwd)
            self._worker_elapsed_s[uid] = 0.0
            self._worker_locations[uid] = _WorkerLocationRecord(
                user_id=uid,
                recorded_at=sim_start_ts,
                geom=Point(float(snapped.x), float(snapped.y)),
                on_duty=on_duty,
                heading_deg=heading,
                speed_mps=speed,
                road_idx=best_road,
                progress=proj,
                forward=init_fwd,
            )
        self._nearby_cache.clear()

        self._location_logs = []
        self._segment_valid_samples = []
        self._pending_log_index = None
        self._pre_jump_valid_log = None
        self._latest_state = _LatestState()
        self._disconnected = False
        self._current_sim_time = None
        self._current_index = -1

        self._alerts = []
        self._alert_history = []
        self._tasks = []
        # 同一进程内保持编号单调，避免重置前的在途请求操作新任务。

        raw_events = build_initial_health_events()
        self._health_events = [
            _HealthEventRecord(
                event_id=int(str(e["event_id"])),
                binding_id=int(str(e["binding_id"])),
                elder_id=int(str(e["elder_id"])),
                recorded_at=e["recorded_at"],  # type: ignore[arg-type]
                event_type=str(e["event_type"]),
                value=float(str(e["value"])) if e["value"] is not None else None,
                note=str(e["note"]) if e["note"] is not None else None,
            )
            for e in raw_events
        ]
        self._next_event_id = len(self._health_events) + 1

    # ------------------------------------------------------------------
    # 权限鉴权 helper（模拟 PostgreSQL RLS 函数）
    # ------------------------------------------------------------------

    def _has_active_grant(self, user_id: int, elder_id: int, scope: AccessScope, at: datetime | None = None) -> bool:
        """检查用户是否持有指定老人某范围的有效授权。"""
        check_time = at or self._current_sim_time or self._trajectory[0].recorded_at
        for grant in self._access_grants:
            if grant.elder_id != elder_id or grant.user_id != user_id or grant.scope != scope:
                continue
            if grant.valid_from > check_time:
                continue
            if grant.valid_until is not None and grant.valid_until <= check_time:
                continue
            return True
        return False

    def _is_active_assignee(self, user_id: int, elder_id: int) -> bool:
        """判断网格员是否为该老人当前未结束任务的接单人。"""
        return any(t.elder_id == elder_id and t.assignee_id == user_id and t.end_time is None for t in self._tasks)

    def _can_view_elder_latest(self, user: DemoUserOut, elder_id: int) -> bool:
        """对应数据库 fn_can_view_elder_latest(elder_id)。"""
        elder = self._elders.get(elder_id)
        if elder is None:
            return False
        if user.role == "elder":
            return elder.user_id == user.user_id
        if user.role == "family":
            return self._has_active_grant(user.user_id, elder_id, "location")
        if user.role == "worker":
            return self._is_active_assignee(user.user_id, elder_id)
        # 系统管理员严禁查看老人坐标
        return False

    def _can_view_tracks(self, user: DemoUserOut, elder_id: int) -> bool:
        """判断是否可查看老人历史轨迹（网格员、管理员一律禁止）。"""
        elder = self._elders.get(elder_id)
        if elder is None:
            return False
        if user.role == "elder":
            return elder.user_id == user.user_id
        if user.role == "family":
            return self._has_active_grant(user.user_id, elder_id, "location")
        return False

    def _can_view_health(self, user: DemoUserOut, elder_id: int) -> bool:
        """判断是否可查看心率/跌倒/SOS 健康事件。"""
        elder = self._elders.get(elder_id)
        if elder is None:
            return False
        if user.role == "elder":
            return elder.user_id == user.user_id
        if user.role == "family":
            return self._has_active_grant(user.user_id, elder_id, "health")
        return False

    def _can_view_alerts(self, user: DemoUserOut, elder_id: int) -> bool:
        """判断是否可查看老人告警列表。"""
        elder = self._elders.get(elder_id)
        if elder is None:
            return False
        if user.role == "elder":
            return elder.user_id == user.user_id
        if user.role == "family":
            return self._has_active_grant(user.user_id, elder_id, "alert")
        return False

    def _can_confirm_safe(self, user: DemoUserOut, elder_id: int) -> bool:
        """判断是否可确认平安关闭告警。"""
        elder = self._elders.get(elder_id)
        if elder is None:
            return False
        if user.role == "elder":
            return elder.user_id == user.user_id
        if user.role == "family":
            return self._has_active_grant(user.user_id, elder_id, "alert")
        return False

    def _can_request_assist(self, user: DemoUserOut, elder_id: int) -> bool:
        """判断是否可代办发起协助请求。"""
        elder = self._elders.get(elder_id)
        if elder is None:
            return False
        if user.role == "elder":
            return elder.user_id == user.user_id
        if user.role == "family":
            return self._has_active_grant(user.user_id, elder_id, "assist")
        return False

    def _is_task_candidate(self, user_id: int, task: _TaskRecord) -> bool:
        """对应数据库 fn_is_task_candidate(task_id)。"""
        return user_id in task.candidate_ids

    def _get_elder_or_404(self, elder_id: int) -> _ElderRecord:
        elder = self._elders.get(elder_id)
        if elder is None:
            raise HTTPException(status_code=404, detail=f"未找到老人: {elder_id}")
        return elder

    def _get_active_alert(self, elder_id: int) -> _AlertRecord | None:
        for alert in reversed(self._alerts):
            if alert.elder_id == elder_id and alert.status != "closed":
                return alert
        return None

    def _get_active_task_for_alert(self, alert_id: int) -> _TaskRecord | None:
        for task in reversed(self._tasks):
            if task.alert_id == alert_id and task.end_time is None:
                return task
        return None

    def _get_active_task_for_elder(self, elder_id: int) -> _TaskRecord | None:
        for task in reversed(self._tasks):
            if task.elder_id == elder_id and task.end_time is None:
                return task
        return None

    def _get_alert_by_id(self, alert_id: int) -> _AlertRecord | None:
        return next((a for a in self._alerts if a.alert_id == alert_id), None)

    def _get_task_by_id(self, task_id: int) -> _TaskRecord | None:
        return next((t for t in self._tasks if t.task_id == task_id), None)

    def _build_permissions(self, user: DemoUserOut, elder_id: int) -> ElderPermissionsOut:
        return ElderPermissionsOut(
            can_view_location=self._can_view_elder_latest(user, elder_id),
            can_view_tracks=self._can_view_tracks(user, elder_id),
            can_view_health=self._can_view_health(user, elder_id),
            can_confirm_safe=self._can_confirm_safe(user, elder_id),
            can_manage_access=user.role == "elder" and self._elders[elder_id].user_id == user.user_id,
            can_request_assist=self._can_request_assist(user, elder_id),
        )

    def _build_elder_summary(self, elder: _ElderRecord) -> ElderSummaryOut:
        return ElderSummaryOut(
            elder_id=elder.elder_id,
            user_id=elder.user_id,
            name=elder.name,
            community=elder.community,
            auto_assist_enabled=elder.auto_assist_enabled,
            device_id=elder.device_id,
            device_status="offline" if self._disconnected else elder.device_status,
        )

    def _build_latest_state_out(self) -> LatestStateOut | None:
        if self._latest_state.last_reported_at is None and self._latest_state.geom is None:
            return None
        return LatestStateOut(
            last_reported_at=self._latest_state.last_reported_at,
            last_valid_at=self._latest_state.last_valid_at,
            geom=metric_point_to_geojson(self._latest_state.geom) if self._latest_state.geom is not None else None,
            battery=self._latest_state.battery,
            quality_flag=self._latest_state.quality_flag,
            offline=self._disconnected,
        )

    def _build_corridor_fc(self) -> GeoJSONFeatureCollection:
        features: list[GeoJSONFeature] = []
        for corridor in self._corridors:
            if corridor.geom is None or corridor.geom.is_empty:
                continue
            features.append(
                GeoJSONFeature(
                    id=corridor.corridor_id,
                    geometry=metric_geom_to_geojson(corridor.geom),
                    properties={
                        "corridor_id": corridor.corridor_id,
                        "route_name": corridor.route_name,
                        "day_type": corridor.day_type,
                        "start_time": corridor.start_time.strftime("%H:%M:%S"),
                        "end_time": corridor.end_time.strftime("%H:%M:%S"),
                        "area_m2": round(float(corridor.geom.area), 2),
                    },
                )
            )
        return GeoJSONFeatureCollection(features=features)

    def _build_familiar_places_fc(self) -> GeoJSONFeatureCollection:
        features = [
            GeoJSONFeature(
                id=place.place_id,
                geometry=metric_point_to_geojson(place.geom),
                properties={
                    "place_id": place.place_id,
                    "name": place.name,
                    "place_type": place.place_type,
                    "radius_m": place.radius_m,
                    "created_by": self._familiar_place_owners.get(place.place_id, 102),
                },
            )
            for place in self._familiar_places
        ]
        return GeoJSONFeatureCollection(features=features)

    def _build_alert_out(self, alert: _AlertRecord, include_geom: bool) -> AlertOut:
        elder = self._elders[alert.elder_id]
        task = self._get_active_task_for_alert(alert.alert_id)
        task_id = task.task_id if task is not None else None
        return AlertOut(
            alert_id=alert.alert_id,
            elder_id=alert.elder_id,
            elder_name=elder.name,
            geom=metric_point_to_geojson(alert.geom) if (include_geom and alert.geom is not None) else None,
            level=alert.level,
            reason=list(alert.reason),
            status="open" if alert.status != "closed" else "closed",
            created_at=alert.created_at,
            updated_at=alert.updated_at,
            task_id=task_id,
            active_task_id=task_id,
        )

    def _build_guidance_for_worker(self, worker_id: int) -> GuidanceOut | None:
        worker_loc = self._worker_locations.get(worker_id)
        if worker_loc is None or self._latest_state.geom is None:
            return None
        walkways = [(w.name, w.geom) for w in self._walkways]
        return compute_guidance(worker_loc.geom, self._latest_state.geom, walkways)

    def _build_task_out(self, user: DemoUserOut, task: _TaskRecord) -> AssistTaskOut:
        alert = self._get_alert_by_id(task.alert_id)
        elder = self._elders[task.elder_id]
        is_candidate = self._is_task_candidate(user.user_id, task)
        is_assignee = task.assignee_id == user.user_id
        active = task.end_time is None

        # 严格执行接单前 0 行、接单后仅接单人 1 行、结单后 0 行
        show_location = False
        if (
            active
            and user.role == "worker"
            and is_assignee
            or user.role in ("elder", "family")
            and self._can_view_elder_latest(user, task.elder_id)
        ):
            show_location = True

        elder_latest = self._build_latest_state_out() if show_location else None
        guidance = (
            self._build_guidance_for_worker(user.user_id)
            if (active and user.role == "worker" and is_assignee)
            else None
        )

        # 接单前网格员不显示老人真实姓名，仅显示社区/等级/原因
        show_elder_name = user.role in ("elder", "family") or (user.role == "worker" and is_assignee and active)

        req_name = self._user_map[task.requested_by].name if task.requested_by in self._user_map else None
        assignee_name = self._user_map[task.assignee_id].name if task.assignee_id in self._user_map else None
        alert_lvl = alert.level if alert is not None else 0
        alert_rsn = list(alert.reason) if alert is not None else []
        task_status = (
            "closed" if task.end_time is not None else ("accepted" if task.assignee_id is not None else "pending")
        )
        return AssistTaskOut(
            task_id=task.task_id,
            alert_id=task.alert_id,
            elder_id=task.elder_id,
            elder_name=elder.name if show_elder_name else None,
            community=task.community,
            alert_level=alert_lvl,
            alert_reason=alert_rsn,
            level=alert_lvl,
            reasons=alert_rsn,
            status=task_status,
            requested_by=task.requested_by,
            requested_by_name=req_name,
            assignee_id=task.assignee_id,
            assignee_name=assignee_name,
            candidate_ids=list(task.candidate_ids),
            created_at=task.created_at,
            accepted_at=task.accepted_at,
            end_time=task.end_time,
            result=task.result,
            is_candidate=is_candidate,
            is_assignee=is_assignee,
            elder_latest=elder_latest,
            guidance=guidance,
        )

    def _record_history(
        self,
        alert: _AlertRecord,
        changed_at: datetime,
        action: str,
        actor_id: int | None,
        note: str | None = None,
    ) -> None:
        self._alert_history.append(
            _AlertHistoryRecord(
                history_id=self._next_history_id,
                alert_id=alert.alert_id,
                changed_at=changed_at,
                level=alert.level,
                reason=list(alert.reason),
                action=action,
                actor_id=actor_id,
                note=note,
            )
        )
        self._next_history_id += 1

    def _create_assist_task_internal(
        self,
        alert: _AlertRecord,
        requested_by: int | None,
        created_at: datetime,
    ) -> _TaskRecord | None:
        """创建协助任务并选取同社区最近 2 名值班网格员。"""
        existing = self._get_active_task_for_alert(alert.alert_id)
        if existing is not None:
            return existing

        ref_geom = self._latest_state.geom or alert.geom
        if ref_geom is None:
            self._record_history(alert, created_at, "dispatch_skipped", requested_by, "无可用定位，无法自动派单")
            return None

        elder = self._elders[alert.elder_id]
        on_duty_workers: list[tuple[float, int]] = []
        for uid, wloc in self._worker_locations.items():
            user = self._user_map.get(uid)
            if user is None or user.role != "worker" or user.community != elder.community or not wloc.on_duty:
                continue
            dist = float(wloc.geom.distance(ref_geom))
            on_duty_workers.append((dist, uid))

        if not on_duty_workers:
            self._record_history(alert, created_at, "dispatch_skipped", requested_by, "同社区无值班网格员")
            return None

        on_duty_workers.sort(key=lambda item: (item[0], item[1]))
        candidate_ids = [uid for _, uid in on_duty_workers[:TASK_CANDIDATE_COUNT]]

        task = _TaskRecord(
            task_id=self._next_task_id,
            alert_id=alert.alert_id,
            elder_id=alert.elder_id,
            community=elder.community,
            requested_by=requested_by,
            assignee_id=None,
            created_at=created_at,
            candidate_ids=candidate_ids,
        )
        self._next_task_id += 1
        self._tasks.append(task)
        candidate_names = "、".join(self._user_map[uid].name for uid in candidate_ids)
        dispatch_note = f"已向最近 {len(candidate_ids)} 名值班网格员派单：{candidate_names}"
        self._record_history(alert, created_at, "assist_dispatched", requested_by, dispatch_note)
        return task

    def _upsert_alert_for_reasons(
        self,
        elder_id: int,
        reasons: list[str],
        geom: Point | None,
        timestamp: datetime,
        actor_id: int | None = None,
        note: str | None = None,
    ) -> tuple[int | None, int | None]:
        """维护同一老人单条活动告警的创建/升级及三级自动协助。"""
        if not reasons:
            return None, None
        active = self._get_active_alert(elder_id)
        if active is None:
            dedup_reasons = list(dict.fromkeys(reasons))
            level = compute_alert_level(dedup_reasons) or 1
            alert = _AlertRecord(
                alert_id=self._next_alert_id,
                elder_id=elder_id,
                geom=geom,
                level=level,
                reason=dedup_reasons,
                status="open",
                created_at=timestamp,
                updated_at=timestamp,
            )
            self._next_alert_id += 1
            self._alerts.append(alert)
            self._record_history(alert, timestamp, "triggered", actor_id, note)
            task_id: int | None = None
            if level >= 3 and self._elders[elder_id].auto_assist_enabled:
                task = self._create_assist_task_internal(alert, requested_by=None, created_at=timestamp)
                task_id = task.task_id if task is not None else None
            return alert.alert_id, task_id

        merged = list(dict.fromkeys([*active.reason, *reasons]))
        new_level = max(active.level, compute_alert_level(merged) or active.level)
        if new_level == active.level and set(merged) == set(active.reason):
            if geom is not None:
                active.geom = geom
            active.updated_at = timestamp
            return None, None

        escalated = new_level > active.level
        active.level = new_level
        active.reason = merged
        if geom is not None:
            active.geom = geom
        active.updated_at = timestamp
        action = "escalated" if escalated else "updated"
        self._record_history(active, timestamp, action, actor_id, note)

        task_id = None
        if new_level >= 3 and self._elders[elder_id].auto_assist_enabled:
            task = self._create_assist_task_internal(active, requested_by=None, created_at=timestamp)
            task_id = task.task_id if task is not None else None
        return active.alert_id, task_id

    # ------------------------------------------------------------------
    # 定位入库与仿真内部方法（供 simulator 和 pytest 调用）
    # ------------------------------------------------------------------

    def _compute_log_metrics(
        self, point: Point, recorded_at: datetime
    ) -> tuple[bool | None, float | None, bool, float | None]:
        """计算单点到适用走廊、圆形围栏与危险区的空间指标。"""
        active_corridors = get_active_corridors(self._corridors, recorded_at)
        in_corridor: bool | None
        if active_corridors:
            in_corridor = any(c.geom is not None and c.geom.covers(point) for c in active_corridors)
            dist_corridor = min(float(c.geom.distance(point)) for c in active_corridors if c.geom is not None)
        else:
            in_corridor = None
            dist_corridor = None

        in_circle = float(self._home_point.distance(point)) <= self._radius
        dist_danger = min(float(z.geom.distance(point)) for z in self._danger_zones) if self._danger_zones else None
        return in_corridor, dist_corridor, in_circle, dist_danger

    def _append_valid_sample_and_eval(self, log: _LocationLog) -> tuple[int | None, int | None]:
        """将按序有效点纳入当前段并执行实时告警规则。"""
        in_familiar = is_in_familiar_places(log.geom, self._familiar_places)
        self._segment_valid_samples.append(
            TrackSample(
                recorded_at=log.recorded_at,
                point=log.geom,
                in_corridor=log.in_corridor,
                in_familiar_place=in_familiar,
                speed_mps=log.speed_mps,
            )
        )
        active_corridors = get_active_corridors(self._corridors, log.recorded_at)
        evaluation = evaluate_valid_point(self._segment_valid_samples, active_corridors, self._danger_zones)

        active_alert = self._get_active_alert(DEMO_ELDER_ID)
        if evaluation.reasons:
            return self._upsert_alert_for_reasons(
                DEMO_ELDER_ID,
                evaluation.reasons,
                log.geom,
                log.recorded_at,
            )

        # 仅一级偏离告警且连续 3 点回到走廊内时自动关闭
        if (
            active_alert is not None
            and active_alert.level == 1
            and set(active_alert.reason) == {"deviation"}
            and evaluation.auto_resolve_deviation
        ):
            active_alert.status = "closed"
            active_alert.updated_at = log.recorded_at
            self._record_history(
                active_alert,
                log.recorded_at,
                "auto_resolved",
                None,
                "连续 3 个有效点回到习惯走廊内，一级告警自动关闭",
            )
            return active_alert.alert_id, None

        return None, None

    async def ingest_location(
        self,
        point: Point,
        recorded_at: datetime,
        battery: int = 85,
        trip_id: int = DEMO_LIVE_TRIP_ID,
        received_at: datetime | None = None,
        is_demo_index: int | None = None,
    ) -> IngestOutcome:
        """按第 4.3 节两步触发器逻辑入库单个定位点。"""
        async with self._lock:
            if is_demo_index is not None:
                self._current_index = is_demo_index
                # 注入事件可能已推进时钟。仅调整预置回放点，普通迟到上报仍保留原时间。
                if self._current_sim_time is not None:
                    next_time = self._current_sim_time + timedelta(seconds=SIM_INTERVAL_SECONDS)
                    if recorded_at < next_time:
                        # 与 sw.demo_replay 一致，回到原路线时按最高 8 m/s 留出移动时间。
                        prev = self._latest_state.geom
                        distance = prev.distance(point) if prev is not None else 0.0
                        gap = max(SIM_INTERVAL_SECONDS, math.ceil(distance / 8))
                        recorded_at = self._current_sim_time + timedelta(seconds=gap)
            recv_at = received_at or recorded_at

            # 更新最后上报时间（待核与漂移点也计入设备在线）
            if self._latest_state.last_reported_at is None or recv_at > self._latest_state.last_reported_at:
                self._latest_state.last_reported_at = recv_at
            if self._current_sim_time is None or recorded_at > self._current_sim_time:
                self._current_sim_time = recorded_at

            is_late = self._latest_state.last_valid_at is not None and recorded_at < self._latest_state.last_valid_at
            in_corridor, dist_corridor, in_circle, dist_danger = self._compute_log_metrics(point, recorded_at)

            # 迟到点：仅保留历史，不覆盖最新位置，不复核旧点，不重放告警
            if is_late:
                late_log = _LocationLog(
                    binding_id=DEMO_DEVICE_ID,
                    trip_id=trip_id,
                    recorded_at=recorded_at,
                    received_at=recv_at,
                    geom=point,
                    battery=battery,
                    quality_flag="valid",
                    speed_mps=0.0,
                    distance_to_corridor_m=round(dist_corridor, 2) if dist_corridor is not None else None,
                    in_corridor=in_corridor,
                    in_circular_fence=in_circle,
                    distance_to_danger_m=round(dist_danger, 2) if dist_danger is not None else None,
                )
                self._location_logs.append(late_log)
                return IngestOutcome(log=late_log)

            alert_changed_id: int | None = None
            task_changed_id: int | None = None

            # 步骤 1：如果上一条仍为 pending，先按顺序复核
            if self._pending_log_index is not None and self._pre_jump_valid_log is not None:
                pending_log = self._location_logs[self._pending_log_index]
                pre_log = self._pre_jump_valid_log
                pending_flag, new_flag = review_pending_point(
                    pre_log.geom,
                    pre_log.recorded_at,
                    pending_log.geom,
                    pending_log.recorded_at,
                    point,
                    recorded_at,
                )
                pending_log.quality_flag = pending_flag
                if pending_flag == "valid":
                    self._latest_state.last_valid_at = pending_log.recorded_at
                    self._latest_state.geom = pending_log.geom
                    self._latest_state.battery = pending_log.battery
                    self._latest_state.quality_flag = "valid"
                    self._pre_jump_valid_log = pending_log
                self._pending_log_index = None

                speed = calculate_speed_mps(
                    self._pre_jump_valid_log.geom,
                    self._pre_jump_valid_log.recorded_at,
                    point,
                    recorded_at,
                )
                log = _LocationLog(
                    binding_id=DEMO_DEVICE_ID,
                    trip_id=trip_id,
                    recorded_at=recorded_at,
                    received_at=recv_at,
                    geom=point,
                    battery=battery,
                    quality_flag=new_flag,
                    speed_mps=round(speed, 3),
                    distance_to_corridor_m=round(dist_corridor, 2) if dist_corridor is not None else None,
                    in_corridor=in_corridor,
                    in_circular_fence=in_circle,
                    distance_to_danger_m=round(dist_danger, 2) if dist_danger is not None else None,
                )
                self._location_logs.append(log)
                if new_flag == "valid":
                    self._latest_state.last_valid_at = log.recorded_at
                    self._latest_state.geom = log.geom
                    self._latest_state.battery = log.battery
                    self._latest_state.quality_flag = "valid"
                    self._disconnected = False
                    self._pre_jump_valid_log = log
                    alert_changed_id, task_changed_id = self._append_valid_sample_and_eval(log)
                elif new_flag == "pending":
                    self._pending_log_index = len(self._location_logs) - 1
                return IngestOutcome(log=log, alert_changed_id=alert_changed_id, task_changed_id=task_changed_id)

            # 常规初判
            prev_geom = self._latest_state.geom
            prev_time = self._latest_state.last_valid_at
            quality_flag, speed = classify_initial_quality(prev_geom, prev_time, point, recorded_at)
            log = _LocationLog(
                binding_id=DEMO_DEVICE_ID,
                trip_id=trip_id,
                recorded_at=recorded_at,
                received_at=recv_at,
                geom=point,
                battery=battery,
                quality_flag=quality_flag,
                speed_mps=round(speed, 3),
                distance_to_corridor_m=round(dist_corridor, 2) if dist_corridor is not None else None,
                in_corridor=in_corridor,
                in_circular_fence=in_circle,
                distance_to_danger_m=round(dist_danger, 2) if dist_danger is not None else None,
            )
            self._location_logs.append(log)

            if quality_flag == "pending":
                if prev_geom is not None and prev_time is not None:
                    self._pre_jump_valid_log = next(
                        (item for item in reversed(self._location_logs[:-1]) if item.quality_flag == "valid"),
                        None,
                    )
                    self._pending_log_index = len(self._location_logs) - 1
            else:
                self._latest_state.last_valid_at = log.recorded_at
                self._latest_state.geom = log.geom
                self._latest_state.battery = log.battery
                self._latest_state.quality_flag = "valid"
                self._disconnected = False
                self._pre_jump_valid_log = log
                alert_changed_id, task_changed_id = self._append_valid_sample_and_eval(log)

            return IngestOutcome(log=log, alert_changed_id=alert_changed_id, task_changed_id=task_changed_id)

    async def inject_drift_burst(self) -> IngestOutcome:
        """注入一次单点 GPS 跳出并回落（最终判定为 drift，不触发告警）。"""
        base_time = self._current_sim_time or self._trajectory[0].recorded_at
        base_pt = self._latest_state.geom or self._trajectory[0].point
        jump_pt = Point(base_pt.x + 220.0, base_pt.y + 180.0)
        return_pt = Point(base_pt.x + 2.0, base_pt.y + 1.0)
        await self.ingest_location(jump_pt, base_time + timedelta(seconds=SIM_INTERVAL_SECONDS))
        return await self.ingest_location(return_pt, base_time + timedelta(seconds=SIM_INTERVAL_SECONDS * 2))

    async def set_disconnected(self, offline: bool) -> None:
        """设置模拟断联状态，断联时清空规则累计段避免跨断联误判滞留。"""
        async with self._lock:
            self._disconnected = offline
            if offline:
                self._segment_valid_samples.clear()
                self._pending_log_index = None

    async def inject_return_corridor(self) -> list[IngestOutcome]:
        """连续写入 3 个位于公园走廊内的有效点，测试一级告警 auto_resolved。"""
        base_time = self._current_sim_time or self._trajectory[0].recorded_at
        corridor_pt = self._home_point
        outcomes: list[IngestOutcome] = []
        # 先确保与当前位置之间不超过漂移速度阈值，分步返回
        distance = self._latest_state.geom.distance(corridor_pt) if self._latest_state.geom else 0
        for i in range(1, 4):
            ts = base_time + timedelta(seconds=distance / 5 + i * 10)
            outcomes.append(await self.ingest_location(corridor_pt, ts))
        return outcomes

    def get_simulation_snapshot(self, status: str, speed: float, current_index: int) -> dict[str, Any]:
        """构造当前仿真状态快照 dict。"""
        last_log = self._location_logs[-1] if self._location_logs else None
        active_alert = self._get_active_alert(DEMO_ELDER_ID)
        dist_home = (
            round(float(self._latest_state.geom.distance(self._home_point)), 2)
            if self._latest_state.geom is not None
            else None
        )
        return {
            "status": status,
            "speed": speed,
            "current_index": max(0, current_index),
            "total_points": len(self._trajectory),
            "sim_time": self._current_sim_time or self._trajectory[0].recorded_at,
            "offline": self._disconnected,
            "last_reported_at": self._latest_state.last_reported_at,
            "in_corridor": last_log.in_corridor if last_log is not None else None,
            "in_circular_fence": last_log.in_circular_fence if last_log is not None else None,
            "distance_to_corridor_m": last_log.distance_to_corridor_m if last_log is not None else None,
            "distance_to_danger_m": last_log.distance_to_danger_m if last_log is not None else None,
            "distance_to_home_m": dist_home,
            "circular_fence_area_m2": round(self._circular_fence_area_m2, 2),
            "corridor_area_m2": round(self._corridor_area_m2, 2),
            "active_alert_level": active_alert.level if active_alert is not None else None,
        }

    # ------------------------------------------------------------------
    # 对外 Repository 接口实现
    # ------------------------------------------------------------------

    async def list_users(self) -> list[DemoUserOut]:
        """列出全部演示账号。"""
        return list(self._users)

    async def get_user_effective_permissions(self, user: DemoUserOut) -> list[str]:
        """返回用户在前端展示用的有效权限标签。"""
        perms: list[str] = []
        if user.role == "elder":
            return ["location", "tracks", "alert", "assist", "health", "manage_access", "sos"]
        if user.role == "family":
            for scope in ("location", "alert", "assist", "health"):
                if self._has_active_grant(user.user_id, DEMO_ELDER_ID, scope):
                    perms.append(scope)
                    if scope == "location":
                        perms.append("tracks")
            return perms
        if user.role == "worker":
            perms.append("view_invited_tasks")
            if self._is_active_assignee(user.user_id, DEMO_ELDER_ID):
                perms.append("view_assigned_latest_location")
            return perms
        if user.role == "admin":
            return ["manage_users", "manage_devices", "manage_public_map"]
        return perms

    async def list_elders(self, user: DemoUserOut) -> list[ElderSummaryOut]:
        """按角色返回可见老人列表。"""
        result: list[ElderSummaryOut] = []
        for elder in self._elders.values():
            if (
                user.role == "elder"
                and elder.user_id == user.user_id
                or user.role == "family"
                and (
                    self._has_active_grant(user.user_id, elder.elder_id, "location")
                    or self._has_active_grant(user.user_id, elder.elder_id, "alert")
                    or self._has_active_grant(user.user_id, elder.elder_id, "assist")
                    or self._has_active_grant(user.user_id, elder.elder_id, "health")
                )
                or user.role == "worker"
                and self._is_active_assignee(user.user_id, elder.elder_id)
                or user.role == "admin"
            ):
                result.append(self._build_elder_summary(elder))
        return result

    async def get_elder_overview(self, user: DemoUserOut, elder_id: int) -> ElderOverviewOut:
        """获取老人总览（严格按角色与实时授权裁剪）。"""
        elder = self._get_elder_or_404(elder_id)
        perms = self._build_permissions(user, elder_id)
        latest_state = self._build_latest_state_out() if perms.can_view_location else None

        # 无个人空间权限者不暴露个人走廊和常去地点
        show_personal_space = perms.can_view_location or perms.can_view_tracks
        corridors = self._build_corridor_fc() if show_personal_space else GeoJSONFeatureCollection()
        familiar = self._build_familiar_places_fc() if show_personal_space else GeoJSONFeatureCollection()

        active_alert_raw = self._get_active_alert(elder_id)
        active_alert: AlertOut | None = None
        if active_alert_raw is not None:
            if self._can_view_alerts(user, elder_id):
                active_alert = self._build_alert_out(active_alert_raw, include_geom=perms.can_view_location)
            elif user.role == "worker":
                linked_task = self._get_active_task_for_alert(active_alert_raw.alert_id)
                if linked_task is not None and (
                    self._is_task_candidate(user.user_id, linked_task) or linked_task.assignee_id == user.user_id
                ):
                    active_alert = self._build_alert_out(active_alert_raw, include_geom=perms.can_view_location)

        active_task_raw = self._get_active_task_for_elder(elder_id)
        active_task: AssistTaskOut | None = None
        if active_task_raw is not None and (
            (user.role in ("elder", "family") and (perms.can_request_assist or self._can_view_alerts(user, elder_id)))
            or (
                user.role == "worker"
                and (
                    self._is_task_candidate(user.user_id, active_task_raw)
                    or active_task_raw.assignee_id == user.user_id
                )
            )
        ):
            active_task = self._build_task_out(user, active_task_raw)

        circular_fence = (
            CircularFenceOut(
                center=metric_point_to_geojson(self._home_point),
                radius_m=self._radius,
                area_m2=round(self._circular_fence_area_m2, 2),
            )
            if (show_personal_space and user.role in ("elder", "family"))
            else None
        )

        corridor_area_m2 = 0.0
        in_corridor_val: bool | None = None
        in_circle_val: bool | None = None
        dist_corridor_val: float | None = None
        dist_danger_val: float | None = None
        dist_home_val: float | None = None
        if show_personal_space and user.role in ("elder", "family"):
            from shapely.ops import unary_union

            valid_geoms = [c.geom for c in self._corridors if c.geom is not None and not c.geom.is_empty]
            if valid_geoms:
                corridor_area_m2 = round(float(unary_union(valid_geoms).area), 2)
            last_valid = next((log for log in reversed(self._location_logs) if log.quality_flag == "valid"), None)
            if last_valid is not None:
                in_corridor_val = last_valid.in_corridor
                in_circle_val = last_valid.in_circular_fence
                dist_corridor_val = last_valid.distance_to_corridor_m
                dist_danger_val = last_valid.distance_to_danger_m
                dist_home_val = round(float(self._home_point.distance(last_valid.geom)), 2)

        return ElderOverviewOut(
            elder=self._build_elder_summary(elder),
            latest_state=latest_state,
            habit_corridors=corridors,
            corridor_area_m2=corridor_area_m2,
            in_corridor=in_corridor_val,
            in_circular_fence=in_circle_val,
            distance_to_corridor_m=dist_corridor_val,
            distance_to_danger_m=dist_danger_val,
            distance_to_home_m=dist_home_val,
            circular_fence=circular_fence,
            familiar_places=familiar,
            active_alert=active_alert,
            active_task=active_task,
            permissions=perms,
        )

    async def get_elder_tracks(
        self,
        user: DemoUserOut,
        elder_id: int,
        trip_id: int | None = None,
        limit: int = 500,
    ) -> TracksResponse:
        """获取轨迹点、连线与汇总；无权角色返回 403。"""
        self._get_elder_or_404(elder_id)
        if not self._can_view_tracks(user, elder_id):
            raise HTTPException(status_code=403, detail="当前角色或授权状态无权查看历史轨迹")

        logs = [log for log in self._location_logs if trip_id is None or log.trip_id == trip_id]
        logs = logs[-max(1, min(limit, 5000)) :]

        features: list[GeoJSONFeature] = []
        valid_coords: list[tuple[float, float]] = []
        valid_count = 0
        pending_count = 0
        drift_count = 0
        outside_corridor = 0
        outside_circle = 0

        for idx, log in enumerate(logs, start=1):
            if log.quality_flag == "valid":
                valid_count += 1
                valid_coords.append((log.geom.x, log.geom.y))
                if log.in_corridor is False:
                    outside_corridor += 1
                if not log.in_circular_fence:
                    outside_circle += 1
            elif log.quality_flag == "pending":
                pending_count += 1
            elif log.quality_flag == "drift":
                drift_count += 1

            features.append(
                GeoJSONFeature(
                    id=idx,
                    geometry=metric_point_to_geojson(log.geom),
                    properties={
                        "recorded_at": log.recorded_at.isoformat(),
                        "quality_flag": log.quality_flag,
                        "battery": log.battery,
                        "distance_to_corridor_m": log.distance_to_corridor_m,
                        "in_corridor": log.in_corridor,
                        "in_circular_fence": log.in_circular_fence,
                        "distance_to_danger_m": log.distance_to_danger_m,
                        "speed_mps": log.speed_mps,
                    },
                )
            )

        line_feature: GeoJSONFeature | None = None
        if len(valid_coords) >= 2:
            line_geom = LineString(valid_coords)
            line_feature = GeoJSONFeature(
                id="track-line",
                geometry=metric_geom_to_geojson(line_geom),
                properties={"trip_id": trip_id or DEMO_LIVE_TRIP_ID, "point_count": len(valid_coords)},
            )

        return TracksResponse(
            points=GeoJSONFeatureCollection(features=features),
            line=line_feature,
            summary=TrackSummaryOut(
                total_points=len(logs),
                valid_points=valid_count,
                pending_points=pending_count,
                drift_points=drift_count,
                outside_corridor_points=outside_corridor,
                outside_circular_fence_points=outside_circle,
                outside_corridor_count=outside_corridor,
                outside_circle_count=outside_circle,
                corridor_area_m2=round(self._corridor_area_m2, 2),
                circular_fence_area_m2=round(self._circular_fence_area_m2, 2),
            ),
        )

    async def get_map_layers(self, user: DemoUserOut) -> MapLayersResponse:
        """获取公共地图图层：危险区、步道与网格员位置。"""
        danger_features = [
            GeoJSONFeature(
                id=z.zone_id,
                geometry=metric_geom_to_geojson(z.geom),
                properties={
                    "zone_id": z.zone_id,
                    "name": z.name,
                    "zone_type": z.zone_type,
                    "is_forbidden": z.is_forbidden,
                },
            )
            for z in self._danger_zones
        ]
        walkway_features = [
            GeoJSONFeature(
                id=w.path_id,
                geometry=metric_geom_to_geojson(w.geom),
                properties={"path_id": w.path_id, "name": w.name},
            )
            for w in self._walkways
        ]
        worker_features: list[GeoJSONFeature] = []
        for uid, wloc in self._worker_locations.items():
            w_user = self._user_map[uid]
            # 医生不展示具体网格员轨迹无关，但管理员/家属/老人/网格员可见值班点
            if user.role == "worker" and uid != user.user_id:
                continue
            worker_features.append(
                GeoJSONFeature(
                    id=uid,
                    geometry=metric_point_to_geojson(wloc.geom),
                    properties={
                        "user_id": uid,
                        "name": w_user.name,
                        "community": w_user.community,
                        "on_duty": wloc.on_duty,
                        "recorded_at": wloc.recorded_at.isoformat(),
                    },
                )
            )
        return MapLayersResponse(
            danger_zones=GeoJSONFeatureCollection(features=danger_features),
            walkways=GeoJSONFeatureCollection(features=walkway_features),
            workers=GeoJSONFeatureCollection(features=worker_features),
        )

    async def create_familiar_place(
        self,
        user: DemoUserOut,
        elder_id: int,
        payload: FamiliarPlaceCreate,
    ) -> FamiliarPlaceOut:
        """新增常去地点（获授权家属）。"""
        self._get_elder_or_404(elder_id)
        if user.role != "family" or not (
            self._has_active_grant(user.user_id, elder_id, "location")
            or self._has_active_grant(user.user_id, elder_id, "assist")
        ):
            raise HTTPException(status_code=403, detail="仅获授权家属可新增常去地点")

        geom = lonlat_to_metric(payload.lon, payload.lat)
        place_id = self._next_place_id
        self._next_place_id += 1
        spec = FamiliarPlaceSpec(place_id, payload.name, payload.place_type, geom, payload.radius_m)
        self._familiar_places.append(spec)
        self._familiar_place_owners[place_id] = user.user_id
        return FamiliarPlaceOut(
            place_id=place_id,
            elder_id=elder_id,
            name=payload.name,
            place_type=payload.place_type,
            radius_m=payload.radius_m,
            created_by=user.user_id,
            geom=metric_point_to_geojson(geom),
        )

    async def delete_familiar_place(self, user: DemoUserOut, place_id: int) -> None:
        """删除自建常去地点。"""
        owner = self._familiar_place_owners.get(place_id)
        if owner is None:
            raise HTTPException(status_code=404, detail=f"未找到常去地点: {place_id}")
        if user.role != "family" or owner != user.user_id:
            raise HTTPException(status_code=403, detail="仅创建人（家属）可删除自建常去地点")
        self._familiar_places = [p for p in self._familiar_places if p.place_id != place_id]
        self._familiar_place_owners.pop(place_id, None)

    async def update_elder_settings(
        self,
        user: DemoUserOut,
        elder_id: int,
        auto_assist_enabled: bool,
    ) -> ElderSummaryOut:
        """开关三级告警自动协助（仅老人本人）。"""
        elder = self._get_elder_or_404(elder_id)
        if user.role != "elder" or elder.user_id != user.user_id:
            raise HTTPException(status_code=403, detail="仅老人本人可修改自动协助设置")
        elder.auto_assist_enabled = auto_assist_enabled
        return self._build_elder_summary(elder)

    async def list_care_access(self, user: DemoUserOut, elder_id: int) -> list[CareAccessOut]:
        """查看授权记录（老人本人或家属查看本人授权）。"""
        elder = self._get_elder_or_404(elder_id)
        if user.role == "elder" and elder.user_id == user.user_id:
            grants = [g for g in self._access_grants if g.elder_id == elder_id]
        elif user.role == "family":
            grants = [g for g in self._access_grants if g.elder_id == elder_id and g.user_id == user.user_id]
        else:
            raise HTTPException(status_code=403, detail="无权查看照护授权记录")
        return [
            CareAccessOut(
                elder_id=g.elder_id,
                user_id=g.user_id,
                user_name=self._user_map[g.user_id].name,
                user_role=self._user_map[g.user_id].role,
                scope=g.scope,
                valid_from=g.valid_from,
                valid_until=g.valid_until,
            )
            for g in grants
        ]

    async def grant_care_access(
        self,
        user: DemoUserOut,
        elder_id: int,
        payload: CareAccessGrantCreate,
    ) -> CareAccessOut:
        """授予照护权限（仅老人本人）。"""
        elder = self._get_elder_or_404(elder_id)
        if user.role != "elder" or elder.user_id != user.user_id:
            raise HTTPException(status_code=403, detail="仅老人本人可授予照护权限")
        target = self._user_map.get(payload.user_id)
        if target is None:
            raise HTTPException(status_code=404, detail=f"未找到目标用户: {payload.user_id}")
        if target.role != "family":
            raise HTTPException(422, "仅可向家属账号授予照护权限")
        valid_from = payload.valid_from or self._current_sim_time or self._trajectory[0].recorded_at
        # 若已存在同一主键授权则更新有效期
        for grant in self._access_grants:
            if grant.elder_id == elder_id and grant.user_id == payload.user_id and grant.scope == payload.scope:
                grant.valid_from = valid_from
                grant.valid_until = payload.valid_until
                return CareAccessOut(
                    elder_id=elder_id,
                    user_id=target.user_id,
                    user_name=target.name,
                    user_role=target.role,
                    scope=payload.scope,
                    valid_from=grant.valid_from,
                    valid_until=grant.valid_until,
                )
        new_grant = _AccessGrant(
            elder_id=elder_id,
            user_id=target.user_id,
            scope=payload.scope,
            valid_from=valid_from,
            valid_until=payload.valid_until,
        )
        self._access_grants.append(new_grant)
        return CareAccessOut(
            elder_id=elder_id,
            user_id=target.user_id,
            user_name=target.name,
            user_role=target.role,
            scope=payload.scope,
            valid_from=new_grant.valid_from,
            valid_until=new_grant.valid_until,
        )

    async def revoke_care_access(
        self,
        user: DemoUserOut,
        elder_id: int,
        target_user_id: int,
        scope: AccessScope,
    ) -> None:
        """撤销照护权限（仅老人本人），立即生效。"""
        elder = self._get_elder_or_404(elder_id)
        if user.role != "elder" or elder.user_id != user.user_id:
            raise HTTPException(status_code=403, detail="仅老人本人可撤销照护权限")
        before = len(self._access_grants)
        self._access_grants = [
            g
            for g in self._access_grants
            if not (g.elder_id == elder_id and g.user_id == target_user_id and g.scope == scope)
        ]
        if len(self._access_grants) == before:
            raise HTTPException(status_code=404, detail="未找到对应授权记录")

    async def list_alerts(self, user: DemoUserOut, elder_id: int | None = None) -> list[AlertOut]:
        """按权限查询告警列表。"""
        results: list[AlertOut] = []
        for alert in reversed(self._alerts):
            if elder_id is not None and alert.elder_id != elder_id:
                continue
            if self._can_view_alerts(user, alert.elder_id):
                results.append(
                    self._build_alert_out(alert, include_geom=self._can_view_elder_latest(user, alert.elder_id))
                )
            elif user.role == "worker":
                task = self._get_active_task_for_alert(alert.alert_id)
                if task is not None and (
                    self._is_task_candidate(user.user_id, task) or task.assignee_id == user.user_id
                ):
                    results.append(
                        self._build_alert_out(alert, include_geom=self._can_view_elder_latest(user, alert.elder_id))
                    )
        return results

    async def get_alert_history(self, user: DemoUserOut, alert_id: int) -> list[AlertHistoryOut]:
        """查询告警时间线。"""
        alert = self._get_alert_by_id(alert_id)
        if alert is None:
            raise HTTPException(status_code=404, detail=f"未找到告警: {alert_id}")
        allowed = self._can_view_alerts(user, alert.elder_id)
        if not allowed and user.role == "worker":
            task = next((t for t in self._tasks if t.alert_id == alert_id), None)
            if task is not None and (self._is_task_candidate(user.user_id, task) or task.assignee_id == user.user_id):
                allowed = True
        if not allowed:
            raise HTTPException(status_code=403, detail="无权查看该告警时间线")

        records = [h for h in self._alert_history if h.alert_id == alert_id]
        return [
            AlertHistoryOut(
                history_id=h.history_id,
                alert_id=h.alert_id,
                changed_at=h.changed_at,
                level=h.level,
                reason=list(h.reason),
                action=h.action,
                actor_id=h.actor_id,
                actor_name=self._user_map[h.actor_id].name if h.actor_id in self._user_map else "系统",
                note=h.note,
            )
            for h in records
        ]

    async def confirm_safe(self, user: DemoUserOut, alert_id: int) -> AlertOut:
        """确认平安：关闭告警并同步结束任务，立即收回网格员位置可见性。"""
        async with self._lock:
            alert = self._get_alert_by_id(alert_id)
            if alert is None:
                raise HTTPException(status_code=404, detail=f"未找到告警: {alert_id}")
            if not self._can_confirm_safe(user, alert.elder_id):
                raise HTTPException(status_code=403, detail="无权确认平安")
            if alert.status == "closed":
                return self._build_alert_out(alert, include_geom=self._can_view_elder_latest(user, alert.elder_id))

            now = self._current_sim_time or self._trajectory[0].recorded_at
            alert.status = "closed"
            alert.updated_at = now
            self._record_history(alert, now, "confirm_safe", user.user_id, f"{user.name}已确认平安")

            active_task = self._get_active_task_for_alert(alert.alert_id)
            if active_task is not None:
                active_task.end_time = now
                if not active_task.result:
                    active_task.result = f"{user.name}确认平安，任务关闭"
                self._record_history(alert, now, "task_closed", user.user_id, "协助任务已结束，位置共享已收回")

            return self._build_alert_out(alert, include_geom=self._can_view_elder_latest(user, alert.elder_id))

    async def list_health_events(self, user: DemoUserOut, elder_id: int) -> list[HealthEventOut]:
        """查询健康与设备事件（不含位置坐标）。"""
        self._get_elder_or_404(elder_id)
        if not self._can_view_health(user, elder_id):
            raise HTTPException(status_code=403, detail="无权查看健康事件记录")
        events = [e for e in reversed(self._health_events) if e.elder_id == elder_id]
        return [
            HealthEventOut(
                event_id=e.event_id,
                binding_id=e.binding_id,
                elder_id=e.elder_id,
                recorded_at=e.recorded_at,
                event_type=e.event_type,
                value=e.value,
                note=e.note,
            )
            for e in events
        ]

    async def trigger_device_event(
        self,
        user: DemoUserOut | None,
        elder_id: int,
        event_type: str,
        recorded_at: datetime | None = None,
        note: str | None = None,
    ) -> AlertOut:
        """触发 SOS 或跌倒事件（不等待定位，立即升为三级告警）。"""
        async with self._lock:
            elder = self._get_elder_or_404(elder_id)
            if user is not None and (user.role != "elder" or elder.user_id != user.user_id):
                raise HTTPException(status_code=403, detail="仅老人本人设备可主动上报 SOS/跌倒事件")
            ts = recorded_at or self._current_sim_time or self._trajectory[0].recorded_at
            label = "一键 SOS 求助" if event_type == "sos" else "检测到跌倒"
            self._health_events.append(
                _HealthEventRecord(
                    event_id=self._next_event_id,
                    binding_id=elder.device_id,
                    elder_id=elder_id,
                    recorded_at=ts,
                    event_type=event_type,
                    value=1.0,
                    note=note or label,
                )
            )
            self._next_event_id += 1

            alert_id, _ = self._upsert_alert_for_reasons(
                elder_id,
                [event_type],
                self._latest_state.geom,
                ts,
                actor_id=user.user_id if user is not None else elder.user_id,
                note=note or label,
            )
            alert = self._get_alert_by_id(alert_id) if alert_id is not None else self._get_active_alert(elder_id)
            assert alert is not None
            include_geom = user is not None and self._can_view_elder_latest(user, elder_id)
            return self._build_alert_out(alert, include_geom=include_geom)

    async def list_tasks(self, user: DemoUserOut, *, alert_id: int | None = None) -> list[AssistTaskOut]:
        """按角色过滤协助任务列表。"""
        results: list[AssistTaskOut] = []
        for task in reversed(self._tasks):
            if alert_id is not None and task.alert_id != alert_id:
                continue
            if user.role == "worker":
                if not (self._is_task_candidate(user.user_id, task) or task.assignee_id == user.user_id):
                    continue
                results.append(self._build_task_out(user, task))
            elif user.role in ("elder", "family") and (
                self._can_request_assist(user, task.elder_id) or self._can_view_alerts(user, task.elder_id)
            ):
                results.append(self._build_task_out(user, task))
            # 系统管理员不可见协助任务
        return results

    def _apply_worker_offset(
        self, uid: int, wloc: _WorkerLocationRecord, offset_s: float, now_ts: datetime
    ) -> None:
        road_idx, init_prog, init_fwd = self._worker_initial_patrol[uid]
        road = self._patrol_roads[road_idx]
        length = max(1.0, float(road.length))
        s0 = init_prog * length if init_fwd else (2.0 * length - init_prog * length)
        s = (s0 + wloc.speed_mps * max(0.0, offset_s)) % (2.0 * length)
        if s <= length:
            prog = s / length
            fwd = True
        else:
            prog = (2.0 * length - s) / length
            fwd = False
        p_pos = road.interpolate(prog, normalized=True)
        p_a = road.interpolate(max(0.0, prog - 0.05) if fwd else min(1.0, prog + 0.05), normalized=True)
        p_b = road.interpolate(min(1.0, prog + 0.05) if fwd else max(0.0, prog - 0.05), normalized=True)
        wloc.progress = prog
        wloc.forward = fwd
        wloc.heading_deg = round(azimuth_deg(p_a, p_b), 1)
        wloc.geom = Point(float(p_pos.x), float(p_pos.y))
        wloc.recorded_at = now_ts
        self._worker_elapsed_s[uid] = max(0.0, offset_s)

    def sync_workers_to_time(
        self, sim_time: datetime | None, skip_user_ids: list[int] | None = None
    ) -> None:
        """按演示时间轴（相对 08:00:00 的秒数）确定性定位在岗网格员位置（支持前进/后退/重置）。"""
        skip = set(skip_user_ids or [])
        start_ts = datetime.combine(date.fromisoformat(SIM_DATE_STR), SIM_START_TIME, tzinfo=BEIJING_TZ)
        target_ts = sim_time or start_ts
        offset_s = max(0.0, min(86400.0, (target_ts - start_ts).total_seconds()))
        for uid, wloc in self._worker_locations.items():
            if not wloc.on_duty or uid in skip:
                continue
            self._apply_worker_offset(uid, wloc, offset_s, target_ts)

    def tick_workers(self, step_seconds: float = 10.0, skip_user_ids: list[int] | None = None) -> None:
        """沿真实陆地道路折线平滑推进在岗网格员位置。"""
        skip = set(skip_user_ids or [])
        now_ts = self._current_sim_time or self._trajectory[0].recorded_at
        for uid, wloc in self._worker_locations.items():
            if not wloc.on_duty or uid in skip:
                continue
            next_elapsed = self._worker_elapsed_s.get(uid, 0.0) + max(0.0, step_seconds)
            self._apply_worker_offset(uid, wloc, next_elapsed, now_ts)

    async def trigger_assist_alert(self, elder_id: int = DEMO_ELDER_ID) -> dict[str, Any]:
        """触发普通求助（2 级告警并派单，不强制打车送医）。"""
        async with self._lock:
            elder = self._get_elder_or_404(elder_id)
            ts = self._current_sim_time or self._trajectory[0].recorded_at
            geom = self._latest_state.geom or self._home_point
            alert_id, task_id = self._upsert_alert_for_reasons(
                elder_id, ["assist"], geom, ts, actor_id=elder.user_id, note="老人发起普通求助"
            )
            active = self._get_active_alert(elder_id)
            if active is not None and task_id is None:
                task = self._create_assist_task_internal(active, requested_by=elder.user_id, created_at=ts)
                task_id = task.task_id if task is not None else None
            return {"alert_id": alert_id or (active.alert_id if active else None), "task_id": task_id}

    def set_elder_and_worker_pos(
        self,
        elder_xy: tuple[float, float] | None,
        worker_id: int | None,
        worker_xy: tuple[float, float] | None,
        step_seconds: float = 10.0,
    ) -> datetime:
        """救援护送/打车阶段直接更新老人与指派网格员位置。"""
        base = self._current_sim_time or self._trajectory[0].recorded_at
        new_ts = base + timedelta(seconds=max(0.0, step_seconds))
        self._current_sim_time = new_ts
        self._disconnected = False
        if elder_xy is not None:
            self._latest_state.geom = Point(elder_xy[0], elder_xy[1])
            self._latest_state.last_reported_at = new_ts
            self._latest_state.last_valid_at = new_ts
            self._latest_state.quality_flag = "valid"
        if worker_id is not None and worker_xy is not None and worker_id in self._worker_locations:
            wloc = self._worker_locations[worker_id]
            wloc.geom = Point(worker_xy[0], worker_xy[1])
            wloc.recorded_at = new_ts
        return new_ts

    def fetch_rescue_context(
        self,
        assist_type: Literal["normal", "sos"],
        preferred_worker_id: int | None = None,
    ) -> dict[str, Any] | None:
        """构建 mock 模式下的救援上下文（最近网格员 + 家/最近杭州医院）。"""
        elder_pt = self._latest_state.geom or self._home_point
        elder_xy = (float(elder_pt.x), float(elder_pt.y))
        chosen = self._worker_locations.get(preferred_worker_id) if preferred_worker_id is not None else None
        if chosen is None:
            candidates = [w for w in self._worker_locations.values() if w.on_duty]
            if not candidates:
                return None
            chosen = min(candidates, key=lambda w: w.geom.distance(elder_pt))
        worker_xy = (float(chosen.geom.x), float(chosen.geom.y))
        worker_name = self._user_map[chosen.user_id].name

        dest_type: Literal["home", "hospital"]
        if assist_type == "sos":
            dest_type = "hospital"
            elon, elat = metric_to_lonlat(*elder_xy)
            nearest = query_local_nearest_hospitals(elon, elat, 1, emergency_only=True)
            if nearest:
                dest_name = nearest[0].name
                dpt = lonlat_to_metric(nearest[0].lon, nearest[0].lat)
                dest_xy = (float(dpt.x), float(dpt.y))
            else:
                dest_name = "附近医院"
                dest_xy = (elder_xy[0] + 1500.0, elder_xy[1] + 900.0)
        else:
            dest_type = "home"
            dest_name = self._familiar_places[0].name if self._familiar_places else "家中"
            dest_xy = (float(self._home_point.x), float(self._home_point.y))

        approach_route = compute_local_road_route(DEMO_COMMUNITY, worker_xy, elder_xy, mode="walk")
        transport_route = compute_local_road_route(
            DEMO_COMMUNITY, elder_xy, dest_xy, mode="drive" if assist_type == "sos" else "walk"
        )

        return {
            "elder_xy": elder_xy,
            "worker_id": chosen.user_id,
            "worker_name": worker_name,
            "worker_xy": worker_xy,
            "destination_type": dest_type,
            "destination_name": dest_name,
            "destination_xy": dest_xy,
            "approach_route": approach_route,
            "transport_route": transport_route,
        }

    async def get_nearby_workers(
        self,
        user: DemoUserOut,
        elder_id: int,
        *,
        radius_m: float = DEFAULT_NEARBY_RADIUS_M,
        force: bool = False,
        assigned_worker_id: int | None = None,
    ) -> NearbyWorkersResponse:
        """查询 mock 模式下老人周边网格员（含 30 秒缓存窗口）。"""
        self._get_elder_or_404(elder_id)
        if user.role == "family" and not (
            self._has_active_grant(user.user_id, elder_id, "location")
            or self._has_active_grant(user.user_id, elder_id, "alert")
            or self._has_active_grant(user.user_id, elder_id, "assist")
        ):
            raise HTTPException(status_code=403, detail="无权查看该老人周边网格员")
        if user.role == "elder" and user.elder_id != elder_id:
            raise HTTPException(status_code=403, detail="仅可查看本人周边网格员")
        if user.role == "worker" and not self._is_active_assignee(user.user_id, elder_id):
            raise HTTPException(status_code=403, detail="仅接单期间可查看该老人周边网格员")
        if user.role == "admin":
            raise HTTPException(status_code=403, detail="管理员无权查看老人周边位置")

        can_live_loc = self._can_view_elder_latest(user, elder_id)
        cache_key = (elder_id, int(round(radius_m)), assigned_worker_id, can_live_loc)
        now_mono = monotonic_time.monotonic()
        cached = self._nearby_cache.get(cache_key)
        if not force and cached is not None:
            cached_at, cached_resp = cached
            elapsed = now_mono - cached_at
            if elapsed < NEARBY_REFRESH_SECONDS:
                secs_left = max(1, int(math.ceil(NEARBY_REFRESH_SECONDS - elapsed)))
                return cached_resp.model_copy(update={"next_refresh_seconds": secs_left})

        # 网格员巡逻位置仅由 main.py 的 1 Hz 调度器在播放运行期间推进；查询接口保持只读，避免静止状态偷动或 2x 叠加位移
        origin = (self._latest_state.geom or self._home_point) if can_live_loc else self._home_point
        elon, elat = metric_to_lonlat(float(origin.x), float(origin.y))
        items: list[NearbyWorkerItem] = []
        for uid, wloc in self._worker_locations.items():
            dist = float(wloc.geom.distance(origin))
            is_assigned = assigned_worker_id is not None and uid == assigned_worker_id
            if dist <= radius_m or is_assigned:
                wlon, wlat = metric_to_lonlat(float(wloc.geom.x), float(wloc.geom.y))
                u = self._user_map[uid]
                items.append(
                    NearbyWorkerItem(
                        user_id=uid,
                        name=u.name,
                        community=u.community,
                        on_duty=wloc.on_duty,
                        lon=round(wlon, 6),
                        lat=round(wlat, 6),
                        distance_m=round(dist, 1),
                        recorded_at=wloc.recorded_at,
                        heading_deg=wloc.heading_deg,
                        assigned=is_assigned,
                    )
                )
        items.sort(key=lambda w: (not w.assigned, w.distance_m))
        now_dt = datetime.now().astimezone()
        resp = NearbyWorkersResponse(
            elder_id=elder_id,
            elder_lon=round(elon, 6),
            elder_lat=round(elat, 6),
            radius_m=radius_m,
            computed_at=now_dt,
            next_refresh_at=now_dt + timedelta(seconds=NEARBY_REFRESH_SECONDS),
            next_refresh_seconds=NEARBY_REFRESH_SECONDS,
            refresh_interval_seconds=NEARBY_REFRESH_SECONDS,
            workers=items,
        )
        self._nearby_cache[cache_key] = (now_mono, resp)
        return resp

    async def get_hospitals_in_bbox(
        self,
        _user: DemoUserOut,
        west: float,
        south: float,
        east: float,
        north: float,
        zoom: int,
    ) -> GeoJSONFeatureCollection:
        return query_local_hospitals_bbox(west, south, east, north, zoom)

    async def get_nearest_hospitals(
        self,
        _user: DemoUserOut,
        *,
        elder_id: int | None = None,
        lon: float | None = None,
        lat: float | None = None,
        limit: int = 3,
        emergency_only: bool = False,
    ) -> NearestHospitalsResponse:
        if (lon is None or lat is None) and elder_id is not None:
            origin = self._latest_state.geom or self._home_point
            lon, lat = metric_to_lonlat(float(origin.x), float(origin.y))
        if lon is None or lat is None:
            raise HTTPException(status_code=422, detail="请提供 elder_id 或经纬度坐标")
        return NearestHospitalsResponse(
            origin_lon=round(lon, 6),
            origin_lat=round(lat, 6),
            hospitals=query_local_nearest_hospitals(lon, lat, limit, emergency_only=emergency_only),
        )

    async def request_assist(self, user: DemoUserOut, alert_id: int) -> AssistTaskOut:
        """人工发起社区协助申请。"""
        async with self._lock:
            alert = self._get_alert_by_id(alert_id)
            if alert is None:
                raise HTTPException(status_code=404, detail=f"未找到告警: {alert_id}")
            if not self._can_request_assist(user, alert.elder_id):
                raise HTTPException(status_code=403, detail="无权为该告警申请社区协助")
            if alert.status == "closed":
                raise HTTPException(status_code=409, detail="该告警已关闭，无法派单")
            existing = self._get_active_task_for_alert(alert_id)
            if existing is not None:
                raise HTTPException(status_code=409, detail="该告警已有进行中的协助任务")

            now = self._current_sim_time or self._trajectory[0].recorded_at
            task = self._create_assist_task_internal(alert, requested_by=user.user_id, created_at=now)
            if task is None:
                raise HTTPException(status_code=409, detail="无可用定位或同社区无值班网格员")
            return self._build_task_out(user, task)

    async def _try_accept_locked(self, worker: DemoUserOut, task_id: int) -> AssistTaskOut:
        """在持有锁状态下原子尝试接单。"""
        task = self._get_task_by_id(task_id)
        if task is None:
            raise HTTPException(status_code=404, detail=f"未找到任务: {task_id}")
        if worker.role != "worker" or not self._is_task_candidate(worker.user_id, task):
            raise HTTPException(status_code=403, detail="仅受邀候选网格员可接单")
        if task.end_time is not None:
            raise HTTPException(status_code=409, detail="该任务已结束")
        if task.assignee_id is not None:
            raise HTTPException(status_code=409, detail="该任务已被其他网格员接单")

        now = self._current_sim_time or self._trajectory[0].recorded_at
        task.assignee_id = worker.user_id
        task.accepted_at = now
        alert = self._get_alert_by_id(task.alert_id)
        if alert is not None:
            guidance = self._build_guidance_for_worker(worker.user_id)
            note = f"{worker.name}已接单" + (f"：{guidance.summary_text}" if guidance is not None else "")
            self._record_history(alert, now, "task_accepted", worker.user_id, note)
        return self._build_task_out(worker, task)

    async def accept_task(self, user: DemoUserOut, task_id: int) -> AssistTaskOut:
        """原子抢单，保证同一任务仅有一名候选网格员接单成功。"""
        async with self._lock:
            return await self._try_accept_locked(user, task_id)

    async def concurrent_accept_demo(self, task_id: int) -> ConcurrentAcceptDemoResponse:
        """并发模拟受邀网格员抢单。"""

        async def _attempt(worker_id: int) -> AcceptResultItem:
            worker = self._user_map[worker_id]
            try:
                out = await self.accept_task(worker, task_id)
                summary = out.guidance.summary_text if out.guidance is not None else "接单成功"
                return AcceptResultItem(
                    user_id=worker.user_id,
                    name=worker.name,
                    status_code=200,
                    accepted=True,
                    message=summary,
                )
            except HTTPException as exc:
                return AcceptResultItem(
                    user_id=worker.user_id,
                    name=worker.name,
                    status_code=exc.status_code,
                    accepted=False,
                    message=str(exc.detail),
                )

        task = self._get_task_by_id(task_id)
        if task is None:
            raise HTTPException(404, "未找到任务")
        results = await asyncio.gather(*(_attempt(uid) for uid in task.candidate_ids))
        winner = next((item for item in results if item.accepted), None)
        return ConcurrentAcceptDemoResponse(
            task_id=task_id,
            winner_id=winner.user_id if winner is not None else None,
            winner_name=winner.name if winner is not None else None,
            results=list(results),
        )

    async def submit_task_feedback(self, user: DemoUserOut, task_id: int, result: str) -> AssistTaskOut:
        """接单人提交任务处置反馈。"""
        async with self._lock:
            task = self._get_task_by_id(task_id)
            if task is None:
                raise HTTPException(status_code=404, detail=f"未找到任务: {task_id}")
            if user.role != "worker" or task.assignee_id != user.user_id:
                raise HTTPException(status_code=403, detail="仅接单网格员可提交反馈")
            if task.end_time is not None:
                raise HTTPException(status_code=409, detail="任务已结束，无法修改反馈")
            if task.result == result:
                return self._build_task_out(user, task)
            task.result = result
            alert = self._get_alert_by_id(task.alert_id)
            if alert is not None:
                now = self._current_sim_time or self._trajectory[0].recorded_at
                self._record_history(alert, now, "feedback", user.user_id, f"{user.name}反馈：{result}")
            return self._build_task_out(user, task)

    async def build_sse_tick_payload(self, user_id: int, sim_state: dict[str, Any]) -> dict[str, Any]:
        """按订阅者实时权限裁剪 SSE tick 事件载荷。"""
        user = self._user_map.get(user_id)
        if user is None:
            return {"simulation": sim_state, "latest_state": None}
        can_loc = self._can_view_elder_latest(user, DEMO_ELDER_ID)
        latest_out = self._build_latest_state_out() if can_loc else None
        payload: dict[str, Any] = {
            "simulation": sim_state,
            "latest_state": latest_out.model_dump(mode="json") if latest_out is not None else None,
        }
        if not can_loc:
            # 对无位置权限的订阅者隐藏距离等空间泄露字段
            safe_sim = dict(sim_state)
            safe_sim["distance_to_corridor_m"] = None
            safe_sim["distance_to_danger_m"] = None
            safe_sim["distance_to_home_m"] = None
            payload["simulation"] = safe_sim
        return payload

    async def build_sse_alert_payload(self, user_id: int, alert_id: int) -> dict[str, Any] | None:
        """按订阅者实时权限构建 SSE alert 载荷。"""
        user = self._user_map.get(user_id)
        alert = self._get_alert_by_id(alert_id)
        if user is None or alert is None:
            return None
        if self._can_view_alerts(user, alert.elder_id):
            out = self._build_alert_out(alert, include_geom=self._can_view_elder_latest(user, alert.elder_id))
            return out.model_dump(mode="json")
        if user.role == "worker":
            task = next((t for t in self._tasks if t.alert_id == alert_id), None)
            if task is not None and (self._is_task_candidate(user.user_id, task) or task.assignee_id == user.user_id):
                out = self._build_alert_out(alert, include_geom=self._can_view_elder_latest(user, alert.elder_id))
                return out.model_dump(mode="json")
        return None

    async def build_sse_task_payload(self, user_id: int, task_id: int) -> dict[str, Any] | None:
        """按订阅者实时权限构建 SSE task 载荷。"""
        user = self._user_map.get(user_id)
        task = self._get_task_by_id(task_id)
        if user is None or task is None:
            return None
        if user.role == "worker" and (self._is_task_candidate(user.user_id, task) or task.assignee_id == user.user_id):
            return self._build_task_out(user, task).model_dump(mode="json")
        if user.role in ("elder", "family") and (
            self._can_request_assist(user, task.elder_id) or self._can_view_alerts(user, task.elder_id)
        ):
            return self._build_task_out(user, task).model_dump(mode="json")
        return None
