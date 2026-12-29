"""Mock 与实库共用拱墅区的路网行程。"""

import json
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from pathlib import Path

from shapely.geometry import LineString, Point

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


def get_demo_users() -> list[DemoUserOut]:
    """返回系统规定的 7 个演示账号。"""
    return [
        DemoUserOut(
            user_id=102,
            name="陈奶奶",
            role="elder",
            community=DEMO_COMMUNITY,
            elder_id=DEMO_ELDER_ID,
            description="老人本人，已开启三级告警自动协助授权",
        ),
        DemoUserOut(
            user_id=201,
            name="家属",
            role="family",
            community=DEMO_COMMUNITY,
            elder_id=DEMO_ELDER_ID,
            description="家属，获授权查看位置、告警并代办协助申请",
        ),
        DemoUserOut(
            user_id=311,
            name="网格员甲",
            role="worker",
            community=DEMO_COMMUNITY,
            elder_id=None,
            description="拱墅区值班网格员",
        ),
        DemoUserOut(
            user_id=312,
            name="网格员乙",
            role="worker",
            community=DEMO_COMMUNITY,
            elder_id=None,
            description="拱墅区值班网格员",
        ),
        DemoUserOut(
            user_id=313,
            name="网格员丙",
            role="worker",
            community=DEMO_COMMUNITY,
            elder_id=None,
            description="拱墅区值班网格员",
        ),
        DemoUserOut(
            user_id=401,
            name="陈医生",
            role="doctor",
            community=DEMO_COMMUNITY,
            elder_id=None,
            description="社区医生，仅获授权查看心率与跌倒记录，无位置权限",
        ),
        DemoUserOut(
            user_id=501,
            name="系统管理员",
            role="admin",
            community=DEMO_COMMUNITY,
            elder_id=None,
            description="运维管理员，管理用户/设备/公共地图，无个人轨迹权限",
        ),
    ]


def build_endpoints() -> tuple[Point, Point]:
    line = WALK["normal"]["line"]
    return lonlat_to_metric(*line[0][::-1]), lonlat_to_metric(*line[-1][::-1])


def build_walkway_line() -> LineString:
    return LineString([lonlat_to_metric(lon, lat) for lat, lon in WALK["normal"]["line"]])


def build_worker_initial_positions() -> dict[int, Point]:
    home, _ = build_endpoints()
    return {312 + i: Point(home.x + i * 90, home.y + 60) for i in (-1, 0, 1)}


def build_habit_sample_lines() -> list[tuple[int, datetime, datetime, LineString]]:
    line = build_walkway_line()
    start = datetime.combine(date.fromisoformat(SIM_DATE_STR), SIM_START_TIME, tzinfo=BEIJING_TZ)
    duration = timedelta(seconds=(len(WALK["normal"]["fixes"]) - 1) * SIM_INTERVAL_SECONDS)
    return [(i, start + timedelta(days=i-6), start + timedelta(days=i-6) + duration, line) for i in range(1, 6)]


def build_demo_trajectory(mode: str = "normal") -> list[SimulatedTrackPoint]:
    start = datetime.combine(date.fromisoformat(SIM_DATE_STR), SIM_START_TIME, tzinfo=BEIJING_TZ)
    return [
        SimulatedTrackPoint(i, start + timedelta(seconds=i * SIM_INTERVAL_SECONDS),
                            lonlat_to_metric(*fix["point"][::-1]), 90)
        for i, fix in enumerate(WALK[mode]["fixes"])
    ]


def build_initial_health_events() -> list[dict[str, object]]:
    """构建医生与老人可见的初始健康事件记录（不含位置坐标）。"""
    sim_day = date.fromisoformat(SIM_DATE_STR)
    return [
        {
            "event_id": 1,
            "binding_id": DEMO_DEVICE_ID,
            "elder_id": DEMO_ELDER_ID,
            "recorded_at": datetime.combine(sim_day, time(7, 30, 0), tzinfo=BEIJING_TZ),
            "event_type": "heart_rate",
            "value": 72.0,
            "note": "晨起静息心率正常",
        },
        {
            "event_id": 2,
            "binding_id": DEMO_DEVICE_ID,
            "elder_id": DEMO_ELDER_ID,
            "recorded_at": datetime.combine(sim_day, time(7, 55, 0), tzinfo=BEIJING_TZ),
            "event_type": "heart_rate",
            "value": 78.0,
            "note": "出门前心率平稳",
        },
    ]
