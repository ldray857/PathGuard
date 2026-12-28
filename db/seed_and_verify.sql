-- 知归 PathGuard 演示数据灌入与全量验证脚本（第 5.1 - 5.3 节）
-- 在已执行 schema.sql 的 "PathGuard" 库上以 postgres 身份运行：
--   psql -h 127.0.0.1 -p 5432 -U postgres -d PathGuard -v ON_ERROR_STOP=1 -f seed_and_verify.sql

\set ON_ERROR_STOP on

-- =============================================================================
-- 第一部分：清理旧演示数据并写入第 5.1 节小河直街模拟基线
-- =============================================================================

TRUNCATE TABLE
    sw.task_candidate,
    sw.assist_task,
    sw.alert_history,
    sw.alert,
    sw.device_event,
    sw.location_log,
    sw.trip,
    sw.elder_latest_state,
    sw.habit_corridor,
    sw.familiar_place,
    sw.danger_zone,
    sw.walkway,
    sw.worker_location,
    sw.care_access,
    sw.device_binding,
    sw.device,
    sw.elder,
    sw.app_user
RESTART IDENTITY CASCADE;

-- 7 个演示账号（第 2 / 5.3 节）
INSERT INTO sw.app_user (user_id, name, role, community) VALUES
    (101, '王奶奶',     'elder',  '小河社区'),
    (201, '王女士',     'family', '小河社区'),
    (301, '网格员甲',   'worker', '小河社区'),
    (302, '网格员乙',   'worker', '小河社区'),
    (303, '网格员丙',   'worker', '小河社区'),
    (401, '陈医生',     'doctor', '小河社区'),
    (501, '系统管理员', 'admin',  '小河社区');

-- 老人与设备
INSERT INTO sw.elder (elder_id, user_id, auto_assist_enabled) VALUES
    (1, 101, true);

INSERT INTO sw.device (device_id, status) VALUES
    (1001, 'online');

INSERT INTO sw.device_binding (binding_id, device_id, elder_id, bind_time, unbind_time) VALUES
    (1001, 1001, 1, '2026-12-01 00:00:00+08', NULL);
SELECT setval('sw.device_binding_binding_id_seq', GREATEST((SELECT COALESCE(MAX(binding_id), 1) FROM sw.device_binding), 1001));

-- 初始授权（家属: location/alert/assist；医生: health）
INSERT INTO sw.care_access (elder_id, user_id, scope, valid_from, valid_until) VALUES
    (1, 201, 'location', '2026-12-01 00:00:00+08', NULL),
    (1, 201, 'alert',    '2026-12-01 00:00:00+08', NULL),
    (1, 201, 'assist',   '2026-12-01 00:00:00+08', NULL),
    (1, 401, 'health',   '2026-12-01 00:00:00+08', NULL);

-- 基准空间对象（原点 120.132773, 30.308495 -> EPSG:4549，再叠加米制偏移）
DO $$
DECLARE
    v_origin public.geometry;
    v_ox double precision;
    v_oy double precision;
    v_day date;
    v_trip_id bigint;
    v_t0 timestamptz;
