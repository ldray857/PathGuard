"""Load the generated walks and land-only road patrol network into a disposable demo database."""

import json
import math
import os
from collections import deque
from pathlib import Path

import psycopg
import shapely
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
    if not graph:
        raise ValueError(f"{district} 步行路网为空")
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


def build_patrol_edges_and_place_workers(
    conn: psycopg.Connection, elder: int, walk: dict, routing: bool, next_edge_id: int
) -> int:
    """从 hangzhou_osm.road 构建严格避开水域的连通陆地巡逻路网，并将 7 名网格员落位到真实道路上。"""
    district = walk["district"]
    home_x, home_y = METRIC.transform(*walk["normal"]["fixes"][0]["point"][::-1])

    # 1) 提取距老人家 6.0km 内、严格不与 hangzhou_osm.water 相交的真实陆地道路 LineString
    conn.execute("RESET ROLE")
    raw_lines = conn.execute(
        """
        WITH dumped AS (
            SELECT (public.ST_Dump(r.geom)).geom AS geom
            FROM hangzhou_osm.road r
            WHERE r.district = %s
              AND r.category IN (
                  'primary','secondary','tertiary','unclassified','residential',
                  'living_street','service','pedestrian','footway','path','cycleway'
              )
              AND coalesce(r.tags->>'bridge', '') <> 'yes'
              AND public.ST_DWithin(r.geom, public.ST_SetSRID(public.ST_MakePoint(%s, %s), 4549), 6000)
        )
        SELECT public.ST_AsEWKB(d.geom)
        FROM dumped d
        WHERE public.GeometryType(d.geom) = 'LINESTRING'
          AND NOT EXISTS (
              SELECT 1 FROM hangzhou_osm.water w WHERE public.ST_Intersects(w.geom, d.geom)
          )
        """,
        (district, home_x, home_y),
    ).fetchall()
    conn.execute("SET LOCAL ROLE sw_owner")

    # 2) 按真实共享顶点拆分为线段（完整打通所有 T 型/十字路口），并标记 pgRouting 连通边
    routing_pts: set[tuple[int, int]] = set()
    if routing:
        for rx, ry in conn.execute(
            "SELECT public.ST_X(geom), public.ST_Y(geom) FROM sw.route_vertex WHERE district = %s",
            (district,),
        ).fetchall():
            routing_pts.add((round(float(rx), 1), round(float(ry), 1)))

    node_ids: dict[tuple[int, int], int] = {}
    adj: dict[int, list[int]] = {}
    seen_pairs: set[tuple[int, int]] = set()
    # (edge_id, u, v, mx, my, length_m, dist_home, is_route, ax, ay, bx, by)
    edges: list[tuple[int, int, int, float, float, float, float, bool, float, float, float, float]] = []

    def get_node(x: float, y: float) -> int:
        key = (round(x, 1), round(y, 1))
        nid = node_ids.get(key)
        if nid is None:
            nid = len(node_ids) + 1
            node_ids[key] = nid
            adj[nid] = []
        return nid

    cur_id = next_edge_id
    for (wkb,) in raw_lines:
        geom = shapely.from_wkb(bytes(wkb))
        coords = list(geom.coords)
        for a, b in zip(coords, coords[1:]):
            ax, ay = float(a[0]), float(a[1])
            bx, by = float(b[0]), float(b[1])
            seg_len = math.hypot(bx - ax, by - ay)
            if seg_len < 1.0:
                continue
            u = get_node(ax, ay)
            v = get_node(bx, by)
            if u == v:
                continue
            pair = (u, v) if u < v else (v, u)
            if pair in seen_pairs:
                continue
            seen_pairs.add(pair)
            mx, my = (ax + bx) * 0.5, (ay + by) * 0.5
            is_route = (round(ax, 1), round(ay, 1)) in routing_pts and (round(bx, 1), round(by, 1)) in routing_pts
            e_idx = len(edges)
            edges.append((cur_id, u, v, mx, my, seg_len, math.hypot(mx - home_x, my - home_y), is_route, ax, ay, bx, by))
            adj[u].append(e_idx)
            adj[v].append(e_idx)
            cur_id += 1

    # 3) 找到包含距家最近节点的最大连通陆地分量（避免任何网格员卡在孤立短段）
    if not edges:
        raise ValueError(f"{district} 未找到任何可用的陆地巡逻路段")
    seed_edge = min(edges, key=lambda e: e[6])
    seen_nodes: set[int] = {seed_edge[1], seed_edge[2]}
    queue: deque[int] = deque([seed_edge[1], seed_edge[2]])
    kept_edge_indices: set[int] = set()
    while queue:
        node = queue.popleft()
        for e_idx in adj[node]:
            if e_idx in kept_edge_indices:
                continue
            kept_edge_indices.add(e_idx)
            _, u, v, *_ = edges[e_idx]
            if u not in seen_nodes:
                seen_nodes.add(u)
                queue.append(u)
            if v not in seen_nodes:
                seen_nodes.add(v)
                queue.append(v)

    kept = [edges[i] for i in sorted(kept_edge_indices)]
    with conn.cursor().copy(
        "COPY sw.demo_patrol_edge(edge_id,district,source,target,length_m,is_routing_edge,geom) FROM STDIN"
    ) as copy:
        for edge_id, u, v, _mx, _my, length_m, _dist, is_route, ax, ay, bx, by in kept:
            wkt = f"SRID=4549;LINESTRING({ax} {ay},{bx} {by})"
            copy.write_row((edge_id, district, u, v, length_m, is_route, wkt))

    # 4) 按径向目标距离选取 7 条真实陆地道路，将网格员精确落在道路中点（0.0m 误差）
    routing_pool = [e for e in kept if e[7] and e[5] >= 12.0] or [e for e in kept if e[7]]
    long_pool = [e for e in kept if e[5] >= 15.0] or kept
    used_edges: set[int] = set()
    targets = [
        (1, 220.0, 5.5, True),
        (2, 460.0, 5.8, True),
        (3, 1250.0, 6.2, False),
        (4, 2350.0, 6.5, False),
        (5, 4800.0, 6.8, False),
        (6, 5180.0, 6.9, False),
        (7, 3600.0, 0.0, False),
    ]
    for j, target_d, speed_mps, want_route in targets:
        pool = routing_pool if (want_route and len(routing_pool) >= 2) else long_pool
        candidates = [e for e in pool if e[0] not in used_edges] or pool
        chosen = min(candidates, key=lambda e: abs(e[6] - target_d))
        used_edges.add(chosen[0])
        wid = 300 + 10 * (elder - 1) + j
        fwd = (j % 2 == 1)
        conn.execute(
            """
            INSERT INTO sw.demo_worker_patrol(user_id,district,edge_id,progress,forward,speed_mps,anchor_geom)
            VALUES (%s,%s,%s,0.5,%s,%s,public.ST_SetSRID(public.ST_MakePoint(%s,%s),4549))
            ON CONFLICT (user_id) DO UPDATE SET
                edge_id=excluded.edge_id, progress=0.5, forward=excluded.forward,
                speed_mps=excluded.speed_mps, anchor_geom=excluded.anchor_geom
            """,
            (wid, district, chosen[0], fwd, speed_mps, home_x, home_y),
        )
        conn.execute(
            """
            UPDATE sw.worker_location wl
            SET geom = public.ST_LineInterpolatePoint(e.geom, 0.5)
            FROM sw.demo_patrol_edge e
            WHERE e.edge_id = %s AND wl.user_id = %s
            """,
            (chosen[0], wid),
        )
    print(f"patrol {district}: {len(kept)} land road segments ({len(routing_pool)} routing)")
    return cur_id


