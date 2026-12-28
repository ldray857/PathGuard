-- 仅在新建的独立演示库中、seed_and_verify.sql 之后安装。普通部署不授予回放能力。
BEGIN;
SET LOCAL ROLE sw_owner;
CREATE TABLE sw.demo_points AS
SELECT (row_number() OVER (ORDER BY recorded_at) - 1)::int AS idx,
       recorded_at, geom, battery
FROM sw.location_log WHERE binding_id = 1001 AND trip_id = 6;
ALTER TABLE sw.demo_points ADD PRIMARY KEY (idx);
DO $$
BEGIN
    IF (SELECT count(*) FROM sw.demo_points) <> 181 OR (SELECT count(*) FROM sw.elder) <> 1 THEN
        RAISE EXCEPTION '需要独立的单老人、181 点演示数据集';
    END IF;
END $$;

-- 注入点独立于基础样本编号。断联时推进模拟时钟，不伪造定位记录。
CREATE TABLE sw.demo_clock (
    singleton boolean PRIMARY KEY DEFAULT true CHECK (singleton),
    idx int NOT NULL, sim_time timestamptz NOT NULL, offline boolean NOT NULL
);
INSERT INTO sw.demo_clock(idx,sim_time,offline)
SELECT idx, recorded_at, false FROM sw.demo_points WHERE idx=180;
CREATE OR REPLACE FUNCTION sw.business_time() RETURNS timestamptz
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog, sw, pg_temp
AS $$ SELECT sim_time FROM sw.demo_clock $$;

-- NULL 读取当前进度，-1 清空当前演示，其他值为包含终点的样本下标。
CREATE FUNCTION sw.demo_replay(target integer, rebuild boolean, event_kind text DEFAULT NULL)
RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, sw, pg_temp AS $$
DECLARE
    pos integer;
    sample sw.demo_points%ROWTYPE;
    result jsonb;
    ts timestamptz;
    offline_now boolean;
    base_geom public.geometry;
    next_geom public.geometry;
    charge smallint;
    gap interval;
