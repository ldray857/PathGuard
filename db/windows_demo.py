"""在 Windows 的独立临时 PostgreSQL 集群内运行演示、测试或对照实验。"""

import asyncio
import errno
import os
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from contextlib import closing, suppress
from http.client import HTTPConnection, HTTPException
from pathlib import Path

import psycopg
from psycopg import sql

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"


def free_port(*preferred: int) -> int:
    """实测本机绑定权限，跳过被占用或被 Windows 保留的端口。"""
    for port in preferred:
        if port <= 0 or port > 65535:
            continue
        with socket.socket() as sock:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            try:
                sock.bind(("127.0.0.1", port))
            except OSError as exc:
                if getattr(exc, "winerror", None) not in (10013, 10048) and exc.errno not in (
                    errno.EACCES,
                    errno.EADDRINUSE,
                ):
                    raise
                continue
            return port
    with socket.socket() as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def run(*args: str | Path, **env: str) -> None:
    """继承当前集群的连接参数，子命令失败即停止。"""
    subprocess.run(args, cwd=BACKEND, env={**os.environ, **env}, check=True)


def install(*files: str) -> None:
    """按 UTF-8 读取 psql 消息，避免中文 NOTICE 被控制台当作 GBK。"""
    for file in files:
        result = subprocess.run(
            ["psql", "-Xq", "-v", "ON_ERROR_STOP=1", "-o", "NUL", "-f", str(ROOT / "db" / file)],
            cwd=BACKEND,
            stderr=subprocess.PIPE,
            encoding="utf-8",
            errors="replace",
        )
        if result.stderr:
            print(result.stderr, file=sys.stderr, end="")
        result.check_returncode()


def web_ready(port: int) -> bool:
    """从工作台端口检查页面和经过 Vite 代理的后端。"""
    try:
        for path in ("/", "/api/health"):
            with closing(HTTPConnection("127.0.0.1", port, timeout=1)) as conn:
                conn.request("GET", path)
                response = conn.getresponse()
                body = response.read()
                if response.status != 200 or body is None:
                    return False
    except (OSError, HTTPException):
        return False
    return True


def serve(mode: str) -> None:
    """在同一终端管理 API 与可选的 Vite 进程。"""
    import uvicorn

    sys.path.insert(0, str(BACKEND))
    port = 0 if mode == "e2e" else int(os.getenv("PATHGUARD_PORT", "8000"))
    if mode != "api":
        selected = free_port(port)
        if port and selected != port:
            print(f"后端端口 {port} 不可用，自动改用 {selected}。")
        port = selected
    os.environ.update(DATA_MODE="postgres", DEMO_REPLAY="true", PATHGUARD_API=f"http://127.0.0.1:{port}")
    server = uvicorn.Server(uvicorn.Config("app.main:app", host="127.0.0.1", port=port))

    async def run_server() -> None:
        if mode == "api":
            await server.serve()
            return
        vite = None
        task = asyncio.create_task(server.serve())
        try:
            while not server.started and not task.done():
                await asyncio.sleep(0.05)
            if not server.started:
                return
            web_port = free_port() if mode == "e2e" else free_port(3000, 13000)
            if mode == "demo" and web_port != 3000:
                print(f"前端端口 3000 不可用，自动改用 {web_port}。")
            vite = subprocess.Popen(
                [
                    "node",
                    "node_modules/vite/bin/vite.js",
                    "--strictPort",
                    "--port",
                    str(web_port),
                    "--logLevel",
                    "warn",
                ],
                cwd=ROOT / "frontend",
            )
            for _ in range(60):
                if server.should_exit or task.done():
                    return
                if vite.poll() is not None:
                    raise SystemExit("前端启动失败，请检查上方的 Vite 报错。")
                if await asyncio.to_thread(web_ready, web_port):
                    break
                await asyncio.sleep(0.25)
            else:
                raise SystemExit("工作台或后端代理未就绪，请检查上方的启动日志。")
            print(f"\n知归工作台已就绪，请打开 http://127.0.0.1:{web_port}/  （按 Ctrl+C 退出）\n", flush=True)
            if mode == "e2e":
                await asyncio.to_thread(run, sys.executable, str(ROOT / "db" / "check_browser.py"), str(web_port))
                server.should_exit = True
            while not task.done():
                if not server.should_exit and vite.poll() is not None:
                    raise SystemExit("前端已退出，正在停止演示。")
                await asyncio.sleep(0.25)
        finally:
            server.should_exit = True
            if vite:
                vite.terminate()
                try:
                    vite.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    vite.kill()
                    vite.wait()
            await task

    asyncio.run(run_server(), loop_factory=asyncio.SelectorEventLoop)
    if not server.started:
        raise SystemExit(1)


