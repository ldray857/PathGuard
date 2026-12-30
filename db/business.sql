-- 在 schema.sql 末尾安装。适用于新建库，统一封装服务端目录、状态与写入权限。
BEGIN;
DO $$ BEGIN
 IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname='sw_ingest') THEN
   CREATE ROLE sw_ingest NOLOGIN NOINHERIT NOBYPASSRLS;
 END IF;
END $$;
GRANT sw_ingest TO sw_backend;
GRANT USAGE ON SCHEMA sw TO sw_ingest;
GRANT INSERT ON sw.elder TO sw_admin;
CREATE POLICY admin_open_elder ON sw.elder FOR INSERT TO sw_admin WITH CHECK (true);
REVOKE UPDATE ON sw.app_user FROM sw_admin;
GRANT UPDATE(name,community) ON sw.app_user TO sw_admin;
REVOKE UPDATE(assignee_id,accepted_at) ON sw.assist_task FROM sw_worker;

GRANT INSERT(elder_id,route_name,day_type,start_time,end_time),
      UPDATE(route_name,day_type,start_time,end_time), DELETE ON sw.habit_corridor TO sw_family,sw_elder;
GRANT USAGE ON SEQUENCE sw.habit_corridor_corridor_id_seq TO sw_family,sw_elder;
CREATE POLICY elder_config ON sw.habit_corridor FOR ALL TO sw_elder
 USING (sw.fn_is_elder_self(elder_id)) WITH CHECK (sw.fn_is_elder_self(elder_id));
CREATE POLICY family_config ON sw.habit_corridor FOR ALL TO sw_family
 USING (sw.fn_has_care_scope(elder_id,'location')) WITH CHECK (sw.fn_has_care_scope(elder_id,'location'));

SET LOCAL ROLE sw_owner;
CREATE FUNCTION sw.account_directory(uid bigint)
RETURNS TABLE(user_id bigint,name text,role text,community text,elder_id bigint)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog,sw,pg_temp AS $$
 SELECT u.user_id,u.name,u.role,u.community,e.elder_id FROM sw.app_user u
 LEFT JOIN sw.elder e USING(user_id) WHERE uid IS NULL OR u.user_id=uid ORDER BY u.user_id
$$;
CREATE FUNCTION sw.offline_ids() RETURNS SETOF bigint LANGUAGE sql STABLE SECURITY DEFINER
SET search_path=pg_catalog,sw,pg_temp AS $$
 SELECT elder_id FROM sw.elder_latest_state WHERE last_reported_at < sw.elder_time(elder_id)-interval '2 minutes'
$$;
REVOKE ALL ON FUNCTION sw.account_directory(bigint),sw.offline_ids() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION sw.account_directory(bigint),sw.offline_ids() TO sw_backend;

CREATE FUNCTION sw.validate_scope() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER
SET search_path=pg_catalog,sw,pg_temp AS $$
BEGIN
 IF NOT EXISTS (SELECT FROM sw.app_user WHERE user_id=NEW.user_id AND role='family')
 THEN RAISE check_violation USING MESSAGE='授权对象与范围不符'; END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER check_scope BEFORE INSERT OR UPDATE ON sw.care_access
 FOR EACH ROW EXECUTE FUNCTION sw.validate_scope();

CREATE FUNCTION sw.check_binding_time() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER
SET search_path=pg_catalog,sw,pg_temp AS $$
BEGIN
 PERFORM 1 FROM sw.device_binding WHERE binding_id=NEW.binding_id
   AND tstzrange(bind_time,unbind_time,'[)') @> NEW.recorded_at FOR SHARE;
 IF NOT FOUND THEN RAISE check_violation USING MESSAGE='采样时间不在绑定期内'; END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER check_fix_binding BEFORE INSERT ON sw.location_log FOR EACH ROW EXECUTE FUNCTION sw.check_binding_time();
CREATE TRIGGER check_event_binding BEFORE INSERT ON sw.device_event FOR EACH ROW EXECUTE FUNCTION sw.check_binding_time();
CREATE FUNCTION sw.check_unbind() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER
SET search_path=pg_catalog,sw,pg_temp AS $$
BEGIN
 IF EXISTS(SELECT FROM sw.trip WHERE binding_id=NEW.binding_id AND (ended_at IS NULL OR ended_at>NEW.unbind_time))
 OR EXISTS(SELECT FROM sw.location_log WHERE binding_id=NEW.binding_id AND recorded_at>=NEW.unbind_time)
 OR EXISTS(SELECT FROM sw.device_event WHERE binding_id=NEW.binding_id AND recorded_at>=NEW.unbind_time)
 THEN RAISE exclusion_violation USING MESSAGE='须先结束行程，解绑不得早于末次采样'; END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER guard_binding BEFORE UPDATE OF unbind_time ON sw.device_binding
 FOR EACH ROW WHEN (NEW.unbind_time IS NOT NULL) EXECUTE FUNCTION sw.check_unbind();

