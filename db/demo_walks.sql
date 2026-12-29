-- 仅安装到临时演示库。归档保留王奶奶的原始采样和网格员位置。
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
    SELECT person,user_id,scope,valid_from FROM sw.care_access WHERE elder_id=1;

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
    SELECT max(recorded_at)-start_at INTO duration FROM sw.demo_routes WHERE eid=person AND mode=0;
    INSERT INTO sw.familiar_place(elder_id,created_by,name,place_type,geom,radius_m)
    SELECT person,100+person,CASE WHEN idx=0 THEN w->'places'->>0 ELSE title END,
           CASE WHEN idx=0 THEN 'home' ELSE 'destination' END,geom,25
    FROM sw.demo_routes WHERE eid=person AND mode=0 AND recorded_at IN(start_at,start_at+duration);
    INSERT INTO sw.demo_clock(active_eid,idx,sim_time,offline) VALUES(person,-1,start_at,false);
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
          SELECT idx,bool_and(NOT public.ST_Intersects(p.geom,c.geom))
            OVER (ORDER BY idx ROWS BETWEEN 2 PRECEDING AND CURRENT ROW) AS outside
          FROM sw.demo_points p JOIN sw.habit_corridor c ON c.elder_id=person WHERE p.eid=person
        ) x WHERE idx>=2 AND outside;
    END IF;
    UPDATE sw.demo_clock SET mode=scenario,first_deviation=first_out WHERE active_eid=person;
    RETURN sw.demo_replay(0,true,NULL,person);
END $$;
REVOKE ALL ON FUNCTION sw.switch_walk(int,int) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION sw.switch_walk(int,int) TO sw_backend;
COMMIT;
