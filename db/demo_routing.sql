-- 仅由 import_walks.py 在已启用 pgRouting 的临时演示库中安装。
CREATE TABLE sw.route_vertex (
    district text NOT NULL, id bigint NOT NULL, geom public.geometry(Point,4549) NOT NULL,
    PRIMARY KEY (district,id)
);
CREATE INDEX route_vertex_gist ON sw.route_vertex USING gist(geom);
CREATE TABLE sw.route_edge (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY, district text NOT NULL,
    source bigint NOT NULL, target bigint NOT NULL, cost double precision NOT NULL
);
CREATE INDEX route_edge_area ON sw.route_edge(district);

-- 只读取公共道路，不读取任何账号或任务。优先走步行路网 sw.route_vertex/sw.route_edge，
-- 若起终点超出 1.8km 步行子图（如延长行程末点或远距巡逻网格员），自动回退到 6km 连通陆地巡逻路网 sw.demo_patrol_edge。
CREATE OR REPLACE FUNCTION sw.walk_path(district text, origin public.geometry, destination public.geometry)
RETURNS public.geometry LANGUAGE plpgsql STABLE STRICT SECURITY DEFINER
SET search_path = pg_catalog, sw, routing, pg_temp AS $$
DECLARE
    a bigint;
    b bigint;
    line public.geometry;
BEGIN
    SELECT v.id INTO a FROM sw.route_vertex v WHERE v.district=$1
      AND public.ST_DWithin(v.geom,origin,120) ORDER BY v.geom OPERATOR(public.<->) origin LIMIT 1;
    SELECT v.id INTO b FROM sw.route_vertex v WHERE v.district=$1
      AND public.ST_DWithin(v.geom,destination,120) ORDER BY v.geom OPERATOR(public.<->) destination LIMIT 1;
    IF a IS NOT NULL AND b IS NOT NULL AND a <> b THEN
        SELECT public.ST_MakeLine(v.geom ORDER BY p.seq) INTO line
        FROM routing.pgr_dijkstra(
            format('SELECT id,source,target,cost FROM sw.route_edge WHERE district=%L',$1),
            a,b,false
        ) p JOIN sw.route_vertex v ON v.district=$1 AND v.id=p.node;
    END IF;

    IF (line IS NULL OR public.ST_NPoints(line) < 2) AND to_regclass('sw.demo_patrol_edge') IS NOT NULL THEN
        SELECT CASE
                 WHEN public.ST_Distance(public.ST_StartPoint(e.geom), origin) <= public.ST_Distance(public.ST_EndPoint(e.geom), origin)
                 THEN e.source ELSE e.target
               END
          INTO a
        FROM sw.demo_patrol_edge e
        WHERE e.district = $1 AND public.ST_DWithin(e.geom, origin, 600)
        ORDER BY e.geom OPERATOR(public.<->) origin
        LIMIT 1;

        SELECT CASE
                 WHEN public.ST_Distance(public.ST_StartPoint(e.geom), destination) <= public.ST_Distance(public.ST_EndPoint(e.geom), destination)
                 THEN e.source ELSE e.target
               END
          INTO b
        FROM sw.demo_patrol_edge e
        WHERE e.district = $1 AND public.ST_DWithin(e.geom, destination, 600)
        ORDER BY e.geom OPERATOR(public.<->) destination
        LIMIT 1;

        IF a IS NOT NULL AND b IS NOT NULL AND a <> b THEN
            WITH p AS MATERIALIZED (
                SELECT seq, node, edge
                FROM routing.pgr_dijkstra(
                    format('SELECT edge_id AS id, source, target, length_m AS cost FROM sw.demo_patrol_edge WHERE district=%L', $1),
                    a, b, false
                )
            ), tail_seq AS (
                SELECT max(seq) AS max_seq FROM p WHERE edge <> -1
            ), pts AS (
                SELECT p.seq, 0 AS ord,
                       CASE WHEN p.node = e.source THEN public.ST_StartPoint(e.geom) ELSE public.ST_EndPoint(e.geom) END AS pt
                FROM p JOIN sw.demo_patrol_edge e ON e.edge_id = p.edge AND e.district = $1
                UNION ALL
                SELECT p.seq, 1 AS ord,
                       CASE WHEN p.node = e.source THEN public.ST_EndPoint(e.geom) ELSE public.ST_StartPoint(e.geom) END AS pt
                FROM p
                JOIN sw.demo_patrol_edge e ON e.edge_id = p.edge AND e.district = $1
                JOIN tail_seq t ON p.seq = t.max_seq
            )
            SELECT public.ST_MakeLine(pt ORDER BY seq, ord) INTO line FROM pts;
        END IF;
    END IF;

    IF line IS NULL OR public.ST_NPoints(line) < 2 THEN RETURN NULL; END IF;
    RETURN line;