BEGIN
    v_origin := public.ST_Transform(public.ST_SetSRID(public.ST_MakePoint(120.132773, 30.308495), 4326), 4549);
    v_ox := public.ST_X(v_origin);
    v_oy := public.ST_Y(v_origin);

    -- 常去地点：家 (-200, -300) 25m，菜场 (-200, 300) 25m
    INSERT INTO sw.familiar_place (place_id, elder_id, created_by, name, place_type, geom, radius_m) VALUES
        (1, 1, 101, '家',   'home',   public.ST_SetSRID(public.ST_MakePoint(v_ox - 200, v_oy - 300), 4549), 25.0),
        (2, 1, 101, '菜场', 'market', public.ST_SetSRID(public.ST_MakePoint(v_ox - 200, v_oy + 300), 4549), 25.0);
    PERFORM setval('sw.familiar_place_place_id_seq', 2);

    -- 临水禁入区 (-5, -10) ~ (5, 10)
    INSERT INTO sw.danger_zone (zone_id, name, zone_type, is_forbidden, geom) VALUES
        (1, '临水禁入区', 'waterfront', true,
         public.ST_SetSRID(public.ST_MakeEnvelope(v_ox - 5, v_oy - 10, v_ox + 5, v_oy + 10, 4549), 4549));
    PERFORM setval('sw.danger_zone_zone_id_seq', 1);

    -- 路口步道 (-200, 0) -> (-35, 0)
    INSERT INTO sw.walkway (path_id, name, geom) VALUES
        (1, '路口步道',
         public.ST_SetSRID(public.ST_MakeLine(
             public.ST_MakePoint(v_ox - 200, v_oy),
             public.ST_MakePoint(v_ox - 35,  v_oy)
         ), 4549));
    PERFORM setval('sw.walkway_path_id_seq', 1);

    -- 值班网格员 甲(-50, 40)、乙(-80, -80)、丙(-200, 100)
    INSERT INTO sw.worker_location (user_id, recorded_at, geom, on_duty) VALUES
        (301, '2026-12-28 08:00:00+08', public.ST_SetSRID(public.ST_MakePoint(v_ox - 50,  v_oy + 40),  4549), true),
        (302, '2026-12-28 08:00:00+08', public.ST_SetSRID(public.ST_MakePoint(v_ox - 80,  v_oy - 80),  4549), true),
        (303, '2026-12-28 08:00:00+08', public.ST_SetSRID(public.ST_MakePoint(v_ox - 200, v_oy + 100), 4549), true);

    -- 前 5 天每日 08:00-08:15 已确认早市样本行程（trip_id 1..5）
    -- 暂时禁用实时告警触发（样本是历史已确认行程，使用 session_replication_role 不影响外键校验，或逐点插入后清理测试态）
    FOR v_trip_id IN 1..5 LOOP
        v_day := DATE '2026-12-28' - (6 - v_trip_id);
        v_t0 := (v_day::text || ' 08:00:00+08')::timestamptz;
        INSERT INTO sw.trip (binding_id, trip_id, route_name, started_at, ended_at, is_habit_sample, confirmed_by)
        VALUES (1001, v_trip_id, '早市路线', v_t0, v_t0 + interval '15 minutes', true, 201);

        -- 沿 (-200, -300) -> (-200, 300) 每 60 秒 1 点（无断联缺口，16 点完整覆盖 600 米）
        INSERT INTO sw.location_log (binding_id, trip_id, recorded_at, received_at, geom, battery, quality_flag)
        SELECT
            1001,
            v_trip_id,
            v_t0 + (s * interval '60 seconds'),
            v_t0 + (s * interval '60 seconds'),
            public.ST_SetSRID(public.ST_MakePoint(v_ox - 200, v_oy - 300 + (s * 40.0)), 4549),
            90,
            'valid'
        FROM generate_series(0, 15) AS s;
    END LOOP;

    -- 待审核的绕行样本，西侧最大偏移 32 米，不改变默认 5 趟已确认样本。
    v_t0 := '2026-12-27 08:30:00+08';
    INSERT INTO sw.trip(binding_id,trip_id,route_name,started_at,ended_at)
    VALUES(1001,8,'早市路线',v_t0,v_t0+interval '15 minutes');
    INSERT INTO sw.location_log(binding_id,trip_id,recorded_at,received_at,geom,battery)
    SELECT 1001,8,v_t0+s*interval '30 seconds',v_t0+s*interval '30 seconds',
           public.ST_SetSRID(public.ST_MakePoint(v_ox-200-32*sin(pi()*s/30.0),v_oy-300+20*s),4549),91
    FROM generate_series(0,30) s ORDER BY s;

    -- 清理历史样本灌入产生的派生状态
    DELETE FROM sw.task_candidate;
    DELETE FROM sw.assist_task;
    DELETE FROM sw.alert_history;
    DELETE FROM sw.alert;
    DELETE FROM sw.elder_latest_state;

    -- 配置并生成早市习惯走廊（每日 07:00-09:00）
    INSERT INTO sw.habit_corridor (corridor_id, elder_id, route_name, day_type, start_time, end_time, geom)
    VALUES (1, 1, '早市路线', 'daily', '07:00:00', '09:00:00', NULL);
    PERFORM setval('sw.habit_corridor_corridor_id_seq', 1);
    PERFORM sw.fn_rebuild_habit_corridor(1);

    -- 初始健康记录（医生/老人可见，无坐标）
    INSERT INTO sw.device_event (binding_id, recorded_at, event_type, value, note) VALUES
        (1001, '2026-12-28 07:30:00+08', 'heart_rate', 72.0, '晨起静息心率正常'),
        (1001, '2026-12-28 07:55:00+08', 'heart_rate', 78.0, '出门前心率平稳');
END
$$;

-- =============================================================================
-- 第二部分：验证第 5.2 节（面积对比 + 181 点轨迹 L1->L2->L3 + 派单/指引/确认平安）
-- =============================================================================