def prepare(mode: str) -> None:
    """安装一次性数据，只给服务进程使用普通业务角色。"""
    run("createdb", "PathGuard")
    os.environ["PGDATABASE"] = "PathGuard"
    install("schema.sql", "seed_and_verify.sql")
    password = secrets.token_hex(24)
    with psycopg.connect("") as conn:
        conn.execute(sql.SQL("ALTER ROLE sw_backend PASSWORD {}").format(sql.Literal(password)))
    url = f"postgresql://sw_backend:{password}@127.0.0.1:{os.environ['PGPORT']}/PathGuard"
    if mode == "test":
        install("homework_showcase.sql")
        run("createdb","-T","PathGuard","LiveCheck")
        run(sys.executable,"-m","pytest","-q","tests/test_live.py::test_device_and_management",
            DATA_MODE="postgres", DEMO_REPLAY="false", PATHGUARD_LIVE_TEST="1",
            DATABASE_URL=url.removesuffix("PathGuard")+"LiveCheck")
    install("demo_replay.sql")
    run(sys.executable, str(ROOT / "db" / "hangzhou.py"), "--dsn", "dbname=PathGuard", "--demo")
    install("demo_walks.sql")
    run(sys.executable, str(ROOT / "db" / "import_walks.py"))
    if mode == "test":
        install("course_queries.sql")
        run(
            sys.executable,
            "-m",
            "pytest",
            "-q",
            "tests/test_postgres_integration.py",
            DATA_MODE="mock",
            PATHGUARD_TEST_DATABASE_URL=url,
        )

    if mode == "bench":
        run(sys.executable, str(ROOT / "db" / "benchmark.py"))
        return
    with psycopg.connect("") as conn:
        conn.execute("SELECT sw.demo_replay(-1,true)")
        enabled = conn.execute("SELECT to_regclass('sw.route_edge') IS NOT NULL").fetchone()
        if os.getenv("PATHGUARD_ROUTING") == "1" and not (enabled and enabled[0]):
            raise RuntimeError("要求启用路网，但当前 PostgreSQL 未安装 pgRouting")
        os.environ["PATHGUARD_ROUTING"] = "1" if enabled and enabled[0] else "0"
    os.environ.update(
        DATABASE_URL=url, DATA_MODE="postgres", DEMO_REPLAY="true", PGUSER="sw_backend", PGPASSWORD=password
    )
    if mode == "test":
        run(sys.executable, "-m", "pytest", "-q", "tests/test_replay.py::test_demo_replay")
    else:
        serve(mode)


def main(mode: str) -> None:
    """仅监听回环地址，停库成功后才清理本次创建的目录。"""
    pg_bin = os.getenv("PATHGUARD_PGBIN") or str(Path(shutil.which("psql") or "psql").resolve().parent)
    if not (Path(pg_bin) / "initdb.exe").is_file():
        raise SystemExit("请设置 PATHGUARD_PGBIN 为 PostgreSQL 的 bin 目录")
    for key in list(os.environ):
        if key.startswith("PG") or key in {"PROJ_LIB", "PROJ_DATA", "GDAL_DATA"}:
            del os.environ[key]
    port = str(free_port())
    os.environ.update(
        PATH=pg_bin + os.pathsep + os.environ["PATH"],
        PGHOST="127.0.0.1",
        PGPORT=port,
        PGUSER="postgres",
        PGDATABASE="postgres",
        PGCLIENTENCODING="UTF8",
        PGPASSWORD=secrets.token_hex(24),
        PYTHONUTF8="1",
    )
    root = Path(tempfile.mkdtemp(prefix="pathguard-"))
    data = root / "data"
    pw = root / "initpw"
    pw.write_text(os.environ["PGPASSWORD"], encoding="ascii")
    try:
        run("initdb", "-D", data, "-U", "postgres", "-E", "UTF8", "--locale=C", "-A", "scram-sha-256", "--pwfile", pw)
        pw.unlink(missing_ok=True)
        run("pg_ctl", "-D", data, "-l", root / "server.log", "-o", f"-h 127.0.0.1 -p {port}", "-w", "start")
        prepare(mode)
    finally:
        pw.unlink(missing_ok=True)
        stopped = True
        if (data / "postmaster.pid").exists():
            res = subprocess.run(["pg_ctl", "-D", data, "-m", "fast", "-w", "stop"], cwd=BACKEND, check=False)
            if res.returncode != 0 and (data / "postmaster.pid").exists():
                res = subprocess.run(
                    ["pg_ctl", "-D", data, "-m", "immediate", "-w", "stop"], cwd=BACKEND, check=False
                )
            if res.returncode != 0 and (data / "postmaster.pid").exists():
                stopped = False
                print(f"警告：临时 PostgreSQL 停止失败，保留目录以便排查：{root}", file=sys.stderr)
        if stopped:
            for attempt in range(4):
                try:
                    shutil.rmtree(root)
                    break
                except PermissionError:
                    if attempt == 3:
                        print(f"警告：临时目录被占用，未能完全清理：{root}", file=sys.stderr)
                    else:
                        time.sleep(0.25)


if __name__ == "__main__":
    with suppress(KeyboardInterrupt):
        main(sys.argv[1])
