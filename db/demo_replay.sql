-- 仅在新建的独立演示库中、seed_and_verify.sql 之后安装。普通部署不授予回放能力。
BEGIN;
SET LOCAL ROLE sw_owner;
CREATE TABLE sw.demo_points (
    eid int NOT NULL, idx int NOT NULL, recorded_at timestamptz NOT NULL,
    geom public.geometry(Point,4549) NOT NULL, battery smallint NOT NULL,
    PRIMARY KEY(eid,idx)
);

-- 注入点独立于基础样本编号。断联时推进模拟时钟，不伪造定位记录。
CREATE TABLE sw.demo_clock (
    active_eid int PRIMARY KEY, mode int NOT NULL DEFAULT 0, first_deviation int,
    idx int NOT NULL, sim_time timestamptz NOT NULL, offline boolean NOT NULL
);

CREATE OR REPLACE FUNCTION sw.business_time() RETURNS timestamptz
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, sw, pg_temp
AS $$ SELECT max(sim_time) FROM sw.demo_clock $$;
CREATE OR REPLACE FUNCTION sw.elder_time(person bigint) RETURNS timestamptz
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, sw, pg_temp
AS $$ SELECT sim_time FROM sw.demo_clock WHERE active_eid=person $$;

-- NULL 读取当前进度，-1 清空当前演示，其他值为包含终点的样本下标。
CREATE FUNCTION sw.demo_replay(target integer, rebuild boolean, event_kind text DEFAULT NULL, person integer DEFAULT 2)
RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, sw, pg_temp AS $$
DECLARE
    bid integer; last_idx integer;
    pos integer;
    sample sw.demo_points%ROWTYPE;
    result jsonb;
    ts timestamptz;
    offline_now boolean;
    v_current_geom public.geometry;
    next_geom public.geometry;
    charge smallint;
    gap interval;
    window_end timestamptz := '2026-12-28 10:00:00+08';