DO $$
DECLARE
    v_origin public.geometry;
    v_ox double precision;
    v_oy double precision;
    v_corr_area double precision;
    v_circle_area double precision;
    v_home public.geometry;
    v_i integer;
    v_dx double precision;
    v_dy double precision;
    v_ts timestamptz;
    v_alert sw.alert%ROWTYPE;
    v_lvl_46 smallint;
    v_lvl_48 smallint;
    v_lvl_49 smallint;
    v_lvl_50 smallint;
    v_lvl_90 smallint;
    v_lvl_91 smallint;
    v_lvl_107 smallint;
    v_lvl_108 smallint;
    v_dist_corr double precision;
    v_dist_danger double precision;
    v_task_id bigint;
    v_cands bigint[];
    v_outside_circle integer;
    v_dir_note text;
    v_cnt integer;
BEGIN
    v_origin := public.ST_Transform(public.ST_SetSRID(public.ST_MakePoint(120.132773, 30.308495), 4326), 4549);
    v_ox := public.ST_X(v_origin);
    v_oy := public.ST_Y(v_origin);
    v_home := public.ST_SetSRID(public.ST_MakePoint(v_ox - 200, v_oy - 300), 4549);

    SELECT public.ST_Area(geom) INTO v_corr_area FROM sw.habit_corridor WHERE corridor_id = 1;
    v_circle_area := pi() * 615.0 * 615.0;

    RAISE NOTICE '[5.2] 走廊面积 = % m2 (~1.87万), 圆形围栏面积 = % m2 (~118.82万)',
        round(v_corr_area::numeric, 2), round(v_circle_area::numeric, 2);
    IF abs(v_corr_area - 18706.86) > 30 THEN
        RAISE EXCEPTION '走廊面积异常: %', v_corr_area;
    END IF;
    IF abs(v_circle_area - 1188228.88) > 10 THEN
        RAISE EXCEPTION '圆形围栏面积异常: %', v_circle_area;
    END IF;

    -- 插入实时演示行程 trip_id=6，逐点写入 181 点轨迹（08:00:00 至 08:30:00，每 10 秒 1 点）
    INSERT INTO sw.trip (binding_id, trip_id, route_name, started_at, ended_at, is_habit_sample, confirmed_by)
    VALUES (1001, 6, '早市路线', '2026-12-28 08:00:00+08', NULL, false, NULL);

    FOR v_i IN 0..180 LOOP
        IF v_i <= 46 THEN
            v_dx := -200.0;
            v_dy := -300.0 + 300.0 * (v_i::double precision / 46.0);
        ELSIF v_i <= 48 THEN
            v_dx := -200.0 + 20.0 * ((v_i - 46)::double precision / 2.0);
            v_dy := 0.0;
        ELSIF v_i <= 60 THEN
            v_dx := -180.0 + 90.0 * ((v_i - 48)::double precision / 12.0);
            v_dy := 0.0;
        ELSIF v_i <= 91 THEN
            v_dx := -90.0;
            v_dy := 0.0;
        ELSIF v_i <= 108 THEN
            v_dx := -90.0 + 71.0 * ((v_i - 91)::double precision / 17.0);
            v_dy := 0.0;
        ELSE
            v_dx := -19.0;
            v_dy := 0.0;
        END IF;

        v_ts := '2026-12-28 08:00:00+08'::timestamptz + (v_i * interval '10 seconds');
        INSERT INTO sw.location_log (binding_id, trip_id, recorded_at, received_at, geom, battery)
        VALUES (
            1001,
            6,
            v_ts,
            v_ts,
            public.ST_SetSRID(public.ST_MakePoint(v_ox + v_dx, v_oy + v_dy), 4549),
            GREATEST(60, 88 - (v_i / 25))::smallint
        );

        IF v_i = 46 THEN SELECT level INTO v_lvl_46 FROM sw.alert WHERE elder_id = 1 AND status <> 'closed'; END IF;
        IF v_i = 48 THEN SELECT level INTO v_lvl_48 FROM sw.alert WHERE elder_id = 1 AND status <> 'closed'; END IF;
        IF v_i = 49 THEN SELECT level INTO v_lvl_49 FROM sw.alert WHERE elder_id = 1 AND status <> 'closed'; END IF;
        IF v_i = 50 THEN SELECT level INTO v_lvl_50 FROM sw.alert WHERE elder_id = 1 AND status <> 'closed'; END IF;
        IF v_i = 90 THEN SELECT level INTO v_lvl_90 FROM sw.alert WHERE elder_id = 1 AND status <> 'closed'; END IF;
        IF v_i = 91 THEN SELECT level INTO v_lvl_91 FROM sw.alert WHERE elder_id = 1 AND status <> 'closed'; END IF;
        IF v_i = 107 THEN SELECT level INTO v_lvl_107 FROM sw.alert WHERE elder_id = 1 AND status <> 'closed'; END IF;
        IF v_i = 108 THEN
            SELECT level INTO v_lvl_108 FROM sw.alert WHERE elder_id = 1 AND status <> 'closed';
            SELECT public.ST_Distance(els.geom, hc.geom) INTO v_dist_corr
            FROM sw.elder_latest_state els, sw.habit_corridor hc WHERE els.elder_id = 1 AND hc.corridor_id = 1;
            SELECT public.ST_Distance(els.geom, dz.geom) INTO v_dist_danger
            FROM sw.elder_latest_state els, sw.danger_zone dz WHERE els.elder_id = 1 AND dz.zone_id = 1;
        END IF;
    END LOOP;

    IF v_lvl_46 IS NOT NULL OR v_lvl_48 IS NOT NULL OR v_lvl_49 IS NOT NULL THEN
        RAISE EXCEPTION 'L1 触发过早: 46=%, 48=%, 49=%', v_lvl_46, v_lvl_48, v_lvl_49;
    END IF;
    IF v_lvl_50 <> 1 THEN RAISE EXCEPTION '08:08:20 (i=50) 应为 L1，实际=%', v_lvl_50; END IF;
    IF v_lvl_90 <> 1 THEN RAISE EXCEPTION '08:15:00 (i=90) 应仍为 L1，实际=%', v_lvl_90; END IF;
    IF v_lvl_91 <> 2 THEN RAISE EXCEPTION '08:15:10 (i=91) 应升级 L2，实际=%', v_lvl_91; END IF;
    IF v_lvl_107 <> 2 THEN RAISE EXCEPTION '08:17:50 (i=107) 应仍为 L2，实际=%', v_lvl_107; END IF;
    IF v_lvl_108 <> 3 THEN RAISE EXCEPTION '08:18:00 (i=108) 应升级 L3，实际=%', v_lvl_108; END IF;
    IF abs(v_dist_corr - 166.0) > 0.5 THEN RAISE EXCEPTION '距走廊距离异常: %', v_dist_corr; END IF;
    IF abs(v_dist_danger - 14.0) > 0.5 THEN RAISE EXCEPTION '距临水区距离异常: %', v_dist_danger; END IF;

    SELECT count(*) INTO v_outside_circle
    FROM sw.location_log
    WHERE binding_id = 1001 AND trip_id = 6 AND public.ST_Distance(geom, v_home) > 615.0;
    IF v_outside_circle <> 0 THEN RAISE EXCEPTION '轨迹超出 615m 圆形围栏点数: %', v_outside_circle; END IF;

    SELECT * INTO v_alert FROM sw.alert WHERE elder_id = 1 AND status <> 'closed';
    SELECT task_id INTO v_task_id FROM sw.assist_task WHERE alert_id = v_alert.alert_id AND end_time IS NULL;
    SELECT array_agg(user_id ORDER BY user_id) INTO v_cands FROM sw.task_candidate WHERE task_id = v_task_id;
    IF v_cands <> ARRAY[301, 302]::bigint[] THEN
        RAISE EXCEPTION '派单候选人应为 {301,302}，实际=%', v_cands;
    END IF;

    RAISE NOTICE '[5.2 PASS] 181 点 L1(50)->L2(91)->L3(108) 全部命中，距走廊=% m, 距临水=% m, 候选人=%',
        round(v_dist_corr::numeric, 2), round(v_dist_danger::numeric, 2), v_cands;

    -- 验证单点迟到不回退最新位置
    INSERT INTO sw.location_log (binding_id, trip_id, recorded_at, received_at, geom, battery)
    VALUES (1001, 6, '2026-12-28 08:01:05+08', '2026-12-28 08:30:05+08', v_home, 99);
    SELECT count(*) INTO v_cnt FROM sw.elder_latest_state
    WHERE elder_id = 1 AND last_valid_at = '2026-12-28 08:30:00+08';
    IF v_cnt <> 1 THEN RAISE EXCEPTION '迟到点错误回退了 elder_latest_state'; END IF;
    RAISE NOTICE '[5.3 PASS] 迟到点未回退最新有效位置';

    -- 验证 09:01 仍匹配早市走廊
    IF NOT sw.fn_is_corridor_active_at('daily', '07:00:00', '09:00:00', '2026-12-28 09:01:00+08', 15) THEN
        RAISE EXCEPTION '09:01 应仍匹配放宽后的早市走廊';
    END IF;
    IF sw.fn_is_corridor_active_at('daily', '07:00:00', '09:00:00', '2026-12-28 09:15:00+08', 15) THEN
        RAISE EXCEPTION '09:15 左闭右开应不匹配早市走廊';
    END IF;
    RAISE NOTICE '[5.3 PASS] 分时走廊 [06:45, 09:15) 校验通过';
