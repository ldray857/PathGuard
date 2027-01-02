# 知归 PathGuard

基于个人时空习惯走廊的老人出行守护课程项目。使用 Vue 3、Leaflet、FastAPI、PostgreSQL 和 PostGIS。四区道路与四城区 104 家医院来自 [OpenStreetMap 离线快照](data/hangzhou/README.md)，人员、定位、风险区和任务都是模拟数据。演示账号仅适用于本机演示；非回放正式库启用独立凭据登录与设备上报。

**[作业报告](docs/作业报告.md) · [空间扩展 E/R 图](docs/空间扩展ER图.md) · [实验结果](docs/实验结果.md) · [验证记录](docs/验证记录.md) · [答辩提纲](docs/答辩提纲.md)**

[数据库与表结构](docs/数据库与表结构.md) · [后端与接口设计](docs/后端与接口设计.md) · [前端结构设计](docs/前端结构设计.md) · [作业第 5 步独立 SQL](db/homework_showcase.sql)

## Windows 快速开始

已有依赖时，双击根目录的 `demo.bat`，或在 PowerShell 进入项目根目录执行以下命令。

```powershell
.\demo.ps1 demo
```

等终端显示“知归工作台已就绪”，打开该行给出的地址，检查工作台右下角显示 PostGIS。前端优先使用 3000，遇到 Windows 保留端口或端口被占用时改用 13000，再不可用时由系统选择空闲端口。按 Ctrl+C 退出，等待数据库停止。每次启动会创建独立的临时 PostgreSQL 集群，仅监听本机随机端口。正常退出会删除本次演示数据。需要保留结果时请先截图。

首次部署需要 Python 3.12、Node.js、npm、含 PostGIS 和 btree_gist 的 PostgreSQL 16 或以上版本。确认 PostgreSQL 的 bin 目录在 PATH 中。有 pgRouting 时自动启用四区路网派单。使用独立的 Python 环境安装依赖。

```powershell
# 已有 pathguard 环境时跳过创建
conda create -n pathguard python=3.12 -y
conda activate pathguard
python -m pip install -r backend/requirements.txt
npm.cmd ci --prefix frontend
```

启动器优先采用 `PATHGUARD_PYTHON`，其次为已激活的 pathguard 环境或本机的 `D:\Anaconda\envs\pathguard\python.exe`，最后才用 PATH 中的 Python。可用 `PATHGUARD_PGBIN` 指定 PostgreSQL 的 bin 目录。后端默认 8000，可用 `$env:PATHGUARD_PORT='18000'` 调整。完整演示模式下，后端端口不可用时也会自动换端口，前端代理同步更新。

| 命令 | 用途 |
|---|---|
| `.\demo.ps1 demo` | 同时启动前后端，完整四区实库演示 |
| `.\demo.ps1 api` | 仅启动带临时库的后端，前端可另开终端运行 `npm.cmd run dev --prefix frontend` |
| `.\demo.ps1 test` | 在一次性库验证作业 SQL、正式设备写入、RLS、并发接单、四区回放、104 家研究区内医院与 28 名路网巡逻网格员 |
| `.\demo.ps1 bench` | 运行[围栏与索引对照实验](docs/实验结果.md)，最大临时表 500 万行 |
| `.\demo.ps1 e2e` | 使用临时端口和无界面 Chrome 验证界面。需安装本机 Chrome，并在 pathguard 环境执行 `python -m pip install playwright` |

## 核心依赖

- **前端**（[frontend/package.json](frontend/package.json)）：Vue 3、Pinia、Tailwind CSS、Leaflet + `leaflet-polylinedecorator`、`reka-ui`、`@vueuse/core`、`echarts` + `vue-echarts`、`vue-sonner`、`lucide-vue-next`。
- **后端与数据库**（[backend/requirements.txt](backend/requirements.txt)）：FastAPI、Uvicorn、Psycopg 3、PostgreSQL 16+、PostGIS、`btree_gist`（可选 `pgRouting`）。

## 演示顺序

