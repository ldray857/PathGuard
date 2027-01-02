-- 仅安装到临时演示库。四区独立建档。
BEGIN;
SET LOCAL ROLE sw_owner;
CREATE TABLE sw.demo_routes AS
SELECT eid, 0 AS mode, idx,recorded_at,geom,battery FROM sw.demo_points;
ALTER TABLE sw.demo_routes ADD PRIMARY KEY(eid,mode,idx);
CREATE TABLE sw.demo_worker_anchor (
    user_id bigint PRIMARY KEY REFERENCES sw.app_user(user_id),
    district text NOT NULL,
    anchor_geom public.geometry(Point,4549) NOT NULL,
    heading_deg double precision NOT NULL DEFAULT 0.0,
    speed_mps double precision NOT NULL DEFAULT 6.2
);
-- 真实陆地路网巡逻边（由 import_walks.py 从 hangzhou_osm.road 导入并严格剔除水域相交路段）。
CREATE TABLE sw.demo_patrol_edge (
    edge_id bigint PRIMARY KEY,
    district text NOT NULL,
    source bigint NOT NULL,
    target bigint NOT NULL,
    length_m double precision NOT NULL CHECK (length_m > 0),
    is_routing_edge boolean NOT NULL DEFAULT false,
    geom public.geometry(LineString,4549) NOT NULL
);
CREATE INDEX demo_patrol_edge_src_idx ON sw.demo_patrol_edge(district, source);
CREATE INDEX demo_patrol_edge_tgt_idx ON sw.demo_patrol_edge(district, target);
CREATE INDEX demo_patrol_edge_gist ON sw.demo_patrol_edge USING gist(geom);
CREATE TABLE sw.demo_worker_patrol (
    user_id bigint PRIMARY KEY REFERENCES sw.app_user(user_id),
    district text NOT NULL,
    edge_id bigint NOT NULL REFERENCES sw.demo_patrol_edge(edge_id),
    progress double precision NOT NULL DEFAULT 0.5 CHECK (progress BETWEEN 0.0 AND 1.0),
    forward boolean NOT NULL DEFAULT true,
    speed_mps double precision NOT NULL DEFAULT 6.2,
    anchor_geom public.geometry(Point,4549) NOT NULL
);
CREATE FUNCTION sw.install_walk(person int, w jsonb) RETURNS void
LANGUAGE plpgsql SET search_path=pg_catalog,sw,pg_temp AS $$
DECLARE
    bid int := 1000+person;
    fam_id int := 200+person;
    start_at timestamptz := '2026-12-28 08:00+08';
    title text := w->'places'->>1;
    duration interval;
    day_start timestamptz; hist jsonb; tid int;