BEGIN
    SELECT idx,sim_time,offline INTO STRICT pos,ts,offline_now FROM sw.demo_clock WHERE active_eid=person FOR UPDATE;
    bid := 1000+person;
    SELECT max(idx) INTO last_idx FROM sw.demo_points WHERE eid=person;
    IF target IS NOT NULL AND (last_idx IS NULL OR target NOT BETWEEN -1 AND last_idx) THEN
        RAISE EXCEPTION '无效回放下标';
    END IF;
    PERFORM 1 FROM sw.elder WHERE elder_id = person FOR UPDATE;

    IF event_kind IS NOT NULL THEN
        IF target IS NOT NULL OR rebuild OR event_kind NOT IN ('drift','disconnect','reconnect','sos','fall','return_corridor')
           OR offline_now <> (event_kind='reconnect') THEN
            RAISE EXCEPTION '无效事件或手表连接状态';
        END IF;
        -- 在尚未开始时，先用真实首点初始化定位。
        IF pos=-1 THEN target := 0; END IF;
    END IF;
    IF rebuild AND target IS NOT NULL THEN
        DELETE FROM sw.task_candidate c USING sw.assist_task t, sw.alert a
          WHERE c.task_id=t.task_id AND t.alert_id=a.alert_id AND a.elder_id=person;
        DELETE FROM sw.assist_task t USING sw.alert a WHERE t.alert_id=a.alert_id AND a.elder_id=person;
        DELETE FROM sw.alert_history h USING sw.alert a WHERE h.alert_id=a.alert_id AND a.elder_id=person;
        DELETE FROM sw.alert WHERE elder_id=person;
        DELETE FROM sw.elder_latest_state WHERE elder_id=person;
        DELETE FROM sw.location_log WHERE binding_id=bid AND trip_id=6;
        DELETE FROM sw.device_event WHERE binding_id=bid AND event_type IN ('sos','fall');
        pos := -1;
        offline_now := false;
        SELECT recorded_at INTO ts FROM sw.demo_points WHERE eid=person AND idx=0;
    END IF;
    IF target IS NOT NULL THEN
        IF offline_now THEN RAISE EXCEPTION '请先恢复手表连接'; END IF;
        IF NOT rebuild AND target <> pos+1 THEN RAISE EXCEPTION '回放进度不一致，请重置'; END IF;
        -- 每次插入均执行正式触发器。跳转在单个事务中重建，读者看不到中间状态。
        FOR sample IN SELECT * FROM sw.demo_points WHERE eid=person AND idx > pos AND idx <= target ORDER BY idx LOOP
            IF sample.idx > 0 THEN
                SELECT geom INTO v_current_geom FROM sw.elder_latest_state WHERE elder_id=person;
                -- 回归走廊后恢复原路线时留足移动时间，避免被误判为漂移。
                ts := ts + greatest(10,ceil(public.ST_Distance(v_current_geom,sample.geom)/8)) * interval '1 second';
                IF ts > window_end THEN
                    RAISE EXCEPTION '已到达 10:00 演示窗口终点，请重置回放';
                END IF;
            END IF;
            UPDATE sw.trip SET ended_at = greatest(ended_at, ts+interval '10 seconds')
            WHERE binding_id = bid AND trip_id = 6 AND ended_at IS NOT NULL AND ended_at <= ts;
            INSERT INTO sw.location_log(binding_id,trip_id,recorded_at,received_at,geom,battery)
            VALUES (bid,6,ts,ts,sample.geom,sample.battery);
        END LOOP;
        pos := target;
    END IF;
    IF event_kind IS NOT NULL THEN
        SELECT geom,battery INTO STRICT v_current_geom,charge FROM sw.elder_latest_state WHERE elder_id=person;
        IF event_kind='disconnect' THEN
            IF ts + interval '130 seconds' > window_end THEN
                RAISE EXCEPTION '剩余演示窗口不足以模拟 130 秒断联，请重置回放';
            END IF;
            ts := ts + interval '130 seconds';
            offline_now := true;
        ELSIF event_kind IN ('sos','fall') THEN
            INSERT INTO sw.device_event(binding_id,recorded_at,event_type,value,note)
            VALUES(bid,ts,event_kind,1,CASE WHEN event_kind='sos' THEN '模拟 SOS 求助' ELSE '模拟跌倒' END);
        ELSE
            next_geom := v_current_geom;
            gap := interval '10 seconds';
            IF event_kind='drift' THEN
                IF ts + interval '10 seconds' > window_end THEN
                    RAISE EXCEPTION '已到达 10:00 演示窗口终点，请重置回放';
                END IF;
                ts := ts + interval '10 seconds';
                UPDATE sw.trip SET ended_at = greatest(ended_at, ts+interval '10 seconds')
                WHERE binding_id = bid AND trip_id = 6 AND ended_at IS NOT NULL AND ended_at <= ts;
                INSERT INTO sw.location_log(binding_id,trip_id,recorded_at,received_at,geom,battery)
                VALUES(bid,6,ts,ts,public.ST_Translate(v_current_geom,200,0),charge);
            ELSIF event_kind='return_corridor' THEN
                -- 向内留半米，避免返回点落在禁入区的公共边界。
                SELECT public.ST_ClosestPoint(public.ST_Buffer(c.geom,-0.5),v_current_geom)
                INTO STRICT next_geom FROM sw.habit_corridor c
                WHERE c.elder_id=person AND c.geom IS NOT NULL
                  AND NOT public.ST_IsEmpty(public.ST_Buffer(c.geom,-0.5))
                  AND sw.fn_is_corridor_active_at(c.day_type,c.start_time,c.end_time,ts,15)
                ORDER BY c.geom OPERATOR(public.<->) v_current_geom LIMIT 1;
                gap := greatest(10,ceil(public.ST_Distance(v_current_geom,next_geom)/8)) * interval '1 second';
            ELSE
                offline_now := false;
                gap := interval '0 seconds';
            END IF;
            FOR i IN 1..(CASE WHEN event_kind='return_corridor' THEN 3 ELSE 1 END) LOOP
                IF ts + gap > window_end THEN
                    RAISE EXCEPTION '已到达 10:00 演示窗口终点，请重置回放';
                END IF;
                ts := ts + gap;
                IF event_kind='return_corridor' AND NOT EXISTS (
                    SELECT 1 FROM sw.habit_corridor c WHERE c.elder_id=person
                    AND sw.fn_is_corridor_active_at(c.day_type,c.start_time,c.end_time,ts,15)
                    AND public.ST_Covers(c.geom,next_geom)
                ) THEN RAISE NO_DATA_FOUND; END IF;
                UPDATE sw.trip SET ended_at = greatest(ended_at, ts+interval '10 seconds')
                WHERE binding_id = bid AND trip_id = 6 AND ended_at IS NOT NULL AND ended_at <= ts;
                INSERT INTO sw.location_log(binding_id,trip_id,recorded_at,received_at,geom,battery)
                VALUES(bid,6,ts,ts,next_geom,charge);
                gap := interval '10 seconds';
            END LOOP;
        END IF;
    END IF;
    IF target IS NOT NULL OR event_kind IS NOT NULL THEN
        UPDATE sw.demo_clock SET idx=pos,sim_time=ts,offline=offline_now WHERE active_eid=person;
        UPDATE sw.trip SET ended_at=greatest((SELECT recorded_at FROM sw.demo_points WHERE eid=person AND idx=last_idx),ts)+interval '10 seconds'
          WHERE binding_id=bid AND trip_id=6;
    END IF;
    SELECT jsonb_build_object(
        'elder_id', person, 'scenario', (SELECT mode FROM sw.demo_clock WHERE active_eid=person),
        'first_deviation', (SELECT first_deviation FROM sw.demo_clock WHERE active_eid=person),
        'total_points',last_idx+1,'current_index', pos, 'sim_time', ts, 'offline', offline_now, 'last_reported_at', l.received_at,
        'in_corridor', l.in_corridor,
        'in_circular_fence', public.ST_DWithin(l.geom,f.home,f.radius_m),
        'distance_to_corridor_m', l.distance_to_corridor_m,
        'distance_to_home_m', public.ST_Distance(l.geom,f.home),
        'distance_to_danger_m', (SELECT public.ST_Distance(l.geom,z.geom) FROM sw.danger_zone z
                                 ORDER BY z.geom OPERATOR(public.<->) l.geom LIMIT 1),
        'corridor_area_m2', COALESCE(f.area_m2,0), 'circular_fence_area_m2', COALESCE(pi()*f.radius_m*f.radius_m,0),
        'active_alert_level', (SELECT level FROM sw.alert WHERE elder_id=person AND status='open')
    ) INTO STRICT result
    FROM sw.elder e LEFT JOIN sw.v_elder_fence f ON f.elder_id=e.elder_id
    LEFT JOIN sw.elder_latest_state p ON p.elder_id=person
    LEFT JOIN sw.v_location_corridor_match l ON l.binding_id=bid AND l.trip_id=6 AND l.recorded_at=p.last_valid_at
    WHERE e.elder_id=person;
    RETURN result;