-- 保存命中风险区的历史关联，告警归档后仍不可误删；回放重建删除告警时级联清理。
CREATE TABLE sw.alert_zone (
 alert_id bigint REFERENCES sw.alert ON DELETE CASCADE,
 zone_id bigint REFERENCES sw.danger_zone ON DELETE RESTRICT,
 PRIMARY KEY(alert_id,zone_id)
);
CREATE INDEX alert_zone_by_zone ON sw.alert_zone(zone_id);
CREATE FUNCTION sw.remember_zones() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER
SET search_path=pg_catalog,sw,pg_temp AS $$
BEGIN
 INSERT INTO sw.alert_zone SELECT NEW.alert_id,z.zone_id FROM sw.danger_zone z
 WHERE ('forbidden_zone'=ANY(NEW.reason) AND z.is_forbidden AND public.ST_Covers(z.geom,NEW.geom))
 OR ('near_danger'=ANY(NEW.reason) AND public.ST_DWithin(z.geom,NEW.geom,15))
 ON CONFLICT DO NOTHING;
 RETURN NEW;
END $$;
CREATE TRIGGER record_zone AFTER INSERT OR UPDATE OF geom, reason ON sw.alert
 FOR EACH ROW EXECUTE FUNCTION sw.remember_zones();

-- 设备令牌由 API 验证。绑定行共享锁防止写入期间解绑。
CREATE FUNCTION sw.ingest_binding(bid bigint) RETURNS bigint LANGUAGE plpgsql SECURITY DEFINER
SET search_path=pg_catalog,sw,pg_temp AS $$
DECLARE eid bigint;
BEGIN
 SELECT b.elder_id INTO eid FROM sw.device_binding b JOIN sw.device d USING(device_id)
 WHERE b.binding_id=bid AND b.device_id=nullif(current_setting('app.device_id',true),'')::bigint
 AND d.status IN ('online','offline') AND tstzrange(b.bind_time,b.unbind_time,'[)') @> current_timestamp
 FOR SHARE OF b,d;
 IF NOT FOUND THEN RAISE insufficient_privilege; END IF;
 PERFORM set_config('app.binding_id',bid::text,true);
 RETURN eid;
END $$;
CREATE FUNCTION sw.ingest_id() RETURNS bigint LANGUAGE sql STABLE
SET search_path=pg_catalog,sw,pg_temp AS $$
 SELECT nullif(current_setting('app.binding_id',true),'')::bigint
$$;
REVOKE ALL ON FUNCTION sw.ingest_binding(bigint),sw.ingest_id() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION sw.ingest_binding(bigint),sw.ingest_id(),sw.business_time() TO sw_ingest;
GRANT INSERT(binding_id,trip_id,route_name,started_at), SELECT(binding_id,trip_id,started_at,ended_at), UPDATE(ended_at) ON sw.trip TO sw_ingest;
GRANT INSERT(binding_id,trip_id,recorded_at,geom,battery), SELECT(binding_id,trip_id,recorded_at) ON sw.location_log TO sw_ingest;
GRANT INSERT(binding_id,recorded_at,event_type,value) ON sw.device_event TO sw_ingest;
GRANT USAGE ON SEQUENCE sw.device_event_event_id_seq TO sw_ingest;
CREATE POLICY ingest_trip ON sw.trip FOR ALL TO sw_ingest USING(binding_id=sw.ingest_id())
 WITH CHECK(binding_id=sw.ingest_id());
CREATE POLICY ingest_fix ON sw.location_log FOR INSERT TO sw_ingest WITH CHECK(binding_id=sw.ingest_id());
CREATE POLICY ingest_times ON sw.location_log FOR SELECT TO sw_ingest USING(binding_id=sw.ingest_id());
CREATE POLICY ingest_pulse ON sw.device_event FOR INSERT TO sw_ingest
 WITH CHECK(binding_id=sw.ingest_id() AND event_type='heart_rate' AND value BETWEEN 1 AND 300);

CREATE UNIQUE INDEX one_live_trip ON sw.trip(binding_id) WHERE ended_at IS NULL;
CREATE FUNCTION sw.check_trip_time() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER
SET search_path=pg_catalog,sw,pg_temp AS $$
BEGIN
 IF NOT EXISTS(SELECT FROM sw.device_binding WHERE binding_id=NEW.binding_id AND
    tstzrange(bind_time,unbind_time,'[)') @> NEW.started_at AND
    (unbind_time IS NULL OR NEW.ended_at<=unbind_time))
 THEN RAISE check_violation USING MESSAGE='行程不在绑定期内'; END IF;
 RETURN NEW;
END $$;
ALTER FUNCTION sw.check_trip_time() OWNER TO sw_owner;
REVOKE ALL ON FUNCTION sw.check_trip_time() FROM PUBLIC;
CREATE TRIGGER check_trip_window BEFORE INSERT OR UPDATE OF ended_at ON sw.trip FOR EACH ROW EXECUTE FUNCTION sw.check_trip_time();
COMMIT;
