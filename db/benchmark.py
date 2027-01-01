"""演示库的围栏对照、空间查询与定位索引实验。只创建会话临时表。"""

from typing import Any

import psycopg

# 仅用 normal 和 detour，避免把同一条 detour 加上停留后再次计入。
# 对同一老人多条重叠安全走廊采用 bool_or 聚合，避免 JOIN 导致轨迹点重复计数。
ROUTES = """
WITH fixes AS (
    SELECT r.eid,r.mode,r.idx, f.radius_m,
           NOT ST_DWithin(r.geom,f.home,615) AS fixed,
           NOT ST_DWithin(r.geom,f.home,f.radius_m) AS personal,
           COALESCE(NOT (
               SELECT bool_or(ST_Covers(c.geom,r.geom))
               FROM sw.habit_corridor c
               WHERE c.elder_id=r.eid AND c.geom IS NOT NULL AND NOT ST_IsEmpty(c.geom)
                 AND sw.fn_is_corridor_active_at(c.day_type,c.start_time,c.end_time,r.recorded_at,15)
           ), false) AS corridor
    FROM sw.demo_routes r JOIN sw.v_elder_fence f ON f.elder_id=r.eid
    WHERE r.eid BETWEEN 2 AND 5 AND r.mode IN (0,1)
), streaks AS (
    SELECT *, count(*) FILTER(WHERE fixed) OVER w AS a,
              count(*) FILTER(WHERE personal) OVER w AS b,
              count(*) FILTER(WHERE corridor) OVER w AS c
    FROM fixes WINDOW w AS (PARTITION BY eid,mode ORDER BY idx ROWS BETWEEN 2 PRECEDING AND CURRENT ROW)
)
SELECT eid,mode,round(radius_m::numeric,1),count(*),count(*) FILTER(WHERE fixed),
       min(idx*10) FILTER(WHERE a=3), min(idx*10) FILTER(WHERE b=3), min(idx*10) FILTER(WHERE c=3)
FROM streaks GROUP BY eid,mode,radius_m ORDER BY eid,mode
"""


def compare_fences(conn: psycopg.Connection) -> None:
    """每个场景输出首次连续三点越界的出发后秒数。"""
    rows = conn.execute(ROUTES).fetchall()
    assert len(rows) == 8
    print("老人 场景 半径(m) 点数 固定圆外点 固定圆(s) 个人圆(s) 走廊(s)")
    for row in rows:
        print(*("-" if x is None else x for x in row))
    for i, name in enumerate(("固定圆", "个人圆", "走廊"), 5):
        fp = sum(row[1] == 0 and row[i] is not None for row in rows)
        fn = sum(row[1] == 1 and row[i] is None for row in rows)
        print(f"{name} 日常误报 {fp}/4，绕行漏报 {fn}/4")


def measure(conn: psycopg.Connection, name: str, query: str) -> list[Any]:
    """预热一次，以五次执行时间的中位数报告计划与缓冲区读取量。"""
    result = conn.execute(query).fetchall()
    plans = [conn.execute("EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) " + query).fetchone()[0][0] for _ in range(5)]
    plan = sorted(plans, key=lambda p: p["Execution Time"])[2]
    node = plan["Plan"]
    reads = node["Shared Read Blocks"] + node["Local Read Blocks"]
    hits = node["Shared Hit Blocks"] + node["Local Hit Blocks"]
    stack = [node]
    nodes = []
    while stack:
        current = stack.pop()
        nodes.append(current.get("Index Name", current["Node Type"]))
        stack.extend(current.get("Plans", []))
    elapsed = plan["Execution Time"]
    print(f"{name}: {elapsed:.3f} ms, hits={hits}, reads={reads}, {' / '.join(nodes)}", flush=True)
    return result


def compare_indexes(conn: psycopg.Connection) -> None:
    """固定每人一千个定位点，在相同数据上比较最近三点查询。"""
    query = """SELECT recorded_at, ST_AsEWKB(geom) FROM bench_fixes
               WHERE binding_id=51 AND trip_id=6 ORDER BY recorded_at DESC LIMIT 3"""
    for people in (100, 1000, 5000):
        conn.execute(
            """CREATE TEMP TABLE bench_fixes AS
            SELECT person AS binding_id,6 AS trip_id,
                   timestamptz '2026-12-28 08:00+08' + tick*interval '10 seconds' AS recorded_at,
                   ST_SetSRID(ST_MakePoint(500000+person,3350000+tick),4549) AS geom
            FROM generate_series(1,%s::int) person CROSS JOIN generate_series(0,999) tick""",
            (people,),
        )
        conn.execute("ANALYZE bench_fixes")
        before = measure(conn, f"{people}人 无索引", query)
        conn.execute("CREATE INDEX bench_time ON bench_fixes(binding_id,trip_id,recorded_at DESC)")
        after = measure(conn, f"{people}人 联合索引", query)
        assert before == after and len(after) == 3
        conn.execute("DROP TABLE pg_temp.bench_fixes")


def compare_spatial(conn: psycopg.Connection) -> None:
    """使用四区道路和 POI 检查距离与 KNN 查询的结果一致性。"""
    point = "ST_Transform(ST_SetSRID(ST_MakePoint(120.132773,30.308495),4326),4549)"
    query = "SELECT count(*) FROM hangzhou_osm.road WHERE "
    a = measure(conn, "道路距离", query + f"ST_Distance(geom,{point})<=150")
    b = measure(conn, "道路范围", query + f"ST_DWithin(geom,{point},150)")
    assert a == b and a[0][0] > 0
    query = f"SELECT ST_Distance(geom,{point}) FROM hangzhou_osm.poi ORDER BY "
    a = measure(conn, "POI 距离排序", query + "1 LIMIT 2")
    b = measure(conn, "POI KNN", query + f"geom <-> {point} LIMIT 2")
    assert a == b


def main() -> None:
    """使用启动器提供的一次性库连接。"""
    with psycopg.connect("") as conn:
        print(*conn.execute("SELECT version(),postgis_lib_version()").fetchone())
        conn.execute("SET LOCAL jit=off")
        print("PostgreSQL / PostGIS / 已确认行程", *conn.execute(
            "SELECT current_setting('server_version'), postgis_lib_version(), count(*) FROM sw.trip WHERE is_habit_sample"
        ).fetchone())
        compare_fences(conn)
        compare_indexes(conn)
        compare_spatial(conn)


if __name__ == "__main__":
    main()
