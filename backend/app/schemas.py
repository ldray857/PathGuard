"""Pydantic v2 数据契约与 GeoJSON 模型定义。"""

from datetime import datetime, time
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

UserRole = Literal["elder", "family", "worker", "admin"]
DataMode = Literal["mock", "postgres"]
AccessScope = Literal["location", "alert", "assist", "health"]
QualityFlag = Literal["valid", "pending", "drift"]
AlertStatus = Literal["open", "closed"]
SimulationStatus = Literal["idle", "running", "paused", "finished"]
SimulationAction = Literal["start", "pause", "resume", "reset", "step", "seek", "scene"]
InjectEventType = Literal["drift", "disconnect", "reconnect", "assist", "sos", "fall", "return_corridor"]
RescuePhase = Literal[
    "none", "waiting_worker", "escorting_home", "taxi_to_hospital", "completed_home", "arrived_hospital"
]
AssistType = Literal["none", "normal", "sos"]


class GeoJSONGeometry(BaseModel):
    """标准 GeoJSON 几何对象（坐标系为 EPSG:4326）。"""

    type: str
    coordinates: Any


class GeoJSONFeature(BaseModel):
    """标准 GeoJSON Feature 对象。"""

    type: Literal["Feature"] = "Feature"
    id: str | int | None = None
    geometry: GeoJSONGeometry
    properties: dict[str, Any] = Field(default_factory=dict)


class GeoJSONFeatureCollection(BaseModel):
    """标准 GeoJSON FeatureCollection 对象。"""

    type: Literal["FeatureCollection"] = "FeatureCollection"
    features: list[GeoJSONFeature] = Field(default_factory=list)


class HealthResponse(BaseModel):
    """健康检查响应。"""

    status: str = "ok"
    data_mode: DataMode


class DemoUserOut(BaseModel):
    """演示用户信息。"""

    user_id: int
    name: str
    role: UserRole
    community: str
    elder_id: int | None = None
    description: str
    switchable: bool = True


class MeResponse(BaseModel):
    """当前登录用户与权限信息。"""

    user: DemoUserOut
    permissions: list[str]
    data_mode: DataMode


class ElderSummaryOut(BaseModel):
    """老人列表项。"""

    elder_id: int
    user_id: int
    name: str
    community: str
    auto_assist_enabled: bool
    device_id: int
    device_status: str


class ElderPermissionsOut(BaseModel):
    """当前用户对指定老人的业务权限标志。"""

    can_view_location: bool
    can_view_tracks: bool
    can_view_health: bool
    can_confirm_safe: bool
    can_manage_access: bool
    can_request_assist: bool


class LatestStateOut(BaseModel):
    """老人最新定位与设备状态（坐标为 EPSG:4326）。"""

    last_reported_at: datetime | None = None
    last_valid_at: datetime | None = None
    geom: GeoJSONGeometry | None = None
    battery: int | None = None
    quality_flag: QualityFlag | None = None
    offline: bool = False


class CircularFenceOut(BaseModel):
    """对照用圆形电子围栏信息。"""

    center: GeoJSONGeometry
    radius_m: float
    area_m2: float


class AlertOut(BaseModel):
    """告警记录。"""

    alert_id: int
    elder_id: int
    elder_name: str
    geom: GeoJSONGeometry | None = None
    level: int
    reason: list[str]
    status: AlertStatus
    created_at: datetime
    updated_at: datetime
    task_id: int | None = None
    active_task_id: int | None = None


class AlertHistoryOut(BaseModel):
    """告警时间线记录。"""

    history_id: int
    alert_id: int
    changed_at: datetime
    level: int
    reason: list[str]
    action: str
    actor_id: int | None = None
    actor_name: str | None = None
    note: str | None = None


class GuidanceOut(BaseModel):
    """接单后向网格员提供的方向与最近步道指引。"""

    azimuth_deg: float
    direction_zh: str
    distance_m: float
    nearest_walkway_name: str
    distance_to_walkway_m: float
    nearest_walkway_point: GeoJSONGeometry
    walk_path: GeoJSONGeometry | None = None
    walk_path_m: float | None = None
    summary_text: str


class AssistTaskOut(BaseModel):
    """社区协助任务视图。"""

    task_id: int
    alert_id: int
    elder_id: int
    elder_name: str | None = None
    community: str
    alert_level: int
    alert_reason: list[str]
    level: int = 0
    reasons: list[str] = Field(default_factory=list)
    status: str = "pending"
    requested_by: int | None = None
    requested_by_name: str | None = None
    assignee_id: int | None = None
    assignee_name: str | None = None
    candidate_ids: list[int] = Field(default_factory=list)
    created_at: datetime
    accepted_at: datetime | None = None
    end_time: datetime | None = None
    result: str | None = None
    is_candidate: bool = False
    is_assignee: bool = False
    elder_latest: LatestStateOut | None = None
    guidance: GuidanceOut | None = None