END
$$;

-- =============================================================================
-- 第三部分：验证第 5.3 节 RLS 矩阵（接单前 0 -> 接单后 1 -> 结单后 0、医生/管理员/撤销授权）
-- =============================================================================

-- 3.1 接单前：网格员甲(301)查最新位置 = 0 行；丙(303)连任务也看不到 = 0 行
BEGIN;
SET LOCAL ROLE sw_worker;
SELECT set_config('app.current_user_id', '301', true);
DO $$
DECLARE v_loc integer; v_task integer;
BEGIN
    SELECT count(*) INTO v_loc FROM sw.v_elder_latest_state WHERE elder_id = 1;
    SELECT count(*) INTO v_task FROM sw.assist_task WHERE end_time IS NULL;
    IF v_loc <> 0 OR v_task <> 1 THEN
        RAISE EXCEPTION '接单前 301 可见性异常: loc=%, task=%', v_loc, v_task;
    END IF;
    RAISE NOTICE '[RLS PASS] 接单前网格员甲(301): latest_state=0 行, task=1 行';
END $$;
COMMIT;

BEGIN;
SET LOCAL ROLE sw_worker;
SELECT set_config('app.current_user_id', '303', true);
DO $$
DECLARE v_task integer; v_loc integer;
BEGIN
    SELECT count(*) INTO v_task FROM sw.assist_task;
    SELECT count(*) INTO v_loc FROM sw.v_elder_latest_state WHERE elder_id = 1;
    IF v_task <> 0 OR v_loc <> 0 THEN
        RAISE EXCEPTION '非候选人 303 可见性异常: task=%, loc=%', v_task, v_loc;
    END IF;
    RAISE NOTICE '[RLS PASS] 非候选人网格员丙(303): task=0 行, latest_state=0 行';