END $$;

-- 全四城区连通车行道路网（由 import_walks.py 从 hangzhou_osm.road 导入，含桥梁，剔除步道/台阶/非桥涉水段）。
CREATE TABLE sw.drive_edge (
    edge_id bigint PRIMARY KEY,
    district text NOT NULL,
    source bigint NOT NULL,
    target bigint NOT NULL,
    length_m double precision NOT NULL CHECK (length_m > 0),
    geom public.geometry(LineString,4549) NOT NULL
);
CREATE INDEX drive_edge_src_idx ON sw.drive_edge(source);
CREATE INDEX drive_edge_tgt_idx ON sw.drive_edge(target);
CREATE INDEX drive_edge_gist ON sw.drive_edge USING gist(geom);

-- 全四城区车行救护/出租车路网寻路：支持跨区医院与过桥，按外包框局部子图加速，并自动消除首尾 180° 折返。
CREATE OR REPLACE FUNCTION sw.drive_path(origin public.geometry, destination public.geometry)
RETURNS public.geometry LANGUAGE plpgsql STABLE STRICT SECURITY DEFINER
SET search_path = pg_catalog, sw, routing, pg_temp AS $$
DECLARE
    e_start sw.drive_edge%ROWTYPE;
    e_end sw.drive_edge%ROWTYPE;
    start_proj public.geometry;
    end_proj public.geometry;
    a bigint;
    b bigint;
    bbox_buf public.geometry;
    sub_sql text;
    line public.geometry;
    first_edge_id bigint;
    last_edge_id bigint;
    n_pts integer;