END $$;
REVOKE ALL ON FUNCTION sw.demo_replay(integer,boolean,text,integer) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION sw.demo_replay(integer,boolean,text,integer) TO sw_backend;

-- 救助阶段直接推进老人真实位置并同步时钟（避免触发原路线的漂移/偏离误报）。
CREATE FUNCTION sw.demo_set_elder_pos(person integer, lon float8, lat float8, step_seconds double precision DEFAULT 10.0)
RETURNS timestamptz LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,sw,pg_temp AS $$
DECLARE
    new_ts timestamptz;
    new_geom public.geometry(Point,4549);
    window_end timestamptz := '2026-12-28 10:00:00+08';
BEGIN
    IF lon IS NULL OR lat IS NULL OR lon::text IN ('NaN','Infinity','-Infinity') OR lat::text IN ('NaN','Infinity','-Infinity') THEN
        RAISE EXCEPTION '无效坐标';
    END IF;
    SELECT least(window_end, sim_time + make_interval(secs => greatest(0.0, coalesce(step_seconds, 0.0))))
    INTO STRICT new_ts FROM sw.demo_clock WHERE active_eid=person FOR UPDATE;
    new_geom := public.ST_Transform(public.ST_SetSRID(public.ST_MakePoint(lon, lat), 4326), 4549);
    UPDATE sw.demo_clock SET sim_time = new_ts, offline = false WHERE active_eid = person;
    INSERT INTO sw.elder_latest_state(elder_id, last_reported_at, last_valid_at, geom, battery, quality_flag)
    VALUES (person, new_ts, new_ts, new_geom, 90, 'valid')
    ON CONFLICT (elder_id) DO UPDATE SET
        last_reported_at = excluded.last_reported_at,
        last_valid_at = excluded.last_valid_at,
        geom = excluded.geom,
        quality_flag = 'valid';
    RETURN new_ts;