END $$;
COMMIT;

-- 3.2 网格员甲(301)接单 -> 301 可见 1 行 + 东南约 51m / 距步道 16m；乙(302)仍为 0 行
BEGIN;
SET LOCAL ROLE sw_worker;
SELECT set_config('app.current_user_id', '301', true);
DO $$
DECLARE
    v_task_id bigint;
    v_loc integer;
    v_dist double precision;
    v_bearing double precision;
    v_ww_dist double precision;
BEGIN
    SELECT task_id INTO v_task_id FROM sw.assist_task WHERE end_time IS NULL LIMIT 1;
    PERFORM sw.fn_accept_task(v_task_id);
    SELECT count(*) INTO v_loc FROM sw.v_elder_latest_state WHERE elder_id = 1;
    IF v_loc <> 1 THEN
        RAISE EXCEPTION '接单后 301 应看到 1 行 latest_state，实际=%', v_loc;
    END IF;
    SELECT
        public.ST_Distance(wl.geom, els.geom),
        degrees(public.ST_Azimuth(wl.geom, els.geom)),
        public.ST_Distance(w.geom, els.geom)
    INTO v_dist, v_bearing, v_ww_dist
    FROM sw.worker_location wl, sw.v_elder_latest_state els, sw.walkway w
    WHERE wl.user_id = 301 AND els.elder_id = 1 AND w.path_id = 1;
    RAISE NOTICE '[RLS PASS] 接单后网格员甲(301): latest_state=1 行, 方位=%°, 距离=% m, 距路口步道=% m',
        round(v_bearing::numeric, 1), round(v_dist::numeric, 1), round(v_ww_dist::numeric, 1);
END $$;
COMMIT;

BEGIN;
SET LOCAL ROLE sw_worker;
SELECT set_config('app.current_user_id', '302', true);
DO $$
DECLARE v_loc integer;
BEGIN
    SELECT count(*) INTO v_loc FROM sw.v_elder_latest_state WHERE elder_id = 1;
    IF v_loc <> 0 THEN
        RAISE EXCEPTION '未接单候选人 302 不应看到位置，实际=%', v_loc;
    END IF;
    RAISE NOTICE '[RLS PASS] 另一候选人网格员乙(302): latest_state=0 行';
END $$;
COMMIT;