BEGIN
    INSERT INTO sw.app_user(user_id,name,role,community)
    VALUES(100+person,w->>'name','elder',w->>'district');
    INSERT INTO sw.elder(elder_id,user_id,auto_assist_enabled) VALUES(person,100+person,true);
    INSERT INTO sw.device(device_id) VALUES(bid);
    INSERT INTO sw.device_binding(binding_id,device_id,elder_id,bind_time)
    VALUES(bid,bid,person,'2026-12-01 00:00+08');
    INSERT INTO sw.care_access(elder_id,user_id,scope,valid_from)
    VALUES (person,fam_id,'location','2026-12-01 00:00+08'),
           (person,fam_id,'alert','2026-12-01 00:00+08'),
           (person,fam_id,'assist','2026-12-01 00:00+08'),
           (person,fam_id,'health','2026-12-01 00:00+08');

    INSERT INTO sw.demo_routes
    SELECT person,m,(n-1)::int,start_at+(n-1)*interval '10 seconds',
           public.ST_Transform(public.ST_SetSRID(public.ST_MakePoint(
             (fix->'point'->>1)::float8,(fix->'point'->>0)::float8),4326),4549),90
    FROM generate_series(0,1) m CROSS JOIN LATERAL
      jsonb_array_elements(w->(CASE WHEN m=0 THEN 'normal' ELSE 'detour' END)->'fixes')
      WITH ORDINALITY f(fix,n);
    -- 先按单程起终点登记熟悉地点（家与目的地），随后扩展为 >=1h 的完整晨练/绕行轨迹。
    SELECT max(recorded_at)-start_at INTO duration FROM sw.demo_routes WHERE eid=person AND mode=0;
    INSERT INTO sw.familiar_place(elder_id,created_by,name,place_type,geom,radius_m)
    SELECT person,100+person,CASE WHEN idx=0 THEN w->'places'->>0 ELSE title END,
           CASE WHEN idx=0 THEN 'home' ELSE 'destination' END,geom,25
    FROM sw.demo_routes WHERE eid=person AND mode=0 AND recorded_at IN(start_at,start_at+duration);
    -- 日常出行（mode=0）扩展为 >=60 分钟的自然往返晨练（全程留在走廊与常去地点内，0 误报）。
    DECLARE
        base_n int;
        last_idx int;
        home_g public.geometry(Point,4549);
        dest_g public.geometry(Point,4549);
    BEGIN
        SELECT count(*), max(idx) INTO base_n, last_idx FROM sw.demo_routes WHERE eid=person AND mode=0;
        SELECT geom INTO home_g FROM sw.demo_routes WHERE eid=person AND mode=0 AND idx=0;
        SELECT geom INTO dest_g FROM sw.demo_routes WHERE eid=person AND mode=0 AND idx=last_idx;
        IF (base_n - 1) * 10 >= 1600 THEN
            -- 公园休憩 6 分钟（36 个 10s 采样）后原路返程
            INSERT INTO sw.demo_routes
            SELECT person,0,last_idx+i,start_at+(last_idx+i)*interval '10 seconds',dest_g,90
            FROM generate_series(1,36) i;
            INSERT INTO sw.demo_routes
            SELECT person,0,last_idx+36+(last_idx-r.idx),start_at+(last_idx+36+(last_idx-r.idx))*interval '10 seconds',r.geom,90
            FROM sw.demo_routes r WHERE r.eid=person AND r.mode=0 AND r.idx BETWEEN 0 AND last_idx-1;
        ELSE
            -- 短路线两次往返并穿插 3 分钟休憩（18 个 10s 采样），覆盖 >=63 分钟
            INSERT INTO sw.demo_routes
            SELECT person,0,last_idx+i,start_at+(last_idx+i)*interval '10 seconds',dest_g,90
            FROM generate_series(1,18) i;
            INSERT INTO sw.demo_routes
            SELECT person,0,last_idx+18+(last_idx-r.idx),start_at+(last_idx+18+(last_idx-r.idx))*interval '10 seconds',r.geom,90
            FROM sw.demo_routes r WHERE r.eid=person AND r.mode=0 AND r.idx BETWEEN 0 AND last_idx-1;
            INSERT INTO sw.demo_routes
            SELECT person,0,2*last_idx+18+i,start_at+(2*last_idx+18+i)*interval '10 seconds',home_g,90
            FROM generate_series(1,18) i;
            INSERT INTO sw.demo_routes
            SELECT person,0,2*last_idx+36+r.idx,start_at+(2*last_idx+36+r.idx)*interval '10 seconds',r.geom,90
            FROM sw.demo_routes r WHERE r.eid=person AND r.mode=0 AND r.idx BETWEEN 1 AND last_idx;
            INSERT INTO sw.demo_routes
            SELECT person,0,3*last_idx+36+i,start_at+(3*last_idx+36+i)*interval '10 seconds',dest_g,90
            FROM generate_series(1,18) i;
            INSERT INTO sw.demo_routes
            SELECT person,0,3*last_idx+54+(last_idx-r.idx),start_at+(3*last_idx+54+(last_idx-r.idx))*interval '10 seconds',r.geom,90
            FROM sw.demo_routes r WHERE r.eid=person AND r.mode=0 AND r.idx BETWEEN 0 AND last_idx-1;
        END IF;
    END;
    -- 走错路（mode=1）衔接真实 OSM 道路延伸段至 62 分钟（3720s，373 点，全程无滞留/徘徊误升级）。
    IF w ? 'detour_ext' THEN
        INSERT INTO sw.demo_routes
        SELECT person,1,p.idx+n::int,p.recorded_at+n::int*interval '10 seconds',
               public.ST_Transform(public.ST_SetSRID(public.ST_MakePoint(
                 (pt->>1)::float8,(pt->>0)::float8),4326),4549),90
        FROM (SELECT idx,recorded_at FROM sw.demo_routes WHERE eid=person AND mode=1 ORDER BY idx DESC LIMIT 1) p
        CROSS JOIN LATERAL jsonb_array_elements(w->'detour_ext') WITH ORDINALITY e(pt,n);
    END IF;
    INSERT INTO sw.demo_routes SELECT person,2,idx,recorded_at,geom,battery
      FROM sw.demo_routes WHERE eid=person AND mode=1;
    INSERT INTO sw.demo_routes
    SELECT person,2,idx+i,recorded_at+i*interval '10 seconds',geom,battery
    FROM (SELECT * FROM sw.demo_routes WHERE eid=person AND mode=1 ORDER BY idx DESC LIMIT 1) p,
         generate_series(1,36) i;
    -- 沿偏离路线最后 15 个采样间隔来回两次，累计 600 秒，首尾相同。
    INSERT INTO sw.demo_routes SELECT person,3,idx,recorded_at,geom,battery
      FROM sw.demo_routes WHERE eid=person AND mode=1;
    INSERT INTO sw.demo_routes
    SELECT person,3,p.idx+i,p.recorded_at+i*interval '10 seconds',r.geom,r.battery
      FROM (SELECT idx,recorded_at FROM sw.demo_routes WHERE eid=person AND mode=1 ORDER BY idx DESC LIMIT 1) p
      CROSS JOIN generate_series(1,60) i
      JOIN sw.demo_routes r ON r.eid=person AND r.mode=1 AND r.idx=p.idx-15+abs(i%30-15);
    SELECT max(recorded_at)-start_at INTO duration FROM sw.demo_routes WHERE eid=person AND mode=0;
    INSERT INTO sw.demo_clock(active_eid,idx,sim_time,offline) VALUES(person,-1,start_at,false);
    INSERT INTO sw.device_event(binding_id,recorded_at,event_type,value,note)
    VALUES (bid,start_at,'heart_rate',72,'出发静息心率'),
           (bid,start_at+interval '5 minutes','heart_rate',78,'行进初期心率');
    INSERT INTO sw.demo_points SELECT eid,idx,recorded_at,geom,battery FROM sw.demo_routes WHERE eid=person AND mode=0;
    -- 每个城区配置 7 名网格员（共 28 名），分布在老人家周边 0.3–6.1km，支持动态巡逻移动。
    INSERT INTO sw.app_user(user_id,name,role,community)
    SELECT 300+10*(person-1)+j,
           (ARRAY[
             '张明','李伟','王静','陈涛','刘芳','周强','赵琳',
             '吴鹏','徐敏','孙磊','朱红','马超','胡斌','郭燕',
             '林杰','何平','高健','罗雪','郑辉','梁爽','谢斌',
             '宋凯','唐洁','韩飞','冯涛','曹勇','彭丽','邓旭'
           ])[7*(person-2)+j],
           'worker',
           w->>'district'
    FROM generate_series(1,7) j;
    INSERT INTO sw.worker_location(user_id,recorded_at,geom,on_duty)
    SELECT 300+10*(person-1)+j,
           start_at,
           public.ST_Translate(
             p.geom,
             (ARRAY[320.0,1100.0,2250.0,3450.0,4820.0,5180.0,6050.0])[j]
               * cos(radians((ARRAY[30.0,115.0,205.0,295.0,65.0,160.0,250.0])[j] + (person-2)*22.0)),
             (ARRAY[320.0,1100.0,2250.0,3450.0,4820.0,5180.0,6050.0])[j]
               * sin(radians((ARRAY[30.0,115.0,205.0,295.0,65.0,160.0,250.0])[j] + (person-2)*22.0))
           ),
           (j <= 6)
    FROM sw.demo_points p CROSS JOIN generate_series(1,7) j WHERE eid=person AND idx=0;
    INSERT INTO sw.demo_worker_anchor(user_id,district,anchor_geom,heading_deg,speed_mps)
    SELECT 300+10*(person-1)+j,
           w->>'district',
           p.geom,
           ((j*57 + person*31) % 360)::float8,
           (ARRAY[5.5,5.8,6.2,6.5,6.8,6.9,0.0])[j]
    FROM sw.demo_points p CROSS JOIN generate_series(1,7) j WHERE eid=person AND idx=0;
    FOR hist IN SELECT value FROM jsonb_array_elements(w->'history') LOOP
        tid := 16-(hist->>'days')::int;
        IF tid>=6 THEN tid:=tid+1; END IF;
        day_start := start_at-(hist->>'days')::int*interval '1 day'+(hist->>'minutes')::int*interval '1 minute';
        INSERT INTO sw.trip(binding_id,trip_id,route_name,started_at,ended_at,is_habit_sample,confirmed_by)
        VALUES(bid,tid,title,day_start,day_start+jsonb_array_length(hist->'points')*interval '10 seconds',true,fam_id);
        INSERT INTO sw.location_log(binding_id,trip_id,recorded_at,received_at,geom,battery)
        SELECT bid,tid,day_start+(n-1)*interval '10 seconds',day_start+(n-1)*interval '10 seconds',
          public.ST_Transform(public.ST_SetSRID(public.ST_MakePoint((pt->>1)::float8,(pt->>0)::float8),4326),4549),90
        FROM jsonb_array_elements(hist->'points') WITH ORDINALITY f(pt,n) ORDER BY n;
    END LOOP;
    INSERT INTO sw.trip(binding_id,trip_id,route_name,started_at,ended_at)
    VALUES(bid,6,title,start_at,start_at+duration+interval '10 seconds');
    INSERT INTO sw.habit_corridor(corridor_id,elder_id,route_name,day_type,start_time,end_time)
    VALUES(person,person,title,'daily','08:00','10:00');
    PERFORM sw.fn_rebuild_habit_corridor(person);
    IF person=5 THEN
        -- 单独的第二条早间时段（08:30–10:00），前移 15 天（2026-12-08..12-12，避免与 12-13..12-27 重叠）并用 5 趟模拟历史建模。
        INSERT INTO sw.trip(binding_id,trip_id,route_name,started_at,ended_at,is_habit_sample,confirmed_by)
        SELECT bid,trip_id+20,route_name,
               started_at-interval '15 days'+interval '30 minutes',
               ended_at-interval '15 days'+interval '30 minutes',
               true,fam_id
        FROM sw.trip WHERE binding_id=bid AND trip_id BETWEEN 12 AND 16;
        INSERT INTO sw.location_log(binding_id,trip_id,recorded_at,received_at,geom,battery)
        SELECT bid,trip_id+20,
               recorded_at-interval '15 days'+interval '30 minutes',
               received_at-interval '15 days'+interval '30 minutes',
               geom,battery
        FROM sw.location_log WHERE binding_id=bid AND trip_id BETWEEN 12 AND 16 ORDER BY recorded_at;
        INSERT INTO sw.habit_corridor(corridor_id,elder_id,route_name,day_type,start_time,end_time)
        VALUES(6,person,title,'daily','08:30','10:00');
        PERFORM sw.fn_rebuild_habit_corridor(6);
    END IF;
    DELETE FROM sw.elder_latest_state WHERE elder_id=person;
