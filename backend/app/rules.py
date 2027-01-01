"""核心业务规则引擎（纯函数实现）。

涵盖：
- 走廊分时匹配（含跨午夜与实时前后放宽 15 分钟）
- GPS 漂移初判与复核
- 断联检测
- 偏离、滞留、徘徊、临近风险与禁入区判定
- 三级告警级别与原因合成
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, time, timedelta

from shapely.geometry import MultiPolygon, Point, Polygon

from app.constants import (
    AUTO_RESOLVE_CONSECUTIVE_POINTS,
    BEIJING_TZ,
    CORRIDOR_RELAX_MINUTES,
    DEVIATION_CONSECUTIVE_POINTS,
    DISCONNECT_TIMEOUT_SECONDS,
    DRIFT_RETURN_DISTANCE_M,
    DRIFT_SPEED_THRESHOLD_MPS,
    DRIFT_VEHICLE_ANGLE_DEG,
    DRIFT_VEHICLE_SPEED_RATIO,
    LOITERING_INITIAL_MAX_SPEED_MPS,
    LOITERING_MAX_RADIUS_M,
    LOITERING_MIN_DURATION_SECONDS,
    LOITERING_MIN_POINTS_10S,
    LOITERING_MIN_POINTS_30S,
    NEAR_DANGER_DISTANCE_M,
    WANDERING_MAX_STRAIGHT_DISTANCE_M,
    WANDERING_MIN_DURATION_SECONDS,
    WANDERING_MIN_PATH_LENGTH_M,
    WANDERING_MIN_POINTS,
)
from app.spatial import minimum_bounding_circle_radius_m, vector_angle_diff_deg


@dataclass(frozen=True)
class TrackSample:
    """用于规则判定的单个有效定位采样点。"""

    recorded_at: datetime
    point: Point
    in_corridor: bool | None
    in_familiar_place: bool
    speed_mps: float


@dataclass(frozen=True)
class CorridorSpec:
    """用于实时判断的习惯走廊配置。"""

    corridor_id: int
    route_name: str
    day_type: str
    start_time: time
    end_time: time
    geom: MultiPolygon | None


@dataclass(frozen=True)
class DangerZoneSpec:
    """风险区定义。"""

    zone_id: int
    name: str
    zone_type: str
    is_forbidden: bool
    geom: Polygon


@dataclass(frozen=True)
class FamiliarPlaceSpec:
    """常去地点定义。"""

    place_id: int
    name: str
    place_type: str
    geom: Point
    radius_m: float


@dataclass(frozen=True)
class RuleEvaluation:
    """单次有效定位触发的规则判定结果。"""

    has_active_corridor: bool
    in_corridor: bool | None
    distance_to_corridor_m: float | None
    distance_to_danger_m: float | None
    in_forbidden_zone: bool
    deviation: bool
    loitering: bool
    wandering: bool
    near_danger: bool
    auto_resolve_deviation: bool
    reasons: list[str]
    target_level: int | None


def _time_to_seconds(t: time) -> int:
    """将当日时刻转换为自 00:00:00 起的秒数。"""
    return t.hour * 3600 + t.minute * 60 + t.second


def is_corridor_active_at(
    corridor: CorridorSpec,
    timestamp: datetime,
    relax_minutes: int = CORRIDOR_RELAX_MINUTES,
) -> bool:
    """判断指定时刻是否落在该习惯走廊的适用时段内。

    按北京时间匹配工作日/周末/每日，实时判断时起止各放宽 15 分钟，
    左闭右开 [start - relax, end + relax)。跨午夜时段按原时段开始日归类。
    """
    if corridor.geom is None or corridor.geom.is_empty:
        return False

    bj_dt = timestamp.astimezone(BEIJING_TZ)
    now_sec = _time_to_seconds(bj_dt.timetz().replace(tzinfo=None))
    orig_start = _time_to_seconds(corridor.start_time)
    orig_end = _time_to_seconds(corridor.end_time)
    relax_sec = relax_minutes * 60
    day_seconds = 86400

    # 判定所属原时段开始日
    if orig_end > orig_start:
        eff_start = max(0, orig_start - relax_sec)
        eff_end = min(day_seconds, orig_end + relax_sec)
        in_window = eff_start <= now_sec < eff_end
        # 放宽跨零点边界检查
        if not in_window and orig_start - relax_sec < 0 and now_sec >= day_seconds + (orig_start - relax_sec):
            start_weekday = (bj_dt.date() + timedelta(days=1)).weekday()
            in_window = True
        elif not in_window and orig_end + relax_sec > day_seconds and now_sec < (orig_end + relax_sec) - day_seconds:
            start_weekday = (bj_dt.date() - timedelta(days=1)).weekday()
            in_window = True
        else:
            start_weekday = bj_dt.date().weekday()
    else:
        # 跨午夜时段：如 23:00 -> 01:00
        eff_start = orig_start - relax_sec
        eff_end = orig_end + relax_sec
        if now_sec >= eff_start:
            in_window = True
            start_weekday = bj_dt.date().weekday()
        elif now_sec < eff_end:
            in_window = True
            start_weekday = (bj_dt.date() - timedelta(days=1)).weekday()
        else:
            return False

    if not in_window:
        return False

    if corridor.day_type == "daily":
        return True
    if corridor.day_type == "weekday":
        return start_weekday < 5
    if corridor.day_type == "weekend":
        return start_weekday >= 5
    return False


def get_active_corridors(corridors: Sequence[CorridorSpec], timestamp: datetime) -> list[CorridorSpec]:
    """筛选指定时刻适用的已生成走廊列表。"""
    return [c for c in corridors if is_corridor_active_at(c, timestamp)]


def is_in_familiar_places(point: Point, places: Sequence[FamiliarPlaceSpec]) -> bool:
    """判断点是否落在任一常去地点半径内（含边界）。"""
    return any(point.distance(place.geom) <= place.radius_m for place in places)


def calculate_speed_mps(prev_pt: Point, prev_time: datetime, curr_pt: Point, curr_time: datetime) -> float:
    """计算两定位点之间的平均速度（米/秒）。"""
    dt = (curr_time - prev_time).total_seconds()
    if dt <= 0:
        return 0.0
    return float(prev_pt.distance(curr_pt)) / dt


def is_disconnected(last_reported_at: datetime | None, now: datetime) -> bool:
    """判断是否超过 2 分钟未收到设备上报。"""
    if last_reported_at is None:
        return True
    return (now - last_reported_at).total_seconds() > DISCONNECT_TIMEOUT_SECONDS


def classify_initial_quality(
    prev_valid_pt: Point | None,
    prev_valid_time: datetime | None,
    new_pt: Point,
    new_time: datetime,
) -> tuple[str, float]:
    """初判新上报点的定位质量。

    Args:
        prev_valid_pt: 前一有效点坐标。
        prev_valid_time: 前一有效点时间。
        new_pt: 新上报点坐标。
        new_time: 新上报点时间。

    Returns:
        (quality_flag, speed_mps)，其中 quality_flag 为 valid 或 pending。
    """
    if prev_valid_pt is None or prev_valid_time is None:
        return "valid", 0.0
    speed = calculate_speed_mps(prev_valid_pt, prev_valid_time, new_pt, new_time)
    if speed > DRIFT_SPEED_THRESHOLD_MPS:
        return "pending", speed
    return "valid", speed


def review_pending_point(
    pre_jump_pt: Point,
    pre_jump_time: datetime,
    pending_pt: Point,
    pending_time: datetime,
    next_pt: Point,
    next_time: datetime,
) -> tuple[str, str]:
    """当下一按序点到达时，复核上一个待核点。

    规则（第 3.2 节）：
    - 若下一点距跳点前有效位置 <= 20m，待核点判定为 drift；
    - 若两段方向差 <= 45° 且较快段速度 <= 较慢段的 2 倍，两点均为 valid（乘车场景）；
    - 其余情况保持 pending 待复核，且新点按速度独立初判。

    Returns:
        (pending_new_flag, next_initial_flag)
    """
    if next_pt.distance(pre_jump_pt) <= DRIFT_RETURN_DISTANCE_M:
        next_flag, _ = classify_initial_quality(pre_jump_pt, pre_jump_time, next_pt, next_time)
        return "drift", next_flag

    v1 = calculate_speed_mps(pre_jump_pt, pre_jump_time, pending_pt, pending_time)
    v2 = calculate_speed_mps(pending_pt, pending_time, next_pt, next_time)
    angle_diff = vector_angle_diff_deg(pre_jump_pt, pending_pt, next_pt)
    min_v = min(v1, v2)
    max_v = max(v1, v2)
    if angle_diff <= DRIFT_VEHICLE_ANGLE_DEG and min_v > 0 and max_v <= DRIFT_VEHICLE_SPEED_RATIO * min_v:
        return "valid", "valid"

    next_flag, _ = classify_initial_quality(pre_jump_pt, pre_jump_time, next_pt, next_time)
    return "pending", next_flag


def detect_deviation(valid_history: Sequence[TrackSample]) -> bool:
    """检测是否连续 3 个有效点位于所有适用走廊外。"""
    if len(valid_history) < DEVIATION_CONSECUTIVE_POINTS:
        return False
    tail = valid_history[-DEVIATION_CONSECUTIVE_POINTS:]
    return all(sample.in_corridor is False for sample in tail)


def detect_auto_resolve(valid_history: Sequence[TrackSample]) -> bool:
    """检测是否连续 3 个有效点回到适用走廊内。"""
    if len(valid_history) < AUTO_RESOLVE_CONSECUTIVE_POINTS:
        return False
    tail = valid_history[-AUTO_RESOLVE_CONSECUTIVE_POINTS:]
    return all(sample.in_corridor is True for sample in tail)


def _shortest_outside_suffix_window(
    valid_history: Sequence[TrackSample],
    min_duration_seconds: float,
) -> list[TrackSample] | None:
    """获取覆盖至少 min_duration_seconds 且全程在走廊与常去地点外的最短末尾窗口。"""
    if len(valid_history) < 2:
        return None
    latest = valid_history[-1]
    if latest.in_corridor is not False or latest.in_familiar_place:
        return None

    window: list[TrackSample] = []
    for sample in reversed(valid_history):
        if sample.in_corridor is not False or sample.in_familiar_place:
            return None
        window.append(sample)
        duration = (latest.recorded_at - sample.recorded_at).total_seconds()
        if duration >= min_duration_seconds:
            window.reverse()
            return window
    return None


def detect_loitering(valid_history: Sequence[TrackSample]) -> bool:
    """检测陌生地点滞留。

    条件：覆盖 >= 310s 的最短连续末尾窗口，全程在走廊和常去地点外，
    10s 采样 >= 15 点（30s 采样 >= 10 点），前两段速度 <= 0.3 m/s，
    点集最小外接圆半径 <= 20m。
    """
    window = _shortest_outside_suffix_window(valid_history, LOITERING_MIN_DURATION_SECONDS)
    if window is None or len(window) < 3:
        return False

    duration = (window[-1].recorded_at - window[0].recorded_at).total_seconds()
    avg_interval = duration / max(1, len(window) - 1)
    min_points = LOITERING_MIN_POINTS_10S if avg_interval <= 15.0 else LOITERING_MIN_POINTS_30S
    if len(window) < min_points:
        return False

    seg1_speed = calculate_speed_mps(window[0].point, window[0].recorded_at, window[1].point, window[1].recorded_at)
    seg2_speed = calculate_speed_mps(window[1].point, window[1].recorded_at, window[2].point, window[2].recorded_at)
    if seg1_speed > LOITERING_INITIAL_MAX_SPEED_MPS or seg2_speed > LOITERING_INITIAL_MAX_SPEED_MPS:
        return False

    radius = minimum_bounding_circle_radius_m([s.point for s in window])
    return radius <= LOITERING_MAX_RADIUS_M


def detect_wandering(valid_history: Sequence[TrackSample]) -> bool:
    """检测疑似徘徊。

    条件：覆盖 >= 10 分钟的最短连续末尾窗口，全程在走廊和常去地点外，
    至少 10 点，累计路程 > 300m，首尾直线距离 < 50m。
    """
    window = _shortest_outside_suffix_window(valid_history, WANDERING_MIN_DURATION_SECONDS)
    if window is None or len(window) < WANDERING_MIN_POINTS:
        return False

    total_length = sum(float(window[i].point.distance(window[i + 1].point)) for i in range(len(window) - 1))
    straight_distance = float(window[0].point.distance(window[-1].point))
    return total_length > WANDERING_MIN_PATH_LENGTH_M and straight_distance < WANDERING_MAX_STRAIGHT_DISTANCE_M


def compute_alert_level(reasons: Sequence[str]) -> int | None:
    """根据告警原因集合推导最高告警等级。"""
    reason_set = set(reasons)
    if not reason_set:
        return None
    if (
        "forbidden_zone" in reason_set
        or "sos" in reason_set
        or "fall" in reason_set
        or ("deviation" in reason_set and "near_danger" in reason_set)
    ):
        return 3
    if "loitering" in reason_set or "wandering" in reason_set or "near_danger" in reason_set or "assist" in reason_set:
        return 2
    if "deviation" in reason_set:
        return 1
    return None


def evaluate_valid_point(
    valid_history: Sequence[TrackSample],
    active_corridors: Sequence[CorridorSpec],
    danger_zones: Sequence[DangerZoneSpec],
) -> RuleEvaluation:
    """对当前有效定位点及本段历史执行完整规则判定。

    Args:
        valid_history: 本行程/本连续在线段内的有效点列表（含当前点）。
        active_corridors: 当前时刻适用的已生成习惯走廊列表。
        danger_zones: 全部风险区列表。

    Returns:
        结构化 RuleEvaluation 对象。
    """
    latest = valid_history[-1]
    pt = latest.point
    has_corridor = len(active_corridors) > 0

    in_corridor: bool | None
    if has_corridor:
        in_corridor = any(c.geom is not None and c.geom.covers(pt) for c in active_corridors)
        distances = [float(c.geom.distance(pt)) for c in active_corridors if c.geom is not None]
        dist_to_corridor = min(distances) if distances else None
    else:
        in_corridor = None
        dist_to_corridor = None

    in_forbidden = any(z.is_forbidden and z.geom.covers(pt) for z in danger_zones)
    dist_to_danger = min(float(z.geom.distance(pt)) for z in danger_zones) if danger_zones else None

    reasons: list[str] = []
    if in_forbidden:
        reasons.append("forbidden_zone")

    deviation = False
    loitering = False
    wandering = False
    near_danger = False
    auto_resolve_deviation = False

    if has_corridor:
        deviation = detect_deviation(valid_history)
        loitering = detect_loitering(valid_history)
        wandering = detect_wandering(valid_history)
        near_danger = (in_corridor is False) and dist_to_danger is not None and dist_to_danger <= NEAR_DANGER_DISTANCE_M
        auto_resolve_deviation = detect_auto_resolve(valid_history)

        if deviation:
            reasons.append("deviation")
        if loitering:
            reasons.append("loitering")
        if wandering:
            reasons.append("wandering")
        if near_danger:
            reasons.append("near_danger")

    return RuleEvaluation(
        has_active_corridor=has_corridor,
        in_corridor=in_corridor,
        distance_to_corridor_m=round(dist_to_corridor, 2) if dist_to_corridor is not None else None,
        distance_to_danger_m=round(dist_to_danger, 2) if dist_to_danger is not None else None,
        in_forbidden_zone=in_forbidden,
        deviation=deviation,
        loitering=loitering,
        wandering=wandering,
        near_danger=near_danger,
        auto_resolve_deviation=auto_resolve_deviation,
        reasons=reasons,
        target_level=compute_alert_level(reasons),
    )