1. 默认登录 `202`（陈奶奶家属，与其余三户家属严格行级隔离）。展开左下角可拖动「演示」面板，在「手动模式」可切换陈奶奶的 4 种场景（日常出行、走错路、偏离后停留、沿路徘徊），或切至「自动模式」体验多场景自动演示。
2. 通过右上角账号切换器切换到其余三户家属（`203`–`205`）核对四户行级隔离，或切至管理员（`501`）查看四位老人并发总览、104 家研究区内医院 POI（缩放 ≥ 13 级显示）与 28 名陆地路网巡逻网格员。
3. 在「走错路」「偏离后停留」「沿路徘徊」场景下使用快捷跳转点验证一级偏离、二级滞留与二级徘徊告警，并在右侧面板打开「围栏对比」核对习惯走廊与个人固定圆差异。
4. 触发「普通求助」验证网格员赶往并护送回家流程；触发「SOS 送医」验证三级告警、自动派单与打车送往最近综合/中医院流程；点击「确认平安」收回临时位置共享并结束任务。
5. 家属可在右栏「行程与走廊」审核历史样本并管理时段走廊；老人（`102`–`105`）可管理对外授权与自动协助开关；管理员可在「空间绘制」「设备绑定」「账号管理」维护风险区、步道、绑定区间与账号。正式无回放模式登录网格员账号（`311`–`347`）可进入专属执勤工作台接单、查看指引并提交现场反馈。

| 账号 | 身份与范围 |
|---|---|
| `102`–`105` | 四区老人（陈奶奶、李爷爷、周奶奶、吴爷爷），查看本人位置、管理授权、上报事件 |
| `202`–`205` | 四户独立家属，按各自老人的 `care_access` 授权访问位置、行程、健康、告警与协助（严格隔离） |
| `311`–`317`、`321`–`327`、`331`–`337`、`341`–`347` | 四区各 7 名（共 28 名）陆地路网巡逻网格员，演示账号菜单默认隐藏（`switchable: false`），正式模式可凭据登录执勤 |
| `501` | 系统管理员，维护账号、设备、绑定区间、风险区与步道，无个人轨迹权限 |

路网按共享顶点构建双向图，范围限于四个样例附近。派单先在同区在岗人员中用 KNN 初选，再比较最短路网长度及两端接驳直线距离。无可用路网或任一候选人无法匹配时，整组改按直线距离排序。未核实实际通行条件，不可用作真实救援导航。设置 `$env:PATHGUARD_ROUTING='0'` 可关闭路网，设置为 `'1'` 可在测试时强制检查四区路径。

## 其他运行方式

- macOS 使用 `./demo.command demo` 启动临时实库后端，再在 `frontend` 目录执行 `npm run dev`。无参数运行实库测试（含作业 SQL、正式设备写入、RLS、回放与巡逻断言），传入 `bench` 运行对照实验。使用 `./demo.command browser` 运行 Chrome 回归（需 Playwright 和 Chrome），设置 `PATHGUARD_SCREENSHOT_DIR` 为绝对路径可保存截图。可用 `PATHGUARD_PYBIN`、`PATHGUARD_PGBIN` 指定 Python 和 PostgreSQL 的 bin 目录，默认先查找本机 Anaconda pathguard 和 Postgres.app 18。浏览器测试默认端口 18081、13001，可分别通过 `PATHGUARD_PORT`、`PATHGUARD_WEB_PORT` 覆盖。
- Mock 模式不需要数据库。在独立环境进入 `backend` 目录，设置 `DATA_MODE=mock` 后运行 `python -m uvicorn app.main:app --host 127.0.0.1 --port 8000`，另开终端启动前端。Mock 加载拱墅区老人 2、家属 202、7 名网格员与管理员 501。
- 在 `backend` 目录执行 `python -m pytest -q`、`ruff check .` 和 `mypy app`，在 `frontend` 目录执行 `npm run build`。常规测试默认跳过需要临时库的用例。
- 在线地图瓦片依赖网络，默认使用本地多尺度 OSM 矢量底图（`local_light`），在线瓦片失败时也会自动回退。实库演示请保持单个后端进程。

**请勿在已有业务库执行初始化脚本。** `db/schema.sql` 涉及集群角色，`db/seed_and_verify.sql` 会插入公共账号。已有持久库需单独编写增量迁移脚本。

另见[项目方案](项目方案.md)、[版本与技术栈](版本与技术栈.md)和[更新日志](logs/2027-01-02.md)。
