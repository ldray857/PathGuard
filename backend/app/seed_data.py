"""Mock 与实库共用拱墅区的路网行程。"""

import json
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Any

from shapely.geometry import LineString, Point, shape
from shapely.ops import unary_union

from app.constants import (
    BEIJING_TZ,
    DEMO_COMMUNITY,
    DEMO_DEVICE_ID,
    DEMO_ELDER_ID,
    SIM_DATE_STR,
    SIM_INTERVAL_SECONDS,
    SIM_START_TIME,
)
from app.schemas import DemoUserOut
from app.spatial import lonlat_to_metric

_SOURCE = Path(__file__).resolve().parents[2] / "frontend/public/walks/index.json"
WALK = next(w for w in json.loads(_SOURCE.read_text(encoding="utf8")) if w["district"] == DEMO_COMMUNITY)



@dataclass(frozen=True)
class SimulatedTrackPoint:
    """模拟轨迹中的单个采样点。"""

    index: int
    recorded_at: datetime
    point: Point
    battery: int


_GONGSHU_WORKERS: list[tuple[int, str, float, float, bool, float]] = [
    (311, "张明", 320.0, 30.0, True, 5.5),
    (312, "李伟", 1100.0, 115.0, True, 5.8),
    (313, "王静", 2250.0, 205.0, True, 6.2),
    (314, "陈涛", 3450.0, 295.0, True, 6.5),
    (315, "刘芳", 4820.0, 65.0, True, 6.8),
    (316, "周强", 5180.0, 160.0, True, 6.9),
    (317, "赵琳", 6050.0, 250.0, False, 0.0),
]


def get_demo_users() -> list[DemoUserOut]:
    """返回系统演示账号（拱墅区含 7 名仅作派单/救援目标的网格员）。"""
    users = [
        DemoUserOut(
            user_id=102,
            name="陈奶奶",
            role="elder",
            community=DEMO_COMMUNITY,
            elder_id=DEMO_ELDER_ID,
            description="老人本人，已开启三级告警自动协助",
            switchable=True,
        ),
        DemoUserOut(
            user_id=202,
            name="陈奶奶家属",
            role="family",
            community=DEMO_COMMUNITY,
            elder_id=DEMO_ELDER_ID,
            description="拱墅区家属，仅查看陈奶奶的位置、告警与健康记录",
            switchable=True,
        ),
    ]
    for uid, name, _dist, _angle, on_duty, _speed in _GONGSHU_WORKERS:
        users.append(
            DemoUserOut(
                user_id=uid,
                name=name,
                role="worker",
                community=DEMO_COMMUNITY,
                elder_id=None,
                description="拱墅区值班网格员" if on_duty else "拱墅区网格员（休息中）",
                switchable=False,
            )
        )
    users.append(
        DemoUserOut(
            user_id=501,
            name="系统管理员",
            role="admin",
            community="杭州",
            elder_id=None,
            description="系统管理员，维护账号、设备与公共空间设施",
            switchable=True,
        )
    )
    return users


def build_endpoints() -> tuple[Point, Point]:
    line = WALK["normal"]["line"]
    return lonlat_to_metric(*line[0][::-1]), lonlat_to_metric(*line[-1][::-1])


def build_walkway_line() -> LineString:
    return LineString([lonlat_to_metric(lon, lat) for lat, lon in WALK["normal"]["line"]])


def build_mock_patrol_roads() -> list[LineString]:
    """从拱墅区本地 OSM 切片加载陆地道路折线（剔除与水体相交路段）。"""
    district_file = _SOURCE.parent / f"{DEMO_COMMUNITY}.json"
    if not district_file.is_file():
        return [build_walkway_line()]
    fc = json.loads(district_file.read_text(encoding="utf-8"))
    waters = []
    roads: list[LineString] = []
    for feat in fc.get("features", []):
        layer = (feat.get("properties") or {}).get("layer")
        geom_raw = feat.get("geometry")
        if not geom_raw:
            continue
        geom = shape(geom_raw)
        if layer == "water":
            waters.append(geom)
        elif layer == "road":
            if geom.geom_type == "LineString":
                roads.append(geom)
            elif hasattr(geom, "geoms"):
                roads.extend(g for g in geom.geoms if g.geom_type == "LineString")
    water_union = unary_union(waters) if waters else None
    metric_roads: list[LineString] = []
    for road in roads:
        if water_union is not None and road.intersects(water_union):
            continue
        coords = [(float(p.x), float(p.y)) for p in (lonlat_to_metric(lon, lat) for lon, lat in road.coords)]
        if len(coords) >= 2:
            ls = LineString(coords)
            if ls.length >= 25.0:
                metric_roads.append(ls)
    return metric_roads or [build_walkway_line()]


