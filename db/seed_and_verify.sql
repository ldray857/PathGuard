-- 新建演示库的公共角色。四区的人员、设备、授权和行程由 import_walks.py 一起导入。
BEGIN;
SET LOCAL ROLE sw_owner;
INSERT INTO sw.app_user (user_id,name,role,community) VALUES
 (202,'陈奶奶家属','family','拱墅区'),
 (203,'李爷爷家属','family','上城区'),
 (204,'周奶奶家属','family','西湖区'),
 (205,'吴爷爷家属','family','滨江区'),
 (501,'系统管理员','admin','杭州');
COMMIT;