def build_drive_edges(conn: psycopg.Connection) -> None:
    """构建全四城区统一连通的车行道路网（保留桥梁跨河，剔除步道/台阶/非桥涉水段）。"""
    conn.execute("RESET ROLE")
    raw_lines = conn.execute(
        """
        WITH dumped AS (
            SELECT r.district,
                   coalesce(r.tags->>'bridge', '') AS bridge,
                   coalesce(r.tags->>'tunnel', '') AS tunnel,
                   (public.ST_Dump(r.geom)).geom AS geom
            FROM hangzhou_osm.road r
            WHERE r.category IN (
                'motorway','motorway_link','trunk','trunk_link',
                'primary','primary_link','secondary','secondary_link',
                'tertiary','tertiary_link','unclassified','residential',
                'living_street','service','road'
            )
              AND coalesce(r.tags->>'access', '') NOT IN ('private','no')
        )
        SELECT d.district, public.ST_AsEWKB(d.geom)
        FROM dumped d
        WHERE public.GeometryType(d.geom) = 'LINESTRING'
          AND (
              d.bridge = 'yes'
              OR d.tunnel = 'yes'
              OR NOT EXISTS (
                  SELECT 1 FROM hangzhou_osm.water w WHERE public.ST_Intersects(w.geom, d.geom)
              )
          )
        """
    ).fetchall()
    conn.execute("SET LOCAL ROLE sw_owner")

    node_ids: dict[tuple[int, int], int] = {}
    adj: dict[int, list[int]] = {}
    seen_pairs: set[tuple[int, int]] = set()
    edges: list[tuple[int, str, int, int, float, float, float, float, float]] = []

    def get_node(x: float, y: float) -> int:
        key = (round(x, 1), round(y, 1))
        nid = node_ids.get(key)
        if nid is None:
            nid = len(node_ids) + 1
            node_ids[key] = nid
            adj[nid] = []
        return nid

    cur_id = 1
    for district, wkb in raw_lines:
        geom = shapely.from_wkb(bytes(wkb))
        coords = list(geom.coords)
        for a, b in zip(coords, coords[1:]):
            ax, ay = float(a[0]), float(a[1])
            bx, by = float(b[0]), float(b[1])
            seg_len = math.hypot(bx - ax, by - ay)
            if seg_len < 0.5:
                continue
            u = get_node(ax, ay)
            v = get_node(bx, by)
            if u == v:
                continue
            pair = (u, v) if u < v else (v, u)
            if pair in seen_pairs:
                continue
            seen_pairs.add(pair)
            e_idx = len(edges)
            edges.append((cur_id, str(district), u, v, seg_len, ax, ay, bx, by))
            adj[u].append(e_idx)
            adj[v].append(e_idx)
            cur_id += 1

    # 仅保留全四城区最大连通车行分量，杜绝孤立小段导致寻路失败
    seen_nodes: set[int] = set()
    best_edges: set[int] = set()
    for start_node in adj:
        if start_node in seen_nodes:
            continue
        seen_nodes.add(start_node)
        queue: deque[int] = deque([start_node])
        comp_edges: set[int] = set()
        while queue:
            node = queue.popleft()
            for e_idx in adj[node]:
                if e_idx in comp_edges:
                    continue
                comp_edges.add(e_idx)
                _, _, u, v, *_ = edges[e_idx]
                if u not in seen_nodes:
                    seen_nodes.add(u)
                    queue.append(u)
                if v not in seen_nodes:
                    seen_nodes.add(v)
                    queue.append(v)
        if len(comp_edges) > len(best_edges):
            best_edges = comp_edges

    kept = [edges[i] for i in sorted(best_edges)]
    with conn.cursor().copy(
        "COPY sw.drive_edge(edge_id,district,source,target,length_m,geom) FROM STDIN"
    ) as copy:
        for edge_id, district, u, v, length_m, ax, ay, bx, by in kept:
            copy.write_row((edge_id, district, u, v, length_m, f"SRID=4549;LINESTRING({ax} {ay},{bx} {by})"))
    print(f"drive_edge (4 districts connected): {len(kept)} road segments")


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
    next_edge_id = 1
    for elder, walk in enumerate(json.loads(source.read_text(encoding="utf8")), 2):
        walk["history"] = history[walk["district"]]
        conn.execute("SELECT sw.install_walk(%s::int,%s)", (elder, Jsonb(walk)))
        if routing:
            load_graph(conn, walk)
        next_edge_id = build_patrol_edges_and_place_workers(conn, elder, walk, routing, next_edge_id)
        if elder in (3, 4):
            conn.execute("SELECT sw.switch_walk(%s::int,%s::int)", (elder, elder - 2))
            conn.execute("SELECT sw.demo_replay(-1,true,NULL,%s::int)", (elder,))
    if routing:
        build_drive_edges(conn)
        conn.execute("ANALYZE sw.route_vertex")
        conn.execute("ANALYZE sw.route_edge")
        conn.execute("ANALYZE sw.drive_edge")
    conn.execute("ANALYZE sw.demo_patrol_edge")
    # 根据离线 OSM 道路和水体边界选取模拟点，与正常/偏离路线保持缓冲。
    zones = json.loads(Path(__file__).with_name("sample_zones.json").read_text(encoding="utf8"))
    for z in zones:
        conn.execute(
            """INSERT INTO sw.danger_zone(name,zone_type,is_forbidden,geom)
               VALUES(%s,'community',%s,ST_Buffer(ST_Transform(ST_SetSRID(ST_MakePoint(%s,%s),4326),4549),8))""",
            (z["name"], z["forbidden"], *z["point"]),
        )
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
    conn.execute(
        "SELECT setval('sw.device_binding_binding_id_seq', GREATEST(1005, (SELECT coalesce(max(binding_id), 1) FROM sw.device_binding)))"
    )
    conn.execute(
        "SELECT setval('sw.habit_corridor_corridor_id_seq', GREATEST(6, (SELECT coalesce(max(corridor_id), 1) FROM sw.habit_corridor)))"
    )
