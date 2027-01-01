-- 作业第 5 步独立可回滚验收脚本。
-- 以能创建扩展和角色的管理员在独立 PostgreSQL 16+ 库执行，依赖 PostGIS 扩展。
-- 教学子集（每日固定时段，不含日期类型、宽限、连续偏离升级及漂移复核）：时空习惯走廊匹配（三态 in_corridor）、禁入/临近风险触发器、
-- 多走廊去重聚合、两类索引（B-Tree + GiST）、多角色 RLS 隔离与 KNN 派单查询。末尾回滚无残留。
BEGIN;
CREATE EXTENSION IF NOT EXISTS postgis;
CREATE SCHEMA pathguard_lab;
SET LOCAL search_path=pathguard_lab,public,pg_catalog;

-- 5.1 建表与完整性约束（EPSG:4549 平面坐标，单位：米）
CREATE TABLE fix (
    person bigint NOT NULL,
    sampled_at timestamptz NOT NULL,
    received_at timestamptz NOT NULL DEFAULT transaction_timestamp(),
    geom geometry(Point,4549) NOT NULL,
    PRIMARY KEY (person, sampled_at),
    CHECK (received_at >= sampled_at)
);

CREATE TABLE corridor (
    corridor_id int PRIMARY KEY,
    person bigint NOT NULL,
    route_name text NOT NULL,
    start_time time NOT NULL,
    end_time time NOT NULL,
    geom geometry(MultiPolygon,4549) NOT NULL CHECK (ST_IsValid(geom) AND NOT ST_IsEmpty(geom)),
    CHECK (start_time <> end_time)
);

CREATE TABLE risk (
    id int PRIMARY KEY,
    name text NOT NULL,
    is_forbidden boolean NOT NULL DEFAULT false,
    geom geometry(Polygon,4549) NOT NULL CHECK (ST_IsValid(geom) AND NOT ST_IsEmpty(geom))
);

CREATE TABLE worker (
    worker_id int PRIMARY KEY,
    name text NOT NULL,
    on_duty boolean NOT NULL DEFAULT true,
    geom geometry(Point,4549) NOT NULL
);

CREATE TABLE warning (
    person bigint NOT NULL,
    sampled_at timestamptz NOT NULL,
    zone_id int NOT NULL REFERENCES risk(id) ON DELETE RESTRICT,
    level smallint NOT NULL CHECK (level BETWEEN 1 AND 3),
    reason text NOT NULL,
    PRIMARY KEY (person, sampled_at, zone_id),
    FOREIGN KEY (person, sampled_at) REFERENCES fix(person, sampled_at)
);

-- 5.2 两个调用者权限视图（security_invoker = true）
-- 视图 1：最新位置视图
CREATE VIEW v_latest WITH (security_invoker=true) AS
SELECT DISTINCT ON (person) person, sampled_at, received_at, geom
FROM fix
ORDER BY person, sampled_at DESC;

-- 视图 2：按老人与北京时间时段匹配适用走廊的时空关联视图
-- 采用 bool_or / MIN 聚合，多条重叠安全走廊不会重复计数；无适用走廊时 in_corridor 返回 NULL。
CREATE VIEW v_fix_corridor_match WITH (security_invoker=true) AS
SELECT
    f.person,
    f.sampled_at,
    f.geom,
    (
        SELECT bool_or(ST_Covers(c.geom, f.geom))
        FROM corridor c
        WHERE c.person = f.person
          AND (f.sampled_at AT TIME ZONE 'Asia/Shanghai')::time >= c.start_time
          AND (f.sampled_at AT TIME ZONE 'Asia/Shanghai')::time < c.end_time
    ) AS in_corridor,
    (
        SELECT MIN(ST_Distance(f.geom, c.geom))
        FROM corridor c
        WHERE c.person = f.person
          AND (f.sampled_at AT TIME ZONE 'Asia/Shanghai')::time >= c.start_time
          AND (f.sampled_at AT TIME ZONE 'Asia/Shanghai')::time < c.end_time
    ) AS distance_to_corridor_m
FROM fix f;

-- 5.3 两类索引（数值/时间复合 B-Tree + 空间 GiST）
CREATE INDEX fix_by_person_time ON fix USING btree (person, sampled_at DESC);
CREATE INDEX corridor_by_geom ON corridor USING gist (geom);
CREATE INDEX risk_by_geom ON risk USING gist (geom);
CREATE INDEX worker_by_geom ON worker USING gist (geom);