class RescueStateOut(BaseModel):
    """求助/SOS 后的动态救援进度（坐标为 EPSG:4326）。"""

    phase: RescuePhase = "none"
    assist_type: AssistType = "none"
    worker_id: int | None = None
    worker_name: str | None = None
    worker_lon: float | None = None
    worker_lat: float | None = None
    destination_type: Literal["home", "hospital"] | None = None
    destination_name: str | None = None
    destination_lon: float | None = None
    destination_lat: float | None = None
    transport: Literal["walk", "taxi"] | None = None
    eta_seconds: int | None = None
    remaining_m: float | None = None
    route_coords: list[list[float]] = Field(default_factory=list)
    completed_at: datetime | None = None
    message: str | None = None


class NearbyWorkerItem(BaseModel):
    """周边网格员动态位置条目。"""

    user_id: int
    name: str
    community: str
    on_duty: bool
    lon: float
    lat: float
    distance_m: float
    recorded_at: datetime
    heading_deg: float = 0.0
    assigned: bool = False


class NearbyWorkersResponse(BaseModel):
    """周边 5km 网格员查询响应（含 30 秒刷新周期元信息）。"""

    elder_id: int
    elder_lon: float
    elder_lat: float
    radius_m: float
    computed_at: datetime
    next_refresh_at: datetime
    next_refresh_seconds: int
    refresh_interval_seconds: int = 30
    workers: list[NearbyWorkerItem] = Field(default_factory=list)


class NearestHospitalItem(BaseModel):
    """最近医院查询结果条目。"""

    id: str
    name: str
    district: str
    address: str
    kind: str
    lon: float
    lat: float
    distance_m: float


class NearestHospitalsResponse(BaseModel):
    """最近医院查询响应。"""

    origin_lon: float
    origin_lat: float
    hospitals: list[NearestHospitalItem] = Field(default_factory=list)


class ElderOverviewOut(BaseModel):
    """老人总览响应。"""

    elder: ElderSummaryOut
    latest_state: LatestStateOut | None = None
    habit_corridors: GeoJSONFeatureCollection
    corridor_area_m2: float = 0.0
    in_corridor: bool | None = None
    in_circular_fence: bool | None = None
    distance_to_corridor_m: float | None = None
    distance_to_danger_m: float | None = None
    distance_to_home_m: float | None = None
    circular_fence: CircularFenceOut | None
    familiar_places: GeoJSONFeatureCollection
    active_alert: AlertOut | None = None
    active_task: AssistTaskOut | None = None
    permissions: ElderPermissionsOut
    rescue: RescueStateOut = Field(default_factory=RescueStateOut)


class AdminElderOverviewOut(BaseModel):
    """管理员非演示/演示通用的老人与设备概览（正式模式不暴露个人轨迹与坐标）。"""

    elder_id: int
    name: str
    community: str
    device_id: int = 0
    device_status: str = "unknown"
    bound: bool = False
    auto_assist_enabled: bool = False
    status: SimulationStatus = "idle"
    scenario: int = 0
    current_index: int = 0
    total_points: int = 1
    sim_time: datetime | None = None
    active_alert_level: int | None = None
    offline: bool = False
    rescue: RescueStateOut = Field(default_factory=RescueStateOut)
    point: GeoJSONGeometry | None = None


class WorkerDutyStateOut(BaseModel):
    """网格员实际在库登记的值班与在岗状态。"""

    registered: bool
    on_duty: bool
    lon: float | None = None
    lat: float | None = None
    recorded_at: datetime | None = None


class TrackSummaryOut(BaseModel):
    """轨迹查询汇总统计。"""

    total_points: int
    valid_points: int
    pending_points: int
    drift_points: int
    outside_corridor_points: int
    outside_circular_fence_points: int
    outside_corridor_count: int = 0
    outside_circle_count: int = 0
    corridor_area_m2: float
    circular_fence_area_m2: float


class TracksResponse(BaseModel):
    """轨迹响应（含点集合、连线与汇总）。"""

    points: GeoJSONFeatureCollection
    line: GeoJSONFeature | None = None
    summary: TrackSummaryOut