-- 3.3 家属确认平安 -> 关闭告警与任务，网格员甲(301)立即回到 0 行
BEGIN;
SET LOCAL ROLE sw_family;
SELECT set_config('app.current_user_id', '201', true);
DO $$
DECLARE v_alert_id bigint;
BEGIN
    SELECT alert_id INTO v_alert_id FROM sw.alert WHERE elder_id = 1 AND status <> 'closed';
    PERFORM sw.fn_confirm_safe(v_alert_id);
END $$;
COMMIT;

BEGIN;
SET LOCAL ROLE sw_worker;
SELECT set_config('app.current_user_id', '301', true);
DO $$
DECLARE v_loc integer;
BEGIN
    SELECT count(*) INTO v_loc FROM sw.v_elder_latest_state WHERE elder_id = 1;
    IF v_loc <> 0 THEN
        RAISE EXCEPTION '结单后 301 应立即回到 0 行，实际=%', v_loc;
    END IF;
    RAISE NOTICE '[RLS PASS] 结单后网格员甲(301): latest_state=0 行';
END $$;
COMMIT;

-- 3.4 医生(401)可读健康事件（无坐标），不可读最新位置/轨迹
BEGIN;
SET LOCAL ROLE sw_doctor;
SELECT set_config('app.current_user_id', '401', true);
DO $$
DECLARE v_cnt integer; v_denied boolean := false;
BEGIN
    SELECT count(*) INTO v_cnt FROM sw.v_health_events WHERE elder_id = 1;
    IF v_cnt < 2 THEN RAISE EXCEPTION '医生应可见健康记录，实际=%', v_cnt; END IF;
    BEGIN
        PERFORM 1 FROM sw.v_elder_latest_state;
    EXCEPTION WHEN insufficient_privilege THEN
        v_denied := true;
    END;
    IF NOT v_denied THEN RAISE EXCEPTION '医生不应具备 v_elder_latest_state 查询权限'; END IF;
    RAISE NOTICE '[RLS PASS] 医生(401): v_health_events=% 行（无坐标），v_elder_latest_state 被拒绝', v_cnt;
END $$;
COMMIT;

-- 3.5 管理员(501)不可读个人轨迹与最新位置
BEGIN;
SET LOCAL ROLE sw_admin;
SELECT set_config('app.current_user_id', '501', true);
DO $$
DECLARE v_denied_loc boolean := false; v_denied_els boolean := false;
BEGIN
    BEGIN
        PERFORM 1 FROM sw.location_log;
    EXCEPTION WHEN insufficient_privilege THEN
        v_denied_loc := true;
    END;
    BEGIN
        PERFORM 1 FROM sw.v_elder_latest_state;
    EXCEPTION WHEN insufficient_privilege THEN
        v_denied_els := true;
    END;
    IF NOT v_denied_loc OR NOT v_denied_els THEN
        RAISE EXCEPTION '管理员不应具备轨迹或最新位置权限';
    END IF;
    RAISE NOTICE '[RLS PASS] 管理员(501): location_log 与 v_elder_latest_state 均被拒绝';
END $$;
COMMIT;

-- 3.6 撤销家属授权后立即返回 0 行（测完恢复授权）
BEGIN;
SET LOCAL ROLE sw_elder;
SELECT set_config('app.current_user_id', '101', true);
DELETE FROM sw.care_access WHERE elder_id = 1 AND user_id = 201 AND scope = 'location';
COMMIT;

BEGIN;
SET LOCAL ROLE sw_family;
SELECT set_config('app.current_user_id', '201', true);
DO $$
DECLARE v_loc integer; v_trk integer;
BEGIN
    SELECT count(*) INTO v_loc FROM sw.v_elder_latest_state WHERE elder_id = 1;
    SELECT count(*) INTO v_trk FROM sw.v_location_corridor_match WHERE elder_id = 1;
    IF v_loc <> 0 OR v_trk <> 0 THEN
        RAISE EXCEPTION '撤销授权后家属仍可见数据: loc=%, trk=%', v_loc, v_trk;
    END IF;
    RAISE NOTICE '[RLS PASS] 撤销 location 授权后家属(201): latest_state=0 行, tracks=0 行';
END $$;
COMMIT;

BEGIN;
SET LOCAL ROLE sw_elder;
SELECT set_config('app.current_user_id', '101', true);
INSERT INTO sw.care_access (elder_id, user_id, scope, valid_from, valid_until)
VALUES (1, 201, 'location', '2026-12-01 00:00:00+08', NULL)
ON CONFLICT (elder_id, user_id, scope) DO NOTHING;
COMMIT;