-- 5.4 多角色权限与行级安全（RLS）
-- 家属角色仅可读取获授权对象（person=2）的定位、走廊与视图；设施管理员仅维护风险区，严禁读取定位。
CREATE ROLE pathguard_lab_family NOLOGIN;
CREATE ROLE pathguard_lab_facility NOLOGIN;
GRANT USAGE ON SCHEMA pathguard_lab TO pathguard_lab_family, pathguard_lab_facility;
GRANT SELECT ON fix, corridor, risk, worker, warning, v_latest, v_fix_corridor_match TO pathguard_lab_family;
GRANT SELECT, INSERT, UPDATE ON risk TO pathguard_lab_facility;

ALTER TABLE fix ENABLE ROW LEVEL SECURITY;
CREATE POLICY family_fix_2 ON fix FOR SELECT TO pathguard_lab_family USING (person = 2);
ALTER TABLE corridor ENABLE ROW LEVEL SECURITY;
CREATE POLICY family_corridor_2 ON corridor FOR SELECT TO pathguard_lab_family USING (person = 2);
ALTER TABLE warning ENABLE ROW LEVEL SECURITY;
CREATE POLICY family_warning_2 ON warning FOR SELECT TO pathguard_lab_family USING (person = 2);

-- 5.5 函数与触发器：定位入库时判断禁入区及“走廊外且距风险区 <= 15m”
CREATE FUNCTION record_hit() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    v_in_corridor boolean;
BEGIN
    SELECT bool_or(ST_Covers(c.geom, NEW.geom))
    INTO v_in_corridor
    FROM pathguard_lab.corridor c
    WHERE c.person = NEW.person
      AND (NEW.sampled_at AT TIME ZONE 'Asia/Shanghai')::time >= c.start_time
      AND (NEW.sampled_at AT TIME ZONE 'Asia/Shanghai')::time < c.end_time;

    INSERT INTO pathguard_lab.warning (person, sampled_at, zone_id, level, reason)
    SELECT NEW.person, NEW.sampled_at, r.id,
           CASE WHEN r.is_forbidden AND ST_Covers(r.geom, NEW.geom) THEN 3 ELSE 2 END,
           CASE WHEN r.is_forbidden AND ST_Covers(r.geom, NEW.geom) THEN 'forbidden_zone' ELSE 'near_danger' END
    FROM pathguard_lab.risk r
    WHERE (r.is_forbidden AND ST_Covers(r.geom, NEW.geom))
       OR (v_in_corridor IS FALSE AND ST_DWithin(NEW.geom, r.geom, 15.0))
    ON CONFLICT DO NOTHING;
    RETURN NEW;
END $$;

CREATE TRIGGER after_fix AFTER INSERT ON fix
FOR EACH ROW EXECUTE FUNCTION record_hit();

-- 5.6 插入模拟空间与时空数据（含重叠双走廊、风险区、在岗/离岗网格员与定位点）
SET LOCAL ROLE pathguard_lab_facility;
INSERT INTO risk (id, name, is_forbidden, geom) VALUES
    (1, '河岸无护栏警示段', false, ST_MakeEnvelope(500030, 3350020, 500050, 3350040, 4549)),
    (2, '施工禁入围挡', true, ST_MakeEnvelope(500090, 3350000, 500110, 3350020, 4549));
RESET ROLE;

-- 为 2 号老人构造两条在 07:00–09:00 重叠的早间走廊，验证多走廊不产生重复计数
INSERT INTO corridor (corridor_id, person, route_name, start_time, end_time, geom) VALUES
    (1, 2, '晨练路线A', '07:00', '09:00', ST_Multi(ST_MakeEnvelope(499970, 3349990, 500020, 3350015, 4549))),
    (2, 2, '买菜路线B', '07:00', '09:00', ST_Multi(ST_MakeEnvelope(499975, 3349992, 500018, 3350012, 4549)));

INSERT INTO worker (worker_id, name, on_duty, geom) VALUES
    (311, '网格员甲', true,  ST_SetSRID(ST_MakePoint(500060, 3350050), 4549)),
    (312, '网格员乙', true,  ST_SetSRID(ST_MakePoint(500120, 3350010), 4549)),
    (313, '网格员丙', false, ST_SetSRID(ST_MakePoint(500035, 3350025), 4549));

-- 写入 4 条定位：2 号早间走廊内 -> 2 号早间偏离且临近警示区(<=15m) -> 2 号午间无适用走廊 -> 3 号进入禁入区
INSERT INTO fix (person, sampled_at, received_at, geom) VALUES
    (2, '2026-12-28 08:00:00+08', '2026-12-28 08:00:01+08', ST_SetSRID(ST_MakePoint(499990, 3350005), 4549)),
    (2, '2026-12-28 08:00:10+08', '2026-12-28 08:00:11+08', ST_SetSRID(ST_MakePoint(500035, 3350012), 4549)),
    (2, '2026-12-28 12:00:00+08', '2026-12-28 12:00:01+08', ST_SetSRID(ST_MakePoint(500035, 3350012), 4549)),
    (3, '2026-12-28 08:00:10+08', '2026-12-28 08:00:11+08', ST_SetSRID(ST_MakePoint(500095, 3350010), 4549));

