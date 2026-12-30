# 杭州四区公开参考图层

本目录的数据来自 [© OpenStreetMap contributors](https://www.openstreetmap.org/copyright)，经 [Overpass API](https://overpass-api.de/api/interpreter) 提取。归档中的衍生数据库按 [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/) 提供。再发布时保留署名、许可和衍生数据说明。边界来自 OSM 社区维护的区级关系，仅用于课程分析。

## 复现本次入库

[features.csv.gz](features.csv.gz) 是可离线导入的 UTF-8 gzip CSV，无表头。字段依次为 layer、district、osm_type、osm_id、name、category、tags（选取的原始标签）、snapshot_at（UTC）、geom（EPSG:4549 十六进制 EWKB）。边界、道路与 POI 快照为 2026-12-28 20:36:08 UTC，水体快照为 2026-12-29 02:07:04 UTC。

项目根目录的 `./demo.command demo` 会装入临时演示库。若在另一台机器创建持久分析库，安装 PostGIS 并在项目根目录执行以下命令。Mac 版 Postgres.app 的工具通常位于 `/Applications/Postgres.app/Contents/Versions/18/bin`。

```bash
conda activate pathguard
createdb pathguard_geo  # 仅首次创建
python db/hangzhou.py --dsn 'dbname=pathguard_geo'
psql -X -d pathguard_geo -v ON_ERROR_STOP=1 -f db/check_hangzhou.sql
```

**重复导入会在一个事务中清空并重载 hangzhou_osm 下的五张同名表**，不要在这些表内保存人工编辑结果。普通导入不要求创建应用角色。独立演示库通过 `--demo` 给 sw_backend 授予只读权限。

## 范围与口径

先取得区级行政关系，再用覆盖四区的外接矩形提取候选对象。按经度、纬度顺序把 WGS84 坐标投影到 EPSG:4549，拼接多面外环并扣除内环。对闭合但自接触的线环进行有效性修复，仅保留面。按各区裁剪并建立 GiST 索引。

| 表 | 对象 | 使用注意 |
|---|---|---|
| boundary | 行政区 MultiPolygon | 滨江 3221179、拱墅 4591384、上城 4591409、西湖 4591410 |
| road | 道路与步道 MultiLineString | 包括机动车道，剔除在建、规划、电梯、站台及服务区。未构建拓扑，不能直接作为步行导航网络 |
| water | 水域 MultiPolygon | 包括河面、湖泊、池塘等。跨区裁剪会产生人工切边，计算岸线前应合并相邻水面 |
| waterway | 河道等线状水系 MultiLineString | 中心线距离与到岸距离含义不同 |
| poi | 兴趣点 Point | 节点使用原坐标，线面使用代表点。覆盖生活服务、商业、医疗、旅游、休闲、公交等。站台和停靠点可分别计数，不代表唯一场所数 |

跨区线面每区一条记录，区内多段保存在同一对象。按 `(osm_type,osm_id)` 统计各层去重来源数。POI 按代表点归区，恰在边界上时仅收录一次。道路和水域仅用于参考，不据此认定无护栏岸段、实际危险或步行通行权。

## 更新原始数据

需要更新时才执行，重建需 Shapely 2.1+。在仓库根目录逐个请求四份查询。如公共服务超时，请稍后重试。先核验输出再执行入库。重新获取的地图可能与本次快照不同。

```bash
raw_dir=$(mktemp -d)
for layer in boundary water road poi; do
  curl -fSL --compressed -A 'PathGuard/1.0 (https://github.com/ldray857/PathGuard)' \
    --data-urlencode "data@data/hangzhou/$layer.overpass" \
    https://overpass-api.de/api/interpreter -o "$raw_dir/pg_hz_$layer.json" || break
  sleep 3
done
python db/hangzhou.py --prepare "$raw_dir"
```

## 杭州医院离线数据集

[hospitals.json](hospitals.json) 与 [hospitals.csv](hospitals.csv) 是面向演示和急救选点整理的杭州医院离线数据集（UTF-8，共 230 条真实 OSM 记录，全部来自 OpenStreetMap Overpass API 并与 `features.csv.gz` 合并去重，按 ODbL 1.0 署名使用）。

- 覆盖范围：`lon 119.8–120.5`、`lat 29.95–30.5` 内落在杭州市各区行政边界内的医院。四核心区共 104 家（拱墅区 36、上城区 34、西湖区 27、滨江区 7），其余城区共 126 家（萧山区 62、临平区 23、余杭区 17、富阳区 16、钱塘区 8）；已剔除边界外的绍兴/海宁等地条目。
- 清洗口径：查询 `amenity=hospital` 与 `healthcare=hospital`（node/way/relation center）；过滤宠物/动物医院、药店、血液中心、疾控/公共卫生中心、医学科学院、在建院区、门栋子建筑及无名点位；按 `(osm_type, osm_id)`、同院区别名/归一化名称及近距离重复项去重，保留地址或官方全称更完整的记录。
- 字段结构：JSON 为数组对象，CSV 表头为 `id,osm_type,osm_id,name,district,address,category,kind,lon,lat,source`。坐标为 WGS84（EPSG:4326），`kind` 分为综合医院（52）、专科医院（55）、社区卫生服务中心（43）、中医院（17）、妇幼保健（10）、医院（53）。其中 32 条附带 OSM 原始地址标签。
- 复现与校验：

```bash
python db/fetch_hospitals.py           # 在线拉取 Overpass 并与 features.csv.gz 合并去重
python db/fetch_hospitals.py --offline # 仅使用本地 features.csv.gz 离线生成
python db/fetch_hospitals.py --check   # 校验 JSON/CSV 一致性、坐标范围与去重规则
```
