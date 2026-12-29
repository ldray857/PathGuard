"""Load the generated walks into a newly seeded, disposable demo database."""

import json
import math
import os
from pathlib import Path

import psycopg
from psycopg.types.json import Jsonb
from road_scenarios import METRIC, load, network, shortest
from walk_history import histories

source = Path(__file__).resolve().parents[1] / "frontend/public/walks/index.json"
districts = load()
history = dict(histories(districts))


def load_graph(conn: psycopg.Connection, walk: dict) -> None:
    """仅导入从该区模拟起点可达的步行子图，保留原始道路共享顶点。"""
    district = walk["district"]
    graph = network(districts[district])
    home = METRIC.transform(*walk["normal"]["fixes"][0]["point"][::-1])
    start = min(graph, key=lambda p: math.dist(p, home))
    vertices = {point: i for i, point in enumerate([start, *shortest(graph, start)], 1)}
    with conn.cursor().copy("COPY sw.route_vertex(district,id,geom) FROM STDIN") as copy:
        for (x, y), idx in vertices.items():
            copy.write_row((district, idx, f"SRID=4549;POINT({x} {y})"))
    with conn.cursor().copy("COPY sw.route_edge(district,source,target,cost) FROM STDIN") as copy:
        for point, a in vertices.items():
            for other, distance in graph[point].items():
                if a < vertices[other]:
                    copy.write_row((district, a, vertices[other], distance))


with psycopg.connect("") as conn:
    routing = (
        os.getenv("PATHGUARD_ROUTING", "auto") != "0"
        and conn.execute("SELECT 1 FROM pg_available_extensions WHERE name='pgrouting'").fetchone() is not None
    )
    if routing:
        conn.execute("CREATE SCHEMA routing")
        conn.execute("CREATE EXTENSION pgrouting WITH SCHEMA routing")
        conn.execute("GRANT USAGE ON SCHEMA routing TO sw_owner")
    conn.execute("SET LOCAL ROLE sw_owner")
    if routing:
        conn.execute(Path(__file__).with_name("demo_routing.sql").read_text(encoding="utf8"))
    print("派单方式", "pgRouting" if routing else "直线距离")
    for elder, walk in enumerate(json.loads(source.read_text(encoding="utf8")), 2):
        walk["history"] = history[walk["district"]]
        conn.execute("SELECT sw.install_walk(%s::int,%s)", (elder, Jsonb(walk)))
        if routing:
            load_graph(conn, walk)
        if elder in (3, 4):
            conn.execute("SELECT sw.switch_walk(%s::int,%s::int)", (elder, elder - 2))
            conn.execute("SELECT sw.demo_replay(-1,true,NULL,%s::int)", (elder,))
    if routing:
        conn.execute("ANALYZE sw.route_vertex")
        conn.execute("ANALYZE sw.route_edge")
    # 根据离线 OSM 道路和水体边界选取模拟点，与正常/偏离路线保持缓冲。
    zones=json.loads(Path(__file__).with_name("sample_zones.json").read_text(encoding="utf8"))
    for z in zones:
        conn.execute("""INSERT INTO sw.danger_zone(name,zone_type,is_forbidden,geom)
          VALUES(%s,'community',%s,ST_Buffer(ST_Transform(ST_SetSRID(ST_MakePoint(%s,%s),4326),4549),8))""",
          (z["name"],z["forbidden"],*z["point"]))
    conn.execute("RESET ROLE")
    conn.execute("""
        INSERT INTO sw.walkway(name,geom)
        SELECT DISTINCT ON (road.osm_id) coalesce(nullif(road.name,''),'附近道路'), (public.ST_Dump(road.geom)).geom
        FROM sw.demo_routes r CROSS JOIN LATERAL (
            SELECT osm_id,name,geom FROM hangzhou_osm.road
            WHERE category IN ('footway','pedestrian','residential','path','service')
            ORDER BY geom <-> r.geom LIMIT 1
        ) road WHERE r.eid>1 AND r.mode<2 AND r.idx%5=0
    """)
    conn.execute("SELECT setval('sw.device_binding_binding_id_seq',1005)")
    conn.execute("SELECT setval('sw.habit_corridor_corridor_id_seq',6)")
