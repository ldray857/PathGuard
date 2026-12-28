# 知归 PathGuard

基于个人时空习惯走廊的老年人防走失智能守护系统（杭州小河直街模拟演示，人员与轨迹均为模拟数据）。

## 技术栈

- **前端**：Vue 3 + TypeScript + Pinia + Tailwind CSS + Leaflet + Vite（`EPSG:3857` 底图 / `EPSG:4326` GeoJSON）
- **后端**：Python 3.12 + FastAPI + Uvicorn + psycopg 3 + pyproj + shapely（REST + SSE）
- **数据库**：PostgreSQL 15+ / PostGIS 3.x（库内 `EPSG:4549`，RLS 权限隔离；默认 `mock` 模式无需数据库即可运行）

## 目录结构

```text
PathGuard/
├── db/                 # PostgreSQL + PostGIS 建表、视图、触发器、RLS 与验证脚本
├── backend/            # FastAPI 后端（支持 mock / postgres 双模式）
├── frontend/           # Vue 3 + Leaflet 前端
├── .env.example        # 环境变量模板
├── 知归_项目方案.md     # 完整设计与规则文档
├── 技术栈.md
└── 相关配置.md
```

## 快速开始

### 1. 环境配置

```powershell
Copy-Item .env.example .env
```

默认 `DATA_MODE=mock`，无需安装 PostgreSQL 即可直接启动演示。

### 2. 启动后端（端口 8000）

```powershell
conda create -n pathguard python=3.12 -y
conda activate pathguard
cd backend
pip install -r requirements.txt
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

接口文档：`http://127.0.0.1:8000/docs`

### 3. 启动前端（端口 3000）

```powershell
cd frontend
npm install
npm run dev
```

浏览器访问：`http://127.0.0.1:3000`

## 演示账号

顶部栏支持一键切换，用于验证不同角色的行级安全（RLS）隔离：

| ID | 名称 | 角色 |
|---|---|---|
| `101` | 王奶奶 | 老人（授权管理、SOS、确认平安） |
| `201` | 王女士 | 家属（实时位置、轨迹、告警、确认平安） |
| `301` / `302` | 网格员甲 / 乙 | 候选值班网格员（接单前无位置，支持并发抢单演示） |
| `303` | 网格员丙 | 非候选网格员（不可见任务与位置） |
| `401` | 陈医生 | 社区医生（仅心率/跌倒记录，无坐标） |
| `501` | 系统管理员 | 管理员（仅公共图层与设备，无个人轨迹） |

## 切换 PostgreSQL + PostGIS

安装数据库并依次执行 `db/schema.sql` 与 `db/seed_and_verify.sql` 后（见 [相关配置.md](相关配置.md)），修改 `.env` 并重启后端：

```env
DATA_MODE=postgres
DATABASE_URL=postgresql://sw_backend:pathguard_123@127.0.0.1:5432/PathGuard
```

## 检查与测试

```powershell
# 后端
cd backend
ruff check .
mypy app
pytest -v

# 前端
cd frontend
npm run build
```

## 文档

- [知归_项目方案.md](知归_项目方案.md)
- [技术栈.md](技术栈.md)
- [相关配置.md](相关配置.md)