END $$;
REVOKE ALL ON FUNCTION sw.demo_set_elder_pos(integer, float8, float8, double precision) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION sw.demo_set_elder_pos(integer, float8, float8, double precision) TO sw_backend;

-- 救助阶段更新指派网格员位置。
CREATE FUNCTION sw.demo_set_worker_pos(p_user_id bigint, lon float8, lat float8)
RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,sw,pg_temp AS $$
DECLARE
    now_ts timestamptz := coalesce(sw.business_time(), transaction_timestamp());
    new_geom public.geometry(Point,4549);
BEGIN
    IF lon IS NULL OR lat IS NULL OR lon::text IN ('NaN','Infinity','-Infinity') OR lat::text IN ('NaN','Infinity','-Infinity') THEN
        RAISE EXCEPTION '无效坐标';
    END IF;
    new_geom := public.ST_Transform(public.ST_SetSRID(public.ST_MakePoint(lon, lat), 4326), 4549);
    UPDATE sw.worker_location SET geom = new_geom, recorded_at = now_ts WHERE user_id = p_user_id;
END $$;
REVOKE ALL ON FUNCTION sw.demo_set_worker_pos(bigint, float8, float8) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION sw.demo_set_worker_pos(bigint, float8, float8) TO sw_backend;

-- 触发普通协助求助（1-2 级告警并派单，不强制打车送医）。
CREATE FUNCTION sw.demo_trigger_assist(person integer)
RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog,sw,pg_temp AS $$
DECLARE
    v_ts timestamptz;
    v_geom public.geometry(Point,4549);
    v_alert_id bigint;
    v_task_id bigint;
    v_elder_uid bigint;
    v_reason text[];
    v_level smallint;
BEGIN
    SELECT sim_time INTO STRICT v_ts FROM sw.demo_clock WHERE active_eid=person FOR UPDATE;
    SELECT user_id INTO STRICT v_elder_uid FROM sw.elder WHERE elder_id=person FOR UPDATE;
    SELECT COALESCE(
        (SELECT geom FROM sw.elder_latest_state WHERE elder_id=person),
        (SELECT geom FROM sw.familiar_place WHERE elder_id=person AND place_type='home' ORDER BY place_id LIMIT 1)
    ) INTO v_geom;
    SELECT alert_id, reason, level INTO v_alert_id, v_reason, v_level
    FROM sw.alert WHERE elder_id=person AND status='open' FOR UPDATE;
    IF v_alert_id IS NULL THEN
        INSERT INTO sw.alert(elder_id, geom, level, reason, status, created_at, updated_at)
        VALUES (person, v_geom, 2, ARRAY['assist'], 'open', v_ts, v_ts)
        RETURNING alert_id INTO v_alert_id;
        INSERT INTO sw.alert_history(alert_id, changed_at, level, reason, action, actor_id, note)
        VALUES (v_alert_id, v_ts, 2, ARRAY['assist'], 'triggered', v_elder_uid, '老人发起普通求助');
    ELSE
        IF NOT ('assist' = ANY(v_reason)) THEN
            v_level := greatest(v_level, 2);
            UPDATE sw.alert SET reason = array_append(reason, 'assist'), level = v_level, updated_at = v_ts
            WHERE alert_id = v_alert_id;
            INSERT INTO sw.alert_history(alert_id, changed_at, level, reason, action, actor_id, note)
            VALUES (v_alert_id, v_ts, v_level, array_append(v_reason, 'assist'), 'updated', v_elder_uid, '老人补充发起普通求助');
        END IF;
    END IF;
    SELECT task_id INTO v_task_id FROM sw.assist_task WHERE alert_id=v_alert_id AND end_time IS NULL;
    IF v_task_id IS NULL THEN
        v_task_id := sw.fn_create_assist_task_internal(v_alert_id, v_elder_uid, v_ts, 2);
    END IF;
    RETURN jsonb_build_object('alert_id', v_alert_id, 'task_id', v_task_id);
END $$;
REVOKE ALL ON FUNCTION sw.demo_trigger_assist(integer) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION sw.demo_trigger_assist(integer) TO sw_backend;
COMMIT;