BEGIN
    IF target NOT BETWEEN -1 AND 180 THEN RAISE EXCEPTION '无效回放下标'; END IF;
    PERFORM 1 FROM sw.elder WHERE elder_id = 1 FOR UPDATE;
    SELECT idx,sim_time,offline INTO STRICT pos,ts,offline_now FROM sw.demo_clock FOR UPDATE;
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
          WHERE c.task_id=t.task_id AND t.alert_id=a.alert_id AND a.elder_id=1;
        DELETE FROM sw.assist_task t USING sw.alert a WHERE t.alert_id=a.alert_id AND a.elder_id=1;
        DELETE FROM sw.alert_history h USING sw.alert a WHERE h.alert_id=a.alert_id AND a.elder_id=1;
        DELETE FROM sw.alert WHERE elder_id=1;
        DELETE FROM sw.elder_latest_state WHERE elder_id=1;
        DELETE FROM sw.location_log WHERE binding_id=1001 AND trip_id=6;
        DELETE FROM sw.device_event WHERE binding_id=1001 AND event_type IN ('sos','fall');
        pos := -1;
        offline_now := false;
        SELECT recorded_at INTO ts FROM sw.demo_points WHERE idx=0;
    END IF;
    IF target IS NOT NULL THEN
        IF offline_now THEN RAISE EXCEPTION '请先恢复手表连接'; END IF;
        IF NOT rebuild AND target <> pos+1 THEN RAISE EXCEPTION '回放进度不一致，请重置'; END IF;
        -- 每次插入均执行正式触发器。跳转在单个事务中重建，读者看不到中间状态。
        FOR sample IN SELECT * FROM sw.demo_points WHERE idx > pos AND idx <= target ORDER BY idx LOOP
            IF sample.idx > 0 THEN
                SELECT geom INTO base_geom FROM sw.elder_latest_state WHERE elder_id=1;
                -- 回归走廊后恢复原路线时留足移动时间，避免被误判为漂移。
                ts := ts + greatest(10,ceil(public.ST_Distance(base_geom,sample.geom)/8)) * interval '1 second';
            END IF;
            INSERT INTO sw.location_log(binding_id,trip_id,recorded_at,received_at,geom,battery)
            VALUES (1001,6,ts,ts,sample.geom,sample.battery);
        END LOOP;
        pos := target;
    END IF;
    IF event_kind IS NOT NULL THEN
        SELECT geom,battery INTO STRICT base_geom,charge FROM sw.elder_latest_state WHERE elder_id=1;
        IF event_kind='disconnect' THEN
            ts := ts + interval '130 seconds';
            offline_now := true;
        ELSIF event_kind IN ('sos','fall') THEN
            INSERT INTO sw.device_event(binding_id,recorded_at,event_type,value,note)
            VALUES(1001,ts,event_kind,1,CASE WHEN event_kind='sos' THEN '模拟 SOS 求助' ELSE '模拟跌倒' END);
        ELSE
            next_geom := base_geom;
            gap := interval '10 seconds';
            IF event_kind='drift' THEN
                ts := ts + interval '10 seconds';
                INSERT INTO sw.location_log(binding_id,trip_id,recorded_at,received_at,geom,battery)
                VALUES(1001,6,ts,ts,public.ST_Translate(base_geom,200,0),charge);
            ELSIF event_kind='return_corridor' THEN
                SELECT public.ST_ClosestPoint(public.ST_MakeLine(a.geom,b.geom),base_geom)
                INTO next_geom FROM sw.demo_points a, sw.demo_points b WHERE a.idx=0 AND b.idx=46;
                gap := greatest(10,ceil(public.ST_Distance(base_geom,next_geom)/8)) * interval '1 second';
            ELSE
                offline_now := false;
                gap := interval '0 seconds';
            END IF;
            FOR i IN 1..(CASE WHEN event_kind='return_corridor' THEN 3 ELSE 1 END) LOOP
                ts := ts + gap;
                INSERT INTO sw.location_log(binding_id,trip_id,recorded_at,received_at,geom,battery)
                VALUES(1001,6,ts,ts,next_geom,charge);
                gap := interval '10 seconds';
            END LOOP;
        END IF;
    END IF;
    IF target IS NOT NULL OR event_kind IS NOT NULL THEN
        UPDATE sw.demo_clock SET idx=pos,sim_time=ts,offline=offline_now;
        UPDATE sw.trip SET ended_at=greatest((SELECT recorded_at FROM sw.demo_points WHERE idx=180),ts)
          WHERE binding_id=1001 AND trip_id=6;
    END IF;
    SELECT jsonb_build_object(
        'current_index', pos, 'sim_time', ts, 'offline', offline_now, 'last_reported_at', l.received_at,
        'in_corridor', CASE WHEN l.distance_to_corridor_m IS NOT NULL THEN l.in_corridor END,
        'in_circular_fence', public.ST_DWithin(l.geom,h.geom,615),
        'distance_to_corridor_m', l.distance_to_corridor_m,
        'distance_to_home_m', public.ST_Distance(l.geom,h.geom),
        'distance_to_danger_m', (SELECT min(public.ST_Distance(l.geom,z.geom)) FROM sw.danger_zone z),
        'corridor_area_m2', COALESCE(public.ST_Area(c.geom),0), 'circular_fence_area_m2', pi()*615*615,
        'active_alert_level', (SELECT level FROM sw.alert WHERE elder_id=1 AND status='open')
    ) INTO STRICT result
    FROM sw.habit_corridor c JOIN sw.familiar_place h ON h.place_id=1
    LEFT JOIN sw.elder_latest_state p ON p.elder_id=1
    LEFT JOIN sw.v_location_corridor_match l ON l.binding_id=1001 AND l.trip_id=6 AND l.recorded_at=p.last_valid_at
    WHERE c.corridor_id=1;
    RETURN result;
END $$;
REVOKE ALL ON FUNCTION sw.demo_replay(integer,boolean,text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION sw.demo_replay(integer,boolean,text) TO sw_backend;
COMMIT;