END $$;
REVOKE ALL ON FUNCTION sw.install_walk(int,jsonb) FROM PUBLIC;

CREATE FUNCTION sw.switch_walk(person int, scenario int) RETURNS jsonb
LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,sw,pg_temp AS $$
DECLARE
    first_out int;
BEGIN
    IF NOT EXISTS (SELECT 1 FROM sw.demo_routes WHERE eid=person AND mode=scenario)
      THEN RAISE EXCEPTION '未知回放场景'; END IF;
    PERFORM 1 FROM sw.demo_clock WHERE active_eid=person FOR UPDATE;
    DELETE FROM sw.demo_points WHERE eid=person;
    INSERT INTO sw.demo_points SELECT eid,idx,recorded_at,geom,battery FROM sw.demo_routes
      WHERE eid=person AND mode=scenario;
    IF scenario>0 THEN
        SELECT min(idx) INTO first_out FROM (
          SELECT idx,
                 (idx - lag(idx, 2) OVER (ORDER BY idx) = 2) AS contiguous_3,
                 bool_and(outside_point) OVER (ORDER BY idx ROWS BETWEEN 2 PRECEDING AND CURRENT ROW) AS outside
          FROM (
            SELECT p.idx,NOT bool_or(public.ST_Covers(c.geom,p.geom)) AS outside_point
            FROM sw.demo_points p JOIN sw.habit_corridor c ON c.elder_id=p.eid
             AND c.geom IS NOT NULL AND sw.fn_is_corridor_active_at(c.day_type,c.start_time,c.end_time,p.recorded_at,15)
            WHERE p.eid=person GROUP BY p.idx
          ) points
        ) x WHERE contiguous_3 AND outside;
    END IF;
    UPDATE sw.demo_clock SET mode=scenario,first_deviation=first_out WHERE active_eid=person;
    RETURN sw.demo_replay(0,true,NULL,person);