DO $$ BEGIN
    IF (SELECT count(*) FROM warning) <> 2 THEN
        RAISE EXCEPTION '触发器告警记录数量异常，预期 2 条';
    END IF;
    IF has_table_privilege('pathguard_lab_facility', 'pathguard_lab.fix', 'SELECT') THEN
        RAISE EXCEPTION '设施管理员不得读取定位表';
    END IF;
END $$;

-- 同一禁入区外侧 10 米与边界分别触发二级、三级。回滚夹具，保留原查询数据。
SAVEPOINT risk_edges;
INSERT INTO fix(person,sampled_at,received_at,geom)
SELECT 2,t,t,ST_SetSRID(ST_MakePoint(x,3350010),4549)
FROM (VALUES (timestamptz '2026-12-28 08:01+08',500080),
             (timestamptz '2026-12-28 08:02+08',500090)) AS edge(t,x);
DO $$ BEGIN
 IF (SELECT array_agg(level ORDER BY sampled_at) FROM warning WHERE person=2 AND zone_id=2)
      IS DISTINCT FROM ARRAY[2,3]::smallint[]
 OR (SELECT array_agg(reason ORDER BY sampled_at) FROM warning WHERE person=2 AND zone_id=2)
      IS DISTINCT FROM ARRAY['near_danger','forbidden_zone']
 THEN RAISE EXCEPTION '禁区外侧和边界判定错误'; END IF;
END $$;
ROLLBACK TO risk_edges;

-- 5.7 三个核心应用查询（切换家属角色同步验证 RLS）
SET LOCAL ROLE pathguard_lab_family;

-- 查询 A：分时轨迹回放与轨迹长度（2 号对象 08:00–09:00）
SELECT person,
       count(*) AS point_count,
       ST_AsText(ST_MakeLine(geom ORDER BY sampled_at)) AS path,
       round(ST_Length(ST_MakeLine(geom ORDER BY sampled_at))::numeric, 2) AS metres
FROM fix
WHERE sampled_at >= '2026-12-28 08:00:00+08' AND sampled_at < '2026-12-28 09:00:00+08'
GROUP BY person;

-- 查询 B：偏离适用走廊且距风险区 <= 15m 的时空关联判断（基于 v_fix_corridor_match）
SELECT m.person, m.sampled_at, m.in_corridor,
       round(m.distance_to_corridor_m::numeric, 2) AS dist_corridor_m,
       r.name AS risk_name,
       round(ST_Distance(m.geom, r.geom)::numeric, 2) AS dist_risk_m
FROM v_fix_corridor_match m
JOIN risk r ON ST_DWithin(m.geom, r.geom, 15.0)
WHERE m.in_corridor IS FALSE
ORDER BY m.sampled_at;

-- 查询 C：基于最新位置视图的附近在岗网格员 KNN 排序
SELECT l.person, l.sampled_at, w.worker_id, w.name,
       round(ST_Distance(l.geom, w.geom)::numeric, 2) AS dist_m
FROM v_latest l
CROSS JOIN LATERAL (
    SELECT worker_id, name, geom
    FROM worker
    WHERE on_duty = true
    ORDER BY geom <-> l.geom
    LIMIT 2
) w;

DO $$ BEGIN
    -- 验证 RLS：仅可见 2 号对象 3 条定位，且多走廊不造成 v_fix_corridor_match 行数翻倍
    IF (SELECT count(*) FROM fix) <> 3
       OR (SELECT count(*) FROM v_fix_corridor_match) <> 3
       OR EXISTS (SELECT FROM v_latest WHERE person <> 2)
       OR (SELECT count(*) FROM warning) <> 1 THEN
        RAISE EXCEPTION 'RLS 或多走廊去重校验失败';
    END IF;
    -- 验证三态语义：08:00:00 在走廊内(true)，08:00:10 偏离(false)，12:00:00 无适用走廊(NULL)
    IF (SELECT in_corridor FROM v_fix_corridor_match WHERE sampled_at = '2026-12-28 08:00:00+08') IS NOT TRUE
       OR (SELECT in_corridor FROM v_fix_corridor_match WHERE sampled_at = '2026-12-28 08:00:10+08') IS NOT FALSE
       OR (SELECT in_corridor FROM v_fix_corridor_match WHERE sampled_at = '2026-12-28 12:00:00+08') IS NOT NULL THEN
        RAISE EXCEPTION 'v_fix_corridor_match 三态判断异常';
    END IF;
END $$;

RESET ROLE;
ROLLBACK;