BEGIN
    SELECT e.* INTO e_start
    FROM sw.drive_edge e
    WHERE public.ST_DWithin(e.geom, origin, 1200)
    ORDER BY e.geom OPERATOR(public.<->) origin
    LIMIT 1;

    SELECT e.* INTO e_end
    FROM sw.drive_edge e
    WHERE public.ST_DWithin(e.geom, destination, 1200)
    ORDER BY e.geom OPERATOR(public.<->) destination
    LIMIT 1;

    IF e_start.edge_id IS NULL OR e_end.edge_id IS NULL THEN
        RETURN NULL;
    END IF;

    start_proj := public.ST_ClosestPoint(e_start.geom, origin);
    end_proj := public.ST_ClosestPoint(e_end.geom, destination);

    -- 若起终点吸附到同一条路段，直接沿该路段连接，零斜切。
    IF e_start.edge_id = e_end.edge_id THEN
        line := public.ST_MakeLine(start_proj, end_proj);
        IF public.ST_Distance(origin, start_proj) > 1.0 THEN
            line := public.ST_AddPoint(line, origin, 0);
        END IF;
        IF public.ST_Distance(end_proj, destination) > 1.0 THEN
            line := public.ST_AddPoint(line, destination);
        END IF;
        RETURN line;
    END IF;

    a := CASE
           WHEN public.ST_Distance(public.ST_StartPoint(e_start.geom), start_proj) <= public.ST_Distance(public.ST_EndPoint(e_start.geom), start_proj)
           THEN e_start.source ELSE e_start.target
         END;
    b := CASE
           WHEN public.ST_Distance(public.ST_StartPoint(e_end.geom), end_proj) <= public.ST_Distance(public.ST_EndPoint(e_end.geom), end_proj)
           THEN e_end.source ELSE e_end.target
         END;

    IF a = b THEN
        line := public.ST_MakeLine(
            ARRAY[start_proj, (CASE WHEN a = e_start.source THEN public.ST_StartPoint(e_start.geom) ELSE public.ST_EndPoint(e_start.geom) END), end_proj]
        );
        IF public.ST_Distance(origin, start_proj) > 1.0 THEN
            line := public.ST_AddPoint(line, origin, 0);
        END IF;
        IF public.ST_Distance(end_proj, destination) > 1.0 THEN
            line := public.ST_AddPoint(line, destination);
        END IF;
        RETURN line;
    END IF;

    -- 先用起终点外包框 + 3500m 缓冲的局部子图寻路，显著缩短 pgr_dijkstra 耗时；不通时再回退全图。
    bbox_buf := public.ST_Expand(public.ST_Envelope(public.ST_MakeLine(origin, destination)), 3500.0);
    sub_sql := format(
        'SELECT edge_id AS id, source, target, length_m AS cost FROM sw.drive_edge WHERE geom OPERATOR(public.&&) %L::public.geometry',
        public.ST_AsEWKT(bbox_buf)
    );
    WITH p AS MATERIALIZED (
        SELECT seq, node, edge
        FROM routing.pgr_dijkstra(sub_sql, a, b, false)
    ), tail_seq AS (
        SELECT min(seq) AS min_seq, max(seq) AS max_seq FROM p WHERE edge <> -1
    ), pts AS (
        SELECT p.seq, 0 AS ord,
               CASE WHEN p.node = e.source THEN public.ST_StartPoint(e.geom) ELSE public.ST_EndPoint(e.geom) END AS pt
        FROM p JOIN sw.drive_edge e ON e.edge_id = p.edge
        UNION ALL
        SELECT p.seq, 1 AS ord,
               CASE WHEN p.node = e.source THEN public.ST_EndPoint(e.geom) ELSE public.ST_StartPoint(e.geom) END AS pt
        FROM p
        JOIN sw.drive_edge e ON e.edge_id = p.edge
        JOIN tail_seq t ON p.seq = t.max_seq
    )
    SELECT public.ST_MakeLine(pt ORDER BY seq, ord),
           (SELECT p.edge FROM p, tail_seq t WHERE p.seq = t.min_seq LIMIT 1),
           (SELECT p.edge FROM p, tail_seq t WHERE p.seq = t.max_seq LIMIT 1)
      INTO line, first_edge_id, last_edge_id
      FROM pts;

    IF line IS NULL OR public.ST_NPoints(line) < 2 THEN
        WITH p AS MATERIALIZED (
            SELECT seq, node, edge
            FROM routing.pgr_dijkstra(
                'SELECT edge_id AS id, source, target, length_m AS cost FROM sw.drive_edge',
                a, b, false
            )
        ), tail_seq AS (
            SELECT min(seq) AS min_seq, max(seq) AS max_seq FROM p WHERE edge <> -1
        ), pts AS (
            SELECT p.seq, 0 AS ord,
                   CASE WHEN p.node = e.source THEN public.ST_StartPoint(e.geom) ELSE public.ST_EndPoint(e.geom) END AS pt
            FROM p JOIN sw.drive_edge e ON e.edge_id = p.edge
            UNION ALL
            SELECT p.seq, 1 AS ord,
                   CASE WHEN p.node = e.source THEN public.ST_EndPoint(e.geom) ELSE public.ST_StartPoint(e.geom) END AS pt
            FROM p
            JOIN sw.drive_edge e ON e.edge_id = p.edge
            JOIN tail_seq t ON p.seq = t.max_seq
        )
        SELECT public.ST_MakeLine(pt ORDER BY seq, ord),
               (SELECT p.edge FROM p, tail_seq t WHERE p.seq = t.min_seq LIMIT 1),
               (SELECT p.edge FROM p, tail_seq t WHERE p.seq = t.max_seq LIMIT 1)
          INTO line, first_edge_id, last_edge_id
          FROM pts;
    END IF;

    IF line IS NULL OR public.ST_NPoints(line) < 2 THEN
        RETURN NULL;
    END IF;

    -- 精确沿首尾边接入最近投影点：消除斜切接驳与首尾 180° 折返
    IF first_edge_id = e_start.edge_id THEN
        line := public.ST_SetPoint(line, 0, start_proj);
    ELSIF public.ST_Distance(start_proj, public.ST_StartPoint(line)) > 1.0 THEN
        line := public.ST_AddPoint(line, start_proj, 0);
    END IF;

    n_pts := public.ST_NPoints(line);
    IF last_edge_id = e_end.edge_id THEN
        line := public.ST_SetPoint(line, n_pts - 1, end_proj);
    ELSIF public.ST_Distance(end_proj, public.ST_EndPoint(line)) > 1.0 THEN
        line := public.ST_AddPoint(line, end_proj);
    END IF;

    -- 补接真实起终点垂距短接驳段（距离 > 1m）
    IF public.ST_Distance(public.ST_StartPoint(line), origin) > 1.0 THEN
        line := public.ST_AddPoint(line, origin, 0);
    END IF;
    IF public.ST_Distance(public.ST_EndPoint(line), destination) > 1.0 THEN
        line := public.ST_AddPoint(line, destination);
    END IF;
    RETURN line;