-- =============================================================================
-- 第四部分：验证漂移、乘车有效、断联不累计滞留、一级自动恢复 auto_resolved、排他约束
-- =============================================================================

DO $$
DECLARE
    v_origin public.geometry;
    v_ox double precision;
    v_oy double precision;
    v_flag text;
    v_cnt integer;
    v_overlap_blocked boolean := false;
    v_action text;
BEGIN
    v_origin := public.ST_Transform(public.ST_SetSRID(public.ST_MakePoint(120.132773, 30.308495), 4326), 4549);
    v_ox := public.ST_X(v_origin);
    v_oy := public.ST_Y(v_origin);

    -- 4.1 排他约束验证：重叠绑定必须报错
    BEGIN
        INSERT INTO sw.device_binding (device_id, elder_id, bind_time, unbind_time)
        VALUES (1001, 1, '2026-12-10 00:00:00+08', NULL);
    EXCEPTION WHEN exclusion_violation THEN
        v_overlap_blocked := true;
    END;
    IF NOT v_overlap_blocked THEN RAISE EXCEPTION 'device_binding 排他约束未拦截重叠区间'; END IF;
    RAISE NOTICE '[CONSTRAINT PASS] device_binding EXCLUDE USING gist 重叠绑定已拦截';

    -- 4.2 独立行程 trip_id=7 测试单点漂移、连续乘车与一级偏离 auto_resolved
    INSERT INTO sw.trip (binding_id, trip_id, route_name, started_at, ended_at)
    VALUES (1001, 7, '早市路线', '2026-12-29 08:00:00+08', NULL);

    -- 正常点 (-200, 0)
    INSERT INTO sw.location_log (binding_id, trip_id, recorded_at, received_at, geom, battery)
    VALUES (1001, 7, '2026-12-29 08:00:00+08', '2026-12-29 08:00:00+08',
            public.ST_SetSRID(public.ST_MakePoint(v_ox - 200, v_oy), 4549), 90);
    -- 单点跳出 200m (20 m/s -> pending)
    INSERT INTO sw.location_log (binding_id, trip_id, recorded_at, received_at, geom, battery)
    VALUES (1001, 7, '2026-12-29 08:00:10+08', '2026-12-29 08:00:10+08',
            public.ST_SetSRID(public.ST_MakePoint(v_ox, v_oy), 4549), 90);
    -- 回落到 (-198, 0) -> 跳点复核为 drift
    INSERT INTO sw.location_log (binding_id, trip_id, recorded_at, received_at, geom, battery)
    VALUES (1001, 7, '2026-12-29 08:00:20+08', '2026-12-29 08:00:20+08',
            public.ST_SetSRID(public.ST_MakePoint(v_ox - 198, v_oy), 4549), 90);

    SELECT quality_flag INTO v_flag FROM sw.location_log
    WHERE binding_id = 1001 AND recorded_at = '2026-12-29 08:00:10+08';
    IF v_flag <> 'drift' THEN RAISE EXCEPTION '单点跳变应复核为 drift，实际=%', v_flag; END IF;
    RAISE NOTICE '[RULE PASS] 单点跳变已复核为 drift';

    -- 连续乘车（方向差 0°，速度均 15 m/s -> 两点均为 valid）
    INSERT INTO sw.location_log (binding_id, trip_id, recorded_at, received_at, geom, battery)
    VALUES (1001, 7, '2026-12-29 08:00:30+08', '2026-12-29 08:00:30+08',
            public.ST_SetSRID(public.ST_MakePoint(v_ox - 198, v_oy + 150), 4549), 90);
    INSERT INTO sw.location_log (binding_id, trip_id, recorded_at, received_at, geom, battery)
    VALUES (1001, 7, '2026-12-29 08:00:40+08', '2026-12-29 08:00:40+08',
            public.ST_SetSRID(public.ST_MakePoint(v_ox - 198, v_oy + 300), 4549), 90);

    SELECT count(*) INTO v_cnt FROM sw.location_log
    WHERE binding_id = 1001
      AND recorded_at IN ('2026-12-29 08:00:30+08', '2026-12-29 08:00:40+08')
      AND quality_flag = 'valid';
    IF v_cnt <> 2 THEN RAISE EXCEPTION '连续乘车两点应均为 valid，实际=%', v_cnt; END IF;
    RAISE NOTICE '[RULE PASS] 连续乘车两点均保持 valid';

    -- 连续 3 点偏离 -> L1，随后连续 3 点回到走廊 -> auto_resolved
    INSERT INTO sw.location_log (binding_id, trip_id, recorded_at, received_at, geom, battery)
    VALUES (1001, 7, '2026-12-29 08:05:00+08', '2026-12-29 08:05:00+08',
            public.ST_SetSRID(public.ST_MakePoint(v_ox - 170, v_oy), 4549), 89);
    INSERT INTO sw.location_log (binding_id, trip_id, recorded_at, received_at, geom, battery)
    VALUES (1001, 7, '2026-12-29 08:05:10+08', '2026-12-29 08:05:10+08',
            public.ST_SetSRID(public.ST_MakePoint(v_ox - 165, v_oy), 4549), 89);
    INSERT INTO sw.location_log (binding_id, trip_id, recorded_at, received_at, geom, battery)
    VALUES (1001, 7, '2026-12-29 08:05:20+08', '2026-12-29 08:05:20+08',
            public.ST_SetSRID(public.ST_MakePoint(v_ox - 160, v_oy), 4549), 89);

    SELECT count(*) INTO v_cnt FROM sw.alert WHERE elder_id = 1 AND status <> 'closed' AND level = 1;
    IF v_cnt <> 1 THEN RAISE EXCEPTION '连续 3 点偏离应触发 L1 告警'; END IF;

    INSERT INTO sw.location_log (binding_id, trip_id, recorded_at, received_at, geom, battery)
    VALUES (1001, 7, '2026-12-29 08:05:30+08', '2026-12-29 08:05:30+08',
            public.ST_SetSRID(public.ST_MakePoint(v_ox - 200, v_oy), 4549), 89);
    INSERT INTO sw.location_log (binding_id, trip_id, recorded_at, received_at, geom, battery)
    VALUES (1001, 7, '2026-12-29 08:05:40+08', '2026-12-29 08:05:40+08',
            public.ST_SetSRID(public.ST_MakePoint(v_ox - 200, v_oy), 4549), 89);
    INSERT INTO sw.location_log (binding_id, trip_id, recorded_at, received_at, geom, battery)
    VALUES (1001, 7, '2026-12-29 08:05:50+08', '2026-12-29 08:05:50+08',
            public.ST_SetSRID(public.ST_MakePoint(v_ox - 200, v_oy), 4549), 89);

    SELECT action INTO v_action FROM sw.alert_history ORDER BY history_id DESC LIMIT 1;
    IF v_action <> 'auto_resolved' THEN RAISE EXCEPTION '连续 3 点返回应记录 auto_resolved，实际=%', v_action; END IF;
    RAISE NOTICE '[RULE PASS] 一级偏离连续 3 点返回后已自动关闭 (auto_resolved)';

    -- 4.3 恢复整洁的小河直街演示基线（保留历史样本及 trip 6 的 181 点）
    DELETE FROM sw.location_log WHERE binding_id = 1001 AND trip_id = 7;
    DELETE FROM sw.trip WHERE binding_id = 1001 AND trip_id = 7;
    DELETE FROM sw.task_candidate;
    DELETE FROM sw.assist_task;
    DELETE FROM sw.alert_history;
    DELETE FROM sw.alert;
    DELETE FROM sw.location_log WHERE binding_id = 1001 AND trip_id = 6 AND recorded_at = '2026-12-28 08:01:05+08';

    -- 重新对齐 elder_latest_state 到 181 点末端 08:30:00 (-19, 0)
    UPDATE sw.elder_latest_state
    SET last_reported_at = '2026-12-28 08:30:00+08',
        last_valid_at    = '2026-12-28 08:30:00+08',
        geom             = public.ST_SetSRID(public.ST_MakePoint(v_ox - 19, v_oy), 4549),
        battery          = 81,
        quality_flag     = 'valid'
    WHERE elder_id = 1;

    -- 重新触发一条处于 08:18:00 状态的演示级三级告警 + 待接单任务（供并发测试与前端直连展示）
    PERFORM sw.fn_upsert_alert_internal(
        1,
        ARRAY['deviation', 'loitering', 'near_danger']::text[],
        public.ST_SetSRID(public.ST_MakePoint(v_ox - 19, v_oy), 4549),
        '2026-12-28 08:18:00+08',
        NULL,
        '演示基线三级告警：距走廊 166 米、距临水禁入区 14 米'
    );
END
$$;

SELECT
    table_name,
    (xpath('/row/cnt/text()', query_to_xml(format('SELECT count(*) AS cnt FROM sw.%I', table_name), false, true, '')))[1]::text::int AS row_count
FROM information_schema.tables
WHERE table_schema = 'sw' AND table_type = 'BASE TABLE'
ORDER BY table_name;