END $$;
REVOKE ALL ON FUNCTION sw.switch_walk(int,int) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION sw.switch_walk(int,int) TO sw_backend;

CREATE FUNCTION sw.demo_tick_workers(step_seconds double precision DEFAULT 10.0, skip_user_ids bigint[] DEFAULT '{}')
RETURNS integer LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,sw,pg_temp AS $$
DECLARE
    rec RECORD;
    cur_edge sw.demo_patrol_edge%ROWTYPE;
    next_edge sw.demo_patrol_edge%ROWTYPE;
    rem_m float8;
    new_prog float8;
    new_fwd boolean;
    cur_node bigint;
    p_pos public.geometry(Point,4549);
    p_a public.geometry(Point,4549);
    p_b public.geometry(Point,4549);
    heading float8;
    must_route boolean;
    hops integer;
    moved integer := 0;
    now_ts timestamptz := coalesce(sw.business_time(), transaction_timestamp());
BEGIN
    IF NOT pg_try_advisory_xact_lock(hashtext('sw.demo_tick_workers')) THEN
        RETURN 0;
    END IF;
    FOR rec IN
        SELECT p.user_id, p.district, p.edge_id, p.progress, p.forward, p.speed_mps, p.anchor_geom, w.on_duty
        FROM sw.demo_worker_patrol p
        JOIN sw.worker_location w USING (user_id)
        WHERE w.on_duty = true AND NOT coalesce(p.user_id = ANY(array_remove(skip_user_ids, NULL)), false)
        ORDER BY p.user_id
    LOOP
        SELECT * INTO cur_edge FROM sw.demo_patrol_edge WHERE edge_id = rec.edge_id;
        IF NOT FOUND THEN CONTINUE; END IF;
        must_route := ((rec.user_id % 10) IN (1, 2) AND cur_edge.is_routing_edge);
        rem_m := greatest(0.0, rec.speed_mps * coalesce(step_seconds, 0.0));
        new_prog := rec.progress;
        new_fwd := rec.forward;
        hops := 0;
        WHILE rem_m > 0 AND hops < 8 LOOP
            IF new_fwd THEN
                IF rem_m < (1.0 - new_prog) * cur_edge.length_m THEN
                    new_prog := new_prog + rem_m / cur_edge.length_m;
                    rem_m := 0;
                ELSE
                    rem_m := rem_m - (1.0 - new_prog) * cur_edge.length_m;
                    cur_node := cur_edge.target;
                    new_prog := 1.0;
                    SELECT e.* INTO next_edge
                    FROM sw.demo_patrol_edge e
                    WHERE e.district = rec.district
                      AND (e.source = cur_node OR e.target = cur_node)
                      AND e.edge_id <> cur_edge.edge_id
                      AND (NOT must_route OR e.is_routing_edge)
                    ORDER BY
                      CASE WHEN public.ST_Distance(public.ST_LineInterpolatePoint(cur_edge.geom, 1.0), rec.anchor_geom) > 5300.0
                           THEN public.ST_Distance(public.ST_LineInterpolatePoint(e.geom, 0.5), rec.anchor_geom)
                           ELSE 0.0 END ASC,
                      abs(hashtext(e.edge_id::text || ':' || rec.user_id::text || ':' || hops::text)::bigint) ASC
                    LIMIT 1;
                    IF FOUND THEN
                        cur_edge := next_edge;
                        IF cur_edge.source = cur_node THEN
                            new_fwd := true;
                            new_prog := 0.0;
                        ELSE
                            new_fwd := false;
                            new_prog := 1.0;
                        END IF;
                    ELSE
                        new_fwd := false;
                        new_prog := 1.0;
                    END IF;
                END IF;
            ELSE
                IF rem_m < new_prog * cur_edge.length_m THEN
                    new_prog := new_prog - rem_m / cur_edge.length_m;
                    rem_m := 0;
                ELSE
                    rem_m := rem_m - new_prog * cur_edge.length_m;
                    cur_node := cur_edge.source;
                    new_prog := 0.0;
                    SELECT e.* INTO next_edge
                    FROM sw.demo_patrol_edge e
                    WHERE e.district = rec.district
                      AND (e.source = cur_node OR e.target = cur_node)
                      AND e.edge_id <> cur_edge.edge_id
                      AND (NOT must_route OR e.is_routing_edge)
                    ORDER BY
                      CASE WHEN public.ST_Distance(public.ST_LineInterpolatePoint(cur_edge.geom, 0.0), rec.anchor_geom) > 5300.0
                           THEN public.ST_Distance(public.ST_LineInterpolatePoint(e.geom, 0.5), rec.anchor_geom)
                           ELSE 0.0 END ASC,
                      abs(hashtext(e.edge_id::text || ':' || rec.user_id::text || ':' || hops::text)::bigint) ASC
                    LIMIT 1;
                    IF FOUND THEN
                        cur_edge := next_edge;
                        IF cur_edge.source = cur_node THEN
                            new_fwd := true;
                            new_prog := 0.0;
                        ELSE
                            new_fwd := false;
                            new_prog := 1.0;
                        END IF;
                    ELSE
                        new_fwd := true;
                        new_prog := 0.0;
                    END IF;
                END IF;
            END IF;
            hops := hops + 1;
        END LOOP;

        new_prog := least(1.0, greatest(0.0, new_prog));
        p_pos := public.ST_LineInterpolatePoint(cur_edge.geom, new_prog);
        IF new_fwd THEN
            p_a := public.ST_LineInterpolatePoint(cur_edge.geom, greatest(0.0, new_prog - 0.05));
            p_b := public.ST_LineInterpolatePoint(cur_edge.geom, least(1.0, new_prog + 0.05));
        ELSE
            p_a := public.ST_LineInterpolatePoint(cur_edge.geom, least(1.0, new_prog + 0.05));
            p_b := public.ST_LineInterpolatePoint(cur_edge.geom, greatest(0.0, new_prog - 0.05));
        END IF;
        heading := CASE WHEN public.ST_Equals(p_a, p_b) THEN 0.0 ELSE degrees(public.ST_Azimuth(p_a, p_b)) END;

        UPDATE sw.demo_worker_patrol
        SET edge_id = cur_edge.edge_id, progress = new_prog, forward = new_fwd
        WHERE user_id = rec.user_id;
        UPDATE sw.demo_worker_anchor SET heading_deg = heading WHERE user_id = rec.user_id;
        UPDATE sw.worker_location SET geom = p_pos, recorded_at = now_ts WHERE user_id = rec.user_id;
        moved := moved + 1;
    END LOOP;
    RETURN moved;
END $$;
REVOKE ALL ON FUNCTION sw.demo_tick_workers(double precision, bigint[]) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION sw.demo_tick_workers(double precision, bigint[]) TO sw_backend;

CREATE FUNCTION sw.demo_walkers_overview()
RETURNS TABLE(elder_id bigint, name text, community text, point json, level smallint, offline boolean)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,sw,pg_temp AS $$
    SELECT e.elder_id, u.name, u.community,
           public.ST_AsGeoJSON(public.ST_Transform(l.geom, 4326))::json,
           a.level,
           coalesce((sw.elder_time(e.elder_id) - l.last_reported_at) > interval '2 minutes', false)
    FROM sw.elder e
    JOIN sw.app_user u ON u.user_id = e.user_id
    LEFT JOIN sw.elder_latest_state l ON l.elder_id = e.elder_id
    LEFT JOIN sw.alert a ON a.elder_id = e.elder_id AND a.status = 'open'
    ORDER BY e.elder_id
$$;
REVOKE ALL ON FUNCTION sw.demo_walkers_overview() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION sw.demo_walkers_overview() TO sw_backend;
COMMIT;
