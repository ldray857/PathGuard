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

-- 只读取公共道路，不读取任何账号或任务。仅返回相邻道路节点之间的路线。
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
    IF a IS NULL THEN RETURN NULL; END IF;
    SELECT v.id INTO b FROM sw.route_vertex v WHERE v.district=$1
      AND public.ST_DWithin(v.geom,destination,120) ORDER BY v.geom OPERATOR(public.<->) destination LIMIT 1;
    IF b IS NULL OR a=b THEN RETURN NULL; END IF;
    SELECT public.ST_MakeLine(v.geom ORDER BY p.seq) INTO line
    FROM routing.pgr_dijkstra(
        format('SELECT id,source,target,cost FROM sw.route_edge WHERE district=%L',$1),
        a,b,false
    ) p JOIN sw.route_vertex v ON v.district=$1 AND v.id=p.node;
    IF line IS NULL OR public.ST_NPoints(line) < 2 THEN RETURN NULL; END IF;
    RETURN line;
END $$;