END $$;
GRANT EXECUTE ON FUNCTION sw.drive_path(public.geometry, public.geometry) TO sw_backend, sw_worker, sw_elder, sw_family;

-- 优先走全四城区连通车行路网 sw.drive_path（支持跨区医院与过桥），失败时回退到 sw.walk_path；首尾距离 > 1m 时补接实际起终点。
CREATE OR REPLACE FUNCTION sw.road_path(district text, origin public.geometry, destination public.geometry)
RETURNS public.geometry LANGUAGE plpgsql STABLE STRICT SECURITY DEFINER
SET search_path = pg_catalog, sw, routing, pg_temp AS $$
DECLARE
    line public.geometry;
BEGIN
    IF to_regclass('sw.drive_edge') IS NOT NULL THEN
        line := sw.drive_path(origin, destination);
        IF line IS NOT NULL AND public.ST_NPoints(line) >= 2 THEN
            RETURN line;
        END IF;
    END IF;
    line := sw.walk_path($1, origin, destination);
    IF line IS NULL OR public.ST_NPoints(line) < 2 THEN
        RETURN NULL;
    END IF;
    IF public.ST_Distance(public.ST_StartPoint(line), origin) > 1.0 THEN
        line := public.ST_AddPoint(line, origin, 0);
    END IF;
    IF public.ST_Distance(public.ST_EndPoint(line), destination) > 1.0 THEN
        line := public.ST_AddPoint(line, destination);
    END IF;
    RETURN line;
END $$;

-- 仅供演示后端按区读取初始网格员巡逻基准边与连通陆地路网，用于时间轴确定性同步（前进/后退）。
CREATE OR REPLACE FUNCTION sw.demo_patrol_snapshot(p_district text)
RETURNS jsonb LANGUAGE sql STABLE SECURITY DEFINER
SET search_path = pg_catalog, sw, pg_temp AS $$
    SELECT jsonb_build_object(
        'workers', coalesce((
            SELECT jsonb_agg(jsonb_build_object(
                'user_id', p.user_id,
                'edge_id', p.edge_id,
                'progress', p.progress,
                'forward', p.forward,
                'speed_mps', p.speed_mps,
                'on_duty', w.on_duty
            ) ORDER BY p.user_id)
            FROM sw.demo_worker_patrol p
            JOIN sw.worker_location w USING (user_id)
            WHERE p.district = p_district
        ), '[]'::jsonb),
        'edges', coalesce((
            SELECT jsonb_agg(jsonb_build_object(
                'id', e.edge_id,
                's', e.source,
                't', e.target,
                'len', e.length_m,
                'r', e.is_routing_edge,
                'ax', public.ST_X(public.ST_StartPoint(e.geom)),
                'ay', public.ST_Y(public.ST_StartPoint(e.geom)),
                'bx', public.ST_X(public.ST_EndPoint(e.geom)),
                'by', public.ST_Y(public.ST_EndPoint(e.geom))
            ))
            FROM sw.demo_patrol_edge e
            WHERE e.district = p_district
        ), '[]'::jsonb)
    );
$$;
REVOKE ALL ON FUNCTION sw.demo_patrol_snapshot(text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION sw.demo_patrol_snapshot(text) TO sw_backend;

-- 仅供演示后端批量更新指定时刻的网格员坐标（EPSG:4549）与时间戳。
CREATE OR REPLACE FUNCTION sw.demo_set_workers_batch(p_items jsonb, p_recorded_at timestamptz DEFAULT NULL)
RETURNS void LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, sw, pg_temp AS $$
DECLARE
    v_ts timestamptz := coalesce(p_recorded_at, sw.business_time(), transaction_timestamp());
BEGIN
    UPDATE sw.worker_location wl
    SET geom = public.ST_SetSRID(public.ST_MakePoint((item->>'x')::float8, (item->>'y')::float8), 4549),
        recorded_at = v_ts
    FROM jsonb_array_elements(p_items) AS item
    WHERE wl.user_id = (item->>'user_id')::bigint;
END $$;
REVOKE ALL ON FUNCTION sw.demo_set_workers_batch(jsonb, timestamptz) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION sw.demo_set_workers_batch(jsonb, timestamptz) TO sw_backend;
