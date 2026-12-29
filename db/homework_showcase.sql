-- 作业第 5 步。以能创建扩展和角色的管理员在独立 PostgreSQL 16+ 库执行。
-- 需要已安装 PostGIS 包。无需 PathGuard 表或演示数据。末尾回滚，重复执行无残留。
BEGIN;
CREATE EXTENSION IF NOT EXISTS postgis;
CREATE SCHEMA pathguard_lab;
SET LOCAL search_path=pathguard_lab,public,pg_catalog;

-- 5.1 建表与完整性约束。4549 平面坐标，距离单位为米。
CREATE TABLE fix (
 person bigint NOT NULL, sampled_at timestamptz NOT NULL,
 geom geometry(Point,4549) NOT NULL, PRIMARY KEY(person,sampled_at)
);
CREATE TABLE risk (
 id int PRIMARY KEY, name text NOT NULL, geom geometry(Polygon,4549) NOT NULL CHECK(ST_IsValid(geom))
);
CREATE TABLE warning (
 person bigint, sampled_at timestamptz, zone_id int REFERENCES risk,
 PRIMARY KEY(person,sampled_at,zone_id), FOREIGN KEY(person,sampled_at) REFERENCES fix
);
-- 5.2 两个调用者权限视图
CREATE VIEW latest WITH (security_invoker=true) AS
 SELECT DISTINCT ON(person) * FROM fix ORDER BY person,sampled_at DESC;
CREATE VIEW hits WITH (security_invoker=true) AS
 SELECT f.person,f.sampled_at,r.name FROM fix f JOIN risk r ON ST_Covers(r.geom,f.geom);

-- 5.3 时间范围 B-Tree 和空间 GiST
CREATE INDEX fix_by_time ON fix USING btree(sampled_at);
CREATE INDEX risk_by_geom ON risk USING gist(geom);
CREATE INDEX fix_by_geom ON fix USING gist(geom);

-- 5.4 角色与行级权限。家属账号只看被授权的 2 号对象，设施管理员只维护风险区。
CREATE ROLE pathguard_lab_family NOLOGIN;
CREATE ROLE pathguard_lab_facility NOLOGIN;
GRANT USAGE ON SCHEMA pathguard_lab TO pathguard_lab_family,pathguard_lab_facility;
GRANT SELECT ON risk,fix,latest,hits TO pathguard_lab_family;
GRANT SELECT,INSERT,UPDATE ON risk TO pathguard_lab_facility;
ALTER TABLE fix ENABLE ROW LEVEL SECURITY;
CREATE POLICY family_2 ON fix FOR SELECT TO pathguard_lab_family USING(person=2);

-- 5.5 函数和触发器。含边界命中，告警写入与定位共用事务。
CREATE FUNCTION record_hit() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 INSERT INTO pathguard_lab.warning
 SELECT NEW.person,NEW.sampled_at,id FROM pathguard_lab.risk WHERE ST_Covers(geom,NEW.geom);
 RETURN NEW;
END $$;
CREATE TRIGGER after_fix AFTER INSERT ON fix FOR EACH ROW EXECUTE FUNCTION record_hit();

-- 5.6 两组模拟空间数据
SET LOCAL ROLE pathguard_lab_facility;
INSERT INTO risk VALUES
 (1,'路口示例',ST_MakeEnvelope(500000,3350000,500010,3350010,4549)),
 (2,'岸边示例',ST_MakeEnvelope(500090,3350000,500110,3350010,4549));
RESET ROLE;
INSERT INTO fix VALUES
 (2,'2026-12-28 08:00+08',ST_SetSRID(ST_MakePoint(499980,3350005),4549)),
 (2,'2026-12-28 08:00:10+08',ST_SetSRID(ST_MakePoint(500000,3350005),4549)),
 (3,'2026-12-28 08:00:10+08',ST_SetSRID(ST_MakePoint(500095,3350005),4549));
DO $$ BEGIN
 IF (SELECT count(*) FROM warning)<>2 THEN RAISE EXCEPTION '触发器或边界判断错误'; END IF;
 IF has_table_privilege('pathguard_lab_facility','pathguard_lab.fix','SELECT') THEN
   RAISE EXCEPTION '设施管理员不得读取定位'; END IF;
END $$;

-- 5.7 时空查询，切换到家属身份验证 RLS
SET LOCAL ROLE pathguard_lab_family;
-- A. 时间窗口内的有序轨迹与长度，预期 20 米
SELECT person,ST_AsText(ST_MakeLine(geom ORDER BY sampled_at)) AS path,
 ST_Length(ST_MakeLine(geom ORDER BY sampled_at)) AS metres
FROM fix WHERE sampled_at >= '2026-12-28 08:00+08' AND sampled_at < '2026-12-28 09:00+08' GROUP BY person;
-- B. 点面命中，预期只有 2 号对象的路口记录
SELECT * FROM hits ORDER BY sampled_at;
-- C. 对每个可见对象查询最近风险区及 15 米范围判断
SELECT l.person,l.sampled_at,z.name,ST_Distance(l.geom,z.geom) AS metres,ST_DWithin(l.geom,z.geom,15) AS nearby
 FROM latest l CROSS JOIN LATERAL (SELECT * FROM risk ORDER BY geom <-> l.geom LIMIT 1) z;
DO $$ BEGIN
 IF (SELECT count(*) FROM fix)<>2 OR EXISTS(SELECT FROM latest WHERE person<>2)
 OR (SELECT count(*) FROM hits)<>1 THEN RAISE EXCEPTION 'RLS 验证失败'; END IF;
END $$;
RESET ROLE;
ROLLBACK;
