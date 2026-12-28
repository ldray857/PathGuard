"""第 5.1 与 5.2 节演示种子数据生成器。

所有空间对象先在参考原点（120.132773, 30.308495）对应的 EPSG:4549 坐标上
叠加精确米制偏移生成。
"""

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

from shapely.geometry import LineString, Point, Polygon, box

from app.constants import (
    BEIJING_TZ,
    DEMO_COMMUNITY,
    DEMO_DEVICE_ID,
    DEMO_ELDER_ID,
    SIM_DATE_STR,
    SIM_INTERVAL_SECONDS,
    SIM_START_TIME,
    SIM_TOTAL_POINTS,
)
from app.schemas import DemoUserOut
from app.spatial import offset_to_metric_coords, offset_to_metric_point


@dataclass(frozen=True)
class SimulatedTrackPoint:
    """模拟轨迹中的单个采样点。"""

    index: int
    recorded_at: datetime
    dx: float
    dy: float
    point: Point
    battery: int


def get_demo_users() -> list[DemoUserOut]:
    """返回系统规定的 7 个演示账号。"""
    return [
        DemoUserOut(
            user_id=101,
            name="王奶奶",
            role="elder",
            community=DEMO_COMMUNITY,
            elder_id=DEMO_ELDER_ID,
            description="老人本人，已开启三级告警自动协助授权",
        ),
        DemoUserOut(
            user_id=201,
            name="王女士",
            role="family",
            community=DEMO_COMMUNITY,
            elder_id=DEMO_ELDER_ID,
            description="女儿，获授权查看位置、告警并代办协助申请",
        ),
        DemoUserOut(
            user_id=301,
            name="网格员甲",
            role="worker",
            community=DEMO_COMMUNITY,
            elder_id=None,
            description="值班网格员，位于 (-50, 40)，三级告警时为最近候选人",
        ),
        DemoUserOut(
            user_id=302,
            name="网格员乙",
            role="worker",
            community=DEMO_COMMUNITY,
            elder_id=None,
            description="值班网格员，位于 (-80, -80)，三级告警时为次近候选人",
        ),
        DemoUserOut(
            user_id=303,
            name="网格员丙",
            role="worker",
            community=DEMO_COMMUNITY,
            elder_id=None,
            description="值班网格员，位于 (-200, 100)，非候选人对照角色",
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


def build_home_and_market() -> tuple[Point, Point]:
    """构建家 (-200, -300) 与菜场 (-200, 300) 的 EPSG:4549 坐标。"""
    return offset_to_metric_point(-200.0, -300.0), offset_to_metric_point(-200.0, 300.0)


def build_waterfront_danger_zone() -> Polygon:
    """构建临水禁入矩形区域：(-5, -10) 到 (5, 10)。"""
    minx, miny = offset_to_metric_coords(-5.0, -10.0)
    maxx, maxy = offset_to_metric_coords(5.0, 10.0)
    return box(minx, miny, maxx, maxy)


def build_walkway_line() -> LineString:
    """构建路口步道：(-200, 0) 到 (-35, 0)。"""
    p1 = offset_to_metric_coords(-200.0, 0.0)
    p2 = offset_to_metric_coords(-35.0, 0.0)
    return LineString([p1, p2])


def build_worker_initial_positions() -> dict[int, Point]:
    """构建三名值班网格员初始位置。"""
    return {
        301: offset_to_metric_point(-50.0, 40.0),
        302: offset_to_metric_point(-80.0, -80.0),
        303: offset_to_metric_point(-200.0, 100.0),
    }


def build_habit_sample_lines() -> list[tuple[int, datetime, datetime, LineString]]:
    """构建前 5 天每日 08:00 从家到菜场的 5 趟已确认习惯行程。"""
    sim_day = date.fromisoformat(SIM_DATE_STR)
    home_coords = offset_to_metric_coords(-200.0, -300.0)
    market_coords = offset_to_metric_coords(-200.0, 300.0)
    line = LineString([home_coords, market_coords])
    trips: list[tuple[int, datetime, datetime, LineString]] = []
    for offset_days in range(5, 0, -1):
        trip_id = 6 - offset_days
        trip_day = sim_day - timedelta(days=offset_days)
        started_at = datetime.combine(trip_day, time(8, 0, 0), tzinfo=BEIJING_TZ)
        ended_at = started_at + timedelta(minutes=15)
        trips.append((trip_id, started_at, ended_at, line))
    return trips


def build_demo_trajectory() -> list[SimulatedTrackPoint]:
    """生成第 5.2 节规定的 181 点模拟轨迹（08:00:00 至 08:30:00，每 10 秒 1 点）。

    关键节点：
    - 08:00:00 (idx=0):   (-200, -300) 从家出发
    - 08:07:40 (idx=46):  (-200, 0)    到达岔路口转向东
    - 08:08:00 (idx=48):  (-180, 0)    首次离开走廊（仍在圆形围栏内）
    - 08:10:00 (idx=60):  (-90, 0)     停下并开始累计滞留
    - 08:15:10 (idx=91):  (-90, 0)     滞留满 310 秒后继续向东
    - 08:18:00 (idx=108): (-19, 0)     距走廊 166 米、距临水区 14 米
    - 08:30:00 (idx=180): (-19, 0)     原地停留至演示结束
    """
    sim_day = date.fromisoformat(SIM_DATE_STR)
    base_dt = datetime.combine(sim_day, SIM_START_TIME, tzinfo=BEIJING_TZ)

    # (index, dx, dy) 关键控制点
    keyframes: list[tuple[int, float, float]] = [
        (0, -200.0, -300.0),
        (46, -200.0, 0.0),
        (48, -180.0, 0.0),
        (60, -90.0, 0.0),
        (91, -90.0, 0.0),
        (108, -19.0, 0.0),
        (180, -19.0, 0.0),
    ]

    points: list[SimulatedTrackPoint] = []
    for seg_idx in range(len(keyframes) - 1):
        i0, x0, y0 = keyframes[seg_idx]
        i1, x1, y1 = keyframes[seg_idx + 1]
        start_i = i0 if seg_idx == 0 else i0 + 1
        span = i1 - i0
        for idx in range(start_i, i1 + 1):
            ratio = (idx - i0) / span if span > 0 else 0.0
            dx = x0 + (x1 - x0) * ratio
            dy = y0 + (y1 - y0) * ratio
            ts = base_dt + timedelta(seconds=idx * SIM_INTERVAL_SECONDS)
            battery = max(60, 88 - idx // 25)
            points.append(
                SimulatedTrackPoint(
                    index=idx,
                    recorded_at=ts,
                    dx=dx,
                    dy=dy,
                    point=offset_to_metric_point(dx, dy),
                    battery=battery,
                )
            )

    assert len(points) == SIM_TOTAL_POINTS
    return points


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