def build_worker_initial_states() -> dict[int, tuple[Point, bool, float, float]]:
    """返回拱墅区 7 名网格员的初始陆地道路位置、值班状态、航向角及巡逻速度。"""
    home, _ = build_endpoints()
    roads = build_mock_patrol_roads()
    used: set[int] = set()
    result: dict[int, tuple[Point, bool, float, float]] = {}
    for uid, _name, dist_m, _angle_deg, on_duty, speed_mps in _GONGSHU_WORKERS:
        candidates = [i for i in range(len(roads)) if i not in used] or list(range(len(roads)))
        best_idx = min(
            candidates,
            key=lambda i: abs(roads[i].interpolate(0.5, normalized=True).distance(home) - min(dist_m, 1400.0)),
        )
        used.add(best_idx)
        pt = roads[best_idx].interpolate(0.5, normalized=True)
        heading = float((uid * 57 + 62) % 360)
        result[uid] = (Point(float(pt.x), float(pt.y)), on_duty, heading, speed_mps)
    return result


def build_worker_initial_positions() -> dict[int, Point]:
    return {uid: state[0] for uid, state in build_worker_initial_states().items()}


def build_habit_sample_lines() -> list[tuple[int, datetime, datetime, LineString]]:
    line = build_walkway_line()
    start = datetime.combine(date.fromisoformat(SIM_DATE_STR), SIM_START_TIME, tzinfo=BEIJING_TZ)
    duration = timedelta(seconds=(len(WALK["normal"]["fixes"]) - 1) * SIM_INTERVAL_SECONDS)
    return [(i, start + timedelta(days=i-6), start + timedelta(days=i-6) + duration, line) for i in range(1, 6)]


def _expand_normal_points(fixes: list[dict[str, Any]]) -> list[tuple[float, float]]:
    """将单程日常步行自然扩展为至少 1 小时的往返晨练行程（全部落在原走廊与常去地点内）。"""
    pts: list[tuple[float, float]] = []
    for f in fixes:
        raw = f["point"]
        pts.append((float(raw[1]), float(raw[0])))  # (lon, lat)
    if len(pts) < 2:
        return pts
    one_way_s = (len(pts) - 1) * SIM_INTERVAL_SECONDS
    if one_way_s >= 1600:
        # 1 次往返 + 目的地公园休憩 6 分钟（36 个 10s 周期）
        return pts + [pts[-1]] * 36 + pts[-2::-1]
    # 短路线（约 14 分钟）：2 次往返 + 3 次 3 分钟休憩（18 个 10s 周期）
    return pts + [pts[-1]] * 18 + pts[-2::-1] + [pts[0]] * 18 + pts[1:] + [pts[-1]] * 18 + pts[-2::-1]


def build_demo_trajectory(mode: str = "normal") -> list[SimulatedTrackPoint]:
    start = datetime.combine(date.fromisoformat(SIM_DATE_STR), SIM_START_TIME, tzinfo=BEIJING_TZ)
    if mode == "normal":
        lonlats = _expand_normal_points(WALK["normal"]["fixes"])
    else:
        base = [(float(f["point"][1]), float(f["point"][0])) for f in WALK[mode]["fixes"]]
        ext = [(float(p[1]), float(p[0])) for p in WALK.get("detour_ext", [])] if mode == "detour" else []
        lonlats = base + ext
    return [
        SimulatedTrackPoint(i, start + timedelta(seconds=i * SIM_INTERVAL_SECONDS), lonlat_to_metric(lon, lat), 90)
        for i, (lon, lat) in enumerate(lonlats)
    ]


def build_initial_health_events() -> list[dict[str, object]]:
    """构建老人与获授权家属可见的初始健康事件记录（落在 08:00–10:00 窗口内，不含位置坐标）。"""
    sim_day = date.fromisoformat(SIM_DATE_STR)
    return [
        {
            "event_id": 1,
            "binding_id": DEMO_DEVICE_ID,
            "elder_id": DEMO_ELDER_ID,
            "recorded_at": datetime.combine(sim_day, time(8, 0, 0), tzinfo=BEIJING_TZ),
            "event_type": "heart_rate",
            "value": 72.0,
            "note": "出发静息心率正常",
        },
        {
            "event_id": 2,
            "binding_id": DEMO_DEVICE_ID,
            "elder_id": DEMO_ELDER_ID,
            "recorded_at": datetime.combine(sim_day, time(8, 5, 0), tzinfo=BEIJING_TZ),
            "event_type": "heart_rate",
            "value": 78.0,
            "note": "行进初期心率平稳",
        },
    ]
