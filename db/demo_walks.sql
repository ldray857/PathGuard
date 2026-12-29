-- 仅安装到临时演示库。四区独立建档。
BEGIN;
SET LOCAL ROLE sw_owner;
CREATE TABLE sw.demo_routes AS
SELECT eid, 0 AS mode, idx,recorded_at,geom,battery FROM sw.demo_points;
ALTER TABLE sw.demo_routes ADD PRIMARY KEY(eid,mode,idx);
CREATE FUNCTION sw.install_walk(person int, w jsonb) RETURNS void
LANGUAGE plpgsql SET search_path=pg_catalog,sw,pg_temp AS $$
DECLARE
    bid int := 1000+person;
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
    VALUES (person,201,'location','2026-12-01 00:00+08'),
           (person,201,'alert','2026-12-01 00:00+08'),
           (person,201,'assist','2026-12-01 00:00+08'),
           (person,401,'health','2026-12-01 00:00+08');

    INSERT INTO sw.demo_routes
    SELECT person,m,(n-1)::int,start_at+(n-1)*interval '10 seconds',
           public.ST_Transform(public.ST_SetSRID(public.ST_MakePoint(
             (fix->'point'->>1)::float8,(fix->'point'->>0)::float8),4326),4549),90
    FROM generate_series(0,1) m CROSS JOIN LATERAL
      jsonb_array_elements(w->(CASE WHEN m=0 THEN 'normal' ELSE 'detour' END)->'fixes')
      WITH ORDINALITY f(fix,n);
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
    INSERT INTO sw.familiar_place(elder_id,created_by,name,place_type,geom,radius_m)
    SELECT person,100+person,CASE WHEN idx=0 THEN w->'places'->>0 ELSE title END,
           CASE WHEN idx=0 THEN 'home' ELSE 'destination' END,geom,25
    FROM sw.demo_routes WHERE eid=person AND mode=0 AND recorded_at IN(start_at,start_at+duration);
    INSERT INTO sw.demo_clock(active_eid,idx,sim_time,offline) VALUES(person,-1,start_at,false);
    INSERT INTO sw.device_event(binding_id,recorded_at,event_type,value,note)
    VALUES (bid,start_at-interval '30 minutes','heart_rate',72,'晨起静息心率'),
           (bid,start_at-interval '5 minutes','heart_rate',78,'出发前心率');
    INSERT INTO sw.demo_points SELECT eid,idx,recorded_at,geom,battery FROM sw.demo_routes WHERE eid=person AND mode=0;
    -- Each district owns a fixed three-person team, independent of the selected browser view.
    INSERT INTO sw.app_user(user_id,name,role,community)
    SELECT 300+10*(person-1)+j, (w->>'district')||'网格员'||substr('甲乙丙',j,1),'worker',w->>'district'
    FROM generate_series(1,3) j;
    INSERT INTO sw.worker_location(user_id,recorded_at,geom,on_duty)
    SELECT 300+10*(person-1)+j,start_at,public.ST_Translate(p.geom,(j-2)*90,60),true
    FROM sw.demo_points p CROSS JOIN generate_series(1,3) j WHERE eid=person AND idx=0;
    FOR hist IN SELECT value FROM jsonb_array_elements(w->'history') LOOP
        tid := 16-(hist->>'days')::int;
        IF tid>=6 THEN tid:=tid+1; END IF;
        day_start := start_at-(hist->>'days')::int*interval '1 day'+(hist->>'minutes')::int*interval '1 minute';
        INSERT INTO sw.trip(binding_id,trip_id,route_name,started_at,ended_at,is_habit_sample,confirmed_by)
        VALUES(bid,tid,title,day_start,day_start+(jsonb_array_length(hist->'points')-1)*interval '10 seconds',true,201);
        INSERT INTO sw.location_log(binding_id,trip_id,recorded_at,received_at,geom,battery)
        SELECT bid,tid,day_start+(n-1)*interval '10 seconds',day_start+(n-1)*interval '10 seconds',
          public.ST_Transform(public.ST_SetSRID(public.ST_MakePoint((pt->>1)::float8,(pt->>0)::float8),4326),4549),90
        FROM jsonb_array_elements(hist->'points') WITH ORDINALITY f(pt,n) ORDER BY n;
    END LOOP;
    INSERT INTO sw.trip(binding_id,trip_id,route_name,started_at,ended_at)
    VALUES(bid,6,title,start_at,start_at+duration);
    INSERT INTO sw.habit_corridor(corridor_id,elder_id,route_name,day_type,start_time,end_time)
    VALUES(person,person,title,'daily','07:00','09:00');
    PERFORM sw.fn_rebuild_habit_corridor(person);
    IF person=5 THEN
        -- 单独的下午时段，用五趟模拟历史建模，避免空走廊。
        INSERT INTO sw.trip(binding_id,trip_id,route_name,started_at,ended_at,is_habit_sample,confirmed_by)
        SELECT bid,trip_id+20,route_name,started_at+interval '8 hours',ended_at+interval '8 hours',true,201
        FROM sw.trip WHERE binding_id=bid AND trip_id BETWEEN 12 AND 16;
        INSERT INTO sw.location_log(binding_id,trip_id,recorded_at,received_at,geom,battery)
        SELECT bid,trip_id+20,recorded_at+interval '8 hours',received_at+interval '8 hours',geom,battery
        FROM sw.location_log WHERE binding_id=bid AND trip_id BETWEEN 12 AND 16 ORDER BY recorded_at;
        INSERT INTO sw.habit_corridor(corridor_id,elder_id,route_name,day_type,start_time,end_time)
        VALUES(6,person,title,'daily','15:00','17:00');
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
          SELECT idx,bool_and(outside_point) OVER (ORDER BY idx ROWS BETWEEN 2 PRECEDING AND CURRENT ROW) AS outside
          FROM (
            SELECT p.idx,NOT bool_or(public.ST_Covers(c.geom,p.geom)) AS outside_point
            FROM sw.demo_points p JOIN sw.habit_corridor c ON c.elder_id=p.eid
             AND c.geom IS NOT NULL AND sw.fn_is_corridor_active_at(c.day_type,c.start_time,c.end_time,p.recorded_at,15)
            WHERE p.eid=person GROUP BY p.idx
          ) points
        ) x WHERE idx>=2 AND outside;
    END IF;
    UPDATE sw.demo_clock SET mode=scenario,first_deviation=first_out WHERE active_eid=person;
    RETURN sw.demo_replay(0,true,NULL,person);
END $$;
REVOKE ALL ON FUNCTION sw.switch_walk(int,int) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION sw.switch_walk(int,int) TO sw_backend;
COMMIT;