class MapLayersResponse(BaseModel):
    """公共地图图层集合。"""

    danger_zones: GeoJSONFeatureCollection
    walkways: GeoJSONFeatureCollection
    workers: GeoJSONFeatureCollection


class FamiliarPlaceCreate(BaseModel):
    """新增常去地点请求。"""

    name: str = Field(min_length=1, max_length=64)
    place_type: str = Field(default="other", min_length=1, max_length=32)
    lon: float = Field(ge=-180.0, le=180.0)
    lat: float = Field(ge=-90.0, le=90.0)
    radius_m: float = Field(default=25.0, ge=5.0, le=500.0)


class FamiliarPlaceOut(BaseModel):
    """常去地点输出。"""

    place_id: int
    elder_id: int
    name: str
    place_type: str
    radius_m: float
    created_by: int
    geom: GeoJSONGeometry


class ElderSettingsUpdate(BaseModel):
    """更新老人设置请求。"""

    auto_assist_enabled: bool


class CareAccessGrantCreate(BaseModel):
    """新增照护授权请求。"""

    user_id: int
    scope: AccessScope
    valid_from: datetime | None = None
    valid_until: datetime | None = None


class CareAccessOut(BaseModel):
    """照护授权记录。"""

    elder_id: int
    user_id: int
    user_name: str
    user_role: UserRole
    scope: AccessScope
    valid_from: datetime
    valid_until: datetime | None = None


class HealthEventOut(BaseModel):
    """健康与设备事件记录。"""

    event_id: int
    binding_id: int
    elder_id: int
    recorded_at: datetime
    event_type: str
    value: float | None = None
    note: str | None = None


class TaskFeedbackRequest(BaseModel):
    """网格员任务反馈请求。"""

    model_config = ConfigDict(str_strip_whitespace=True)
    result: str = Field(min_length=1, max_length=256)


class AcceptResultItem(BaseModel):
    """单个接单结果。"""

    user_id: int
    name: str
    status_code: int
    accepted: bool
    message: str


class ConcurrentAcceptDemoResponse(BaseModel):
    """并发抢单演示结果。"""

    task_id: int
    winner_id: int | None = None
    winner_name: str | None = None
    results: list[AcceptResultItem]


class SimulationStateOut(BaseModel):
    """仿真状态快照。"""

    elder_id: int = 2
    scenario: int = 0
    first_deviation: int | None = None
    playback_enabled: bool = True
    status: SimulationStatus
    speed: float
    current_index: int
    total_points: int
    sim_time: datetime | None = None
    offline: bool = False
    last_reported_at: datetime | None = None
    in_corridor: bool | None = None
    in_circular_fence: bool | None = None
    distance_to_corridor_m: float | None = None
    distance_to_danger_m: float | None = None
    distance_to_home_m: float | None = None
    circular_fence_area_m2: float
    corridor_area_m2: float
    active_alert_level: int | None = None
    rescue: RescueStateOut = Field(default_factory=RescueStateOut)


class SimulationControlRequest(BaseModel):
    """仿真控制请求。"""

    action: SimulationAction
    elder_id: int = Field(default=2, ge=2, le=5)
    scenario: int = Field(default=0, ge=0, le=3)
    speed: float | None = Field(default=None, ge=0.5, le=120.0)
    index: int | None = Field(default=None, ge=0, le=500)


class DemoWalkerSummaryOut(BaseModel):
    """演示模式下单个老人的实时运行概览。"""

    elder_id: int
    name: str
    community: str
    status: SimulationStatus
    scenario: int = 0
    current_index: int = 0
    total_points: int = 0
    sim_time: datetime | None = None
    active_alert_level: int | None = None
    offline: bool = False
    rescue: RescueStateOut = Field(default_factory=RescueStateOut)
    point: GeoJSONGeometry | None = None


class DemoAllControlRequest(BaseModel):
    """演示模式四人并发控制请求。"""

    action: Literal["start", "pause", "reset"]
    speed: float | None = Field(default=None, ge=0.5, le=120.0)
    mixed: bool = False


class SimulationInjectRequest(BaseModel):
    """仿真异常事件注入请求。"""

    elder_id: int = Field(default=2, ge=2, le=5)
    type: InjectEventType


class ActionMessageResponse(BaseModel):
    """通用操作反馈响应。"""

    ok: bool = True
    message: str
    data: dict[str, Any] = Field(default_factory=dict)


class CorridorMetadata(BaseModel):
    """习惯走廊配置元数据。"""

    corridor_id: int
    elder_id: int
    route_name: str
    day_type: str
    start_time: time
    end_time: time
