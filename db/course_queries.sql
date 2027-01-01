-- 在导入四区样本后、开始回放前执行。三个查询使用业务表与家属 RLS。
BEGIN READ ONLY;
SET LOCAL TIME ZONE 'Asia/Shanghai';
SET LOCAL ROLE sw_family;
SET LOCAL app.current_user_id = '202';

-- A. 逐行程重建最近三条有效轨迹，避免把两次出行连在一起。
SELECT binding_id, trip_id, min(recorded_at) AS departure, count(*) AS points,
       round(ST_Length(ST_MakeLine(geom ORDER BY recorded_at))::numeric, 2) AS metres
FROM sw.v_location_corridor_match
WHERE elder_id=2 AND quality_flag='valid'
GROUP BY binding_id, trip_id HAVING count(*) >= 2
ORDER BY departure DESC LIMIT 3;

-- B. 按定位发生时刻匹配当前配置，并保留没有适用走廊的点。
SELECT count(*) FILTER (WHERE in_corridor) AS inside,
       count(*) FILTER (WHERE NOT in_corridor) AS outside,
       count(*) FILTER (WHERE in_corridor IS NULL) AS no_window
FROM sw.v_location_corridor_match WHERE elder_id=2 AND quality_flag='valid';

-- C. 以该家庭最后一次有效历史定位为参考，取直线距离最近的两名在岗网格员。
WITH last_fix AS (
    SELECT geom FROM sw.v_location_corridor_match
    WHERE elder_id=2 AND quality_flag='valid' ORDER BY recorded_at DESC LIMIT 1
)
SELECT w.user_id, round(ST_Distance(w.geom,f.geom)::numeric,2) AS metres
FROM last_fix f CROSS JOIN LATERAL (
    SELECT user_id,geom FROM sw.worker_location
    WHERE on_duty ORDER BY geom <-> f.geom LIMIT 2
) w ORDER BY metres, w.user_id;

DO $$ BEGIN
 IF NOT EXISTS (SELECT FROM sw.v_location_corridor_match WHERE elder_id=2)
    OR EXISTS (SELECT FROM sw.v_location_corridor_match WHERE elder_id<>2)
 THEN RAISE EXCEPTION '家属 202 的可见范围异常'; END IF;
 IF NOT sw.fn_is_corridor_active_at('weekday','23:00','01:00','2026-12-26 00:30+08',15)
    OR sw.fn_is_corridor_active_at('weekend','23:00','01:00','2026-12-26 00:30+08',15)
    OR sw.fn_is_corridor_active_at('weekday','23:00','01:00','2026-12-26 01:15+08',15)
 THEN RAISE EXCEPTION '跨午夜时段应按周五归类，宽限截止时刻不包含在内'; END IF;
END $$;
RESET ROLE;
DO $$ BEGIN
 IF (SELECT count(*) FROM sw.trip WHERE is_habit_sample) <> 65
    OR (SELECT count(*) FROM sw.familiar_place WHERE place_type='destination') <> 4
 THEN RAISE EXCEPTION '四区行程样本或终点缺失'; END IF;
END $$;
ROLLBACK;
