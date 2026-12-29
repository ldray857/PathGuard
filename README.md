# 知归 PathGuard

基于个人时空习惯走廊的老人出行守护课程项目。使用 Vue 3、Leaflet、FastAPI、PostgreSQL 和 PostGIS。四区道路来自 [OpenStreetMap 离线快照](data/hangzhou/README.md)，人员、定位、风险区和任务都是模拟数据。演示账号可以直接切换，仅适用于本机演示。

[无回放库初始化、身份认证与设备接口](后端接口与验证.md) · [作业第 5 步独立 SQL](db/homework_showcase.sql)

## Windows 快速开始

已有依赖时，双击根目录的 `demo.bat`，或在 PowerShell 进入项目根目录执行以下命令。

```powershell
.\demo.ps1 demo
```

等终端显示“知归工作台已就绪”，打开该行给出的地址，检查左上角显示 PostGIS。前端优先使用 3000，遇到 Windows 保留端口或端口被占用时改用 13000，再不可用时由系统选择空闲端口。按 Ctrl+C 退出，等待数据库停止。每次启动会创建独立的临时 PostgreSQL 集群，仅监听本机随机端口。正常退出会删除本次演示数据。需要保留结果时请先截图。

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
| `.\demo.ps1 demo` | 同时启动前后端，完整四人实库演示 |
| `.\demo.ps1 api` | 仅启动带临时库的后端，前端可另开终端运行 `npm.cmd run dev --prefix frontend` |
| `.\demo.ps1 test` | 在一次性库验证 RLS、并发接单、四人回放、走廊、异常注入和地图接口 |
| `.\demo.ps1 bench` | 运行[围栏与索引对照实验](实验结果.md)，最大临时表 500 万行 |
| `.\demo.ps1 e2e` | 使用临时端口和无界面 Chrome 验证界面。需安装本机 Chrome，并在 pathguard 环境执行 `python -m pip install playwright` |

## 核心依赖

- **前端**（[frontend/package.json](frontend/package.json)）：Vue 3、Pinia、Tailwind CSS、Leaflet + `leaflet-polylinedecorator`、`reka-ui`、`@vueuse/core`、`echarts` + `vue-echarts`、`vue-sonner`、`motion-v`、`@yisrime/liquid-glass-vue`、`lucide-vue-next`。
- **后端与数据库**（[backend/requirements.txt](backend/requirements.txt)）：FastAPI、Uvicorn、Psycopg 3、PostgreSQL 16+、PostGIS、`btree_gist`（可选 `pgRouting`）。

## 演示顺序

1. 默认家属 201 点击“全部运行”，四位老人独立推进。切换姓名只切视角，底部时间轴仅控制当前老人，已结束行程需单独重播。
2. 选择陈奶奶，日常路线从长征桥前往江墅铁路遗址公园。载入“偏离后停留”，查看一级偏离与二级滞留。
3. 选择李爷爷的“走错路”，依次点击“一级偏离”和“偏离终点”。在走廊对比卡片与地图点弹窗核对个人圆内外状态。陈奶奶、周奶奶和吴爷爷也可以分别载入日常、走错路、偏离后停留、沿路徘徊。选择“沿路徘徊”后可跳到“疑似徘徊”检查二级告警。
4. 通过异常模拟触发 SOS，查看告警时间线记录的派单方式。切换到同区受邀网格员，接单后查看最新位置、最近步道与可用的绿色路网参考段。家属确认平安后，接单人失去定位和指引权限。
5. 家属在行程页审核历史样本。管理员可在管理页绘制警示区或禁入区，网格员在值班页更新位置。重置、跳转和切换场景会重建当前老人的回放、告警与任务，保留已经编辑的配置。

| 账号 | 身份与范围 |
|---|---|
| 102–105 | 四区老人，查看本人位置、管理授权、上报事件 |
| 201 | 家属，按每位老人的授权访问位置、行程、告警与协助 |
| 311–313、321–323、331–333、341–343 | 拱墅、上城、西湖、滨江各三名网格员 |
| 401 | 医生，查看获授权的健康记录 |
| 501 | 管理员，维护公共风险区和设备 |

路网按共享顶点构建双向图，范围限于四个样例附近。派单先在同区在岗人员中用 KNN 初选，再比较最短路网长度及两端接驳直线距离。无可用路网或任一候选人无法匹配时，整组改按直线距离排序。绿色线只画道路节点之间的路径。未核实实际通行条件，不可用作真实救援导航。设置 `$env:PATHGUARD_ROUTING='0'` 可关闭路网，设置为 `'1'` 可在测试时强制检查四区路径。

## 其他运行方式

- macOS 使用 `./demo.command demo` 启动临时实库后端，再在 frontend 目录执行 `npm run dev`。无参数运行实库测试，传入 `bench` 运行对照实验。脚本沿用原有 Postgres.app 路径。
- Mock 模式不需要数据库。在独立环境进入 backend 目录，设置 `$env:DATA_MODE='mock'` 后运行 `python -m uvicorn app.main:app --host 127.0.0.1 --port 8000`，另开终端启动前端。Mock 使用拱墅区路网单人行程，另有四区离线预览。
- 在 backend 目录执行 `python -m pytest -q`、`ruff check .` 和 `mypy app`，在 frontend 目录执行 `npm run build`。常规测试默认跳过需要临时库的用例。
- 地图底图瓦片依赖网络。前端“多人轨迹”使用离线数据预览，不会写入告警或触发派单。实库演示请保持单个后端进程。

**请勿在已有业务库执行初始化脚本。** `db/schema.sql` 涉及集群角色，`db/seed_and_verify.sql` 会插入公共账号。新版实库需要新增的走廊字段、视图和函数，已有持久库尚无增量迁移脚本。

项目资料包括[项目方案](项目方案.md)、[版本与技术栈](版本与技术栈.md)、[实验结果](实验结果.md)与[更新记录](CHANGELOG.md)。
