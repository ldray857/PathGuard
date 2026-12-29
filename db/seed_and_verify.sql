-- 新建演示库的公共角色。四区的人员、设备、授权和行程由 import_walks.py 一起导入。
BEGIN;
SET LOCAL ROLE sw_owner;
INSERT INTO sw.app_user (user_id,name,role,community) VALUES
 (201,'家属','family','杭州'),
 (401,'陈医生','doctor','杭州'),
 (501,'系统管理员','admin','杭州');
COMMIT;
