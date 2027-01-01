#!/bin/bash
# 在当前用户独享的临时目录建库，不连接本机原有数据库。
set -euo pipefail
cd "$(dirname "$0")/backend"
export PATH="${PATHGUARD_PYBIN:-/opt/anaconda3/envs/pathguard/bin}:${PATHGUARD_PGBIN:-/Applications/Postgres.app/Contents/Versions/18/bin}:$PATH"
export PGUSER=postgres PGDATABASE=PathGuard PGPORT=5432
unset PGSERVICE PGHOSTADDR PGOPTIONS
root=$(mktemp -d /private/tmp/pathguard.XXXXXXXX)
export PGHOST="$root" PGDATA="$root/data"
initdb -U postgres --locale=C -E UTF8 -A trust >/dev/null
pg_ctl -l "$root/log" -o "-k $root -h ''" start
cleanup() {
  for pid in "${web_pid:-}" "${api_pid:-}"; do
    if [[ -n "$pid" ]]; then kill "$pid" 2>/dev/null || true; wait "$pid" || true; fi
  done
  pg_ctl -m fast stop && python -c 'import shutil,sys; shutil.rmtree(sys.argv[1])' "$root"
}
trap cleanup EXIT
createdb PathGuard
psql -Xq -v ON_ERROR_STOP=1 -f ../db/schema.sql -f ../db/seed_and_verify.sql >/dev/null
if [[ ${1:-test} == test ]]; then
  psql -Xq -v ON_ERROR_STOP=1 -f ../db/homework_showcase.sql
  createdb -T PathGuard LiveCheck
  DATABASE_URL="postgresql://sw_backend@/LiveCheck?host=$root" DATA_MODE=postgres DEMO_REPLAY=false PATHGUARD_LIVE_TEST=1 python -m pytest -q tests/test_live.py::test_device_and_management
fi
psql -Xq -v ON_ERROR_STOP=1 -f ../db/demo_replay.sql
python ../db/hangzhou.py --dsn "dbname=$PGDATABASE" --demo
export DATABASE_URL="postgresql://sw_backend@/PathGuard?host=$root"
install_walks() {
  psql -Xq -v ON_ERROR_STOP=1 -f ../db/demo_walks.sql
  python ../db/import_walks.py
}
if [[ ${1:-test} == bench ]]; then
  install_walks
  python ../db/benchmark.py
elif [[ ${1:-test} == browser ]]; then
  install_walks
  psql -Xq -v ON_ERROR_STOP=1 -c 'SELECT sw.demo_replay(-1,true)' >/dev/null
  api_port=${PATHGUARD_PORT:-18081}
  web_port=${PATHGUARD_WEB_PORT:-13001}
  DEMO_REPLAY=true DATA_MODE=postgres python -m uvicorn app.main:app --host 127.0.0.1 --port "$api_port" >"$root/api.log" 2>&1 &
  api_pid=$!
  (cd ../frontend && PATHGUARD_API="http://127.0.0.1:$api_port" exec node node_modules/vite/bin/vite.js --host 127.0.0.1 --port "$web_port" --strictPort) >"$root/web.log" 2>&1 &
  web_pid=$!
  for i in {1..100}; do
    if curl -s -o /dev/null "http://127.0.0.1:$api_port/" && curl -fs -o /dev/null "http://127.0.0.1:$web_port/"; then break; fi
    sleep .2
  done
  if ! kill -0 "$api_pid" "$web_pid"; then cat "$root/api.log" "$root/web.log"; exit 1; fi
  python ../db/check_browser.py "$web_port"
elif [[ ${1:-test} == demo ]]; then
  install_walks
  psql -Xq -v ON_ERROR_STOP=1 -c 'SELECT sw.demo_replay(-1,true)' >/dev/null
  DEMO_REPLAY=true DATA_MODE=postgres python -m uvicorn app.main:app --host 127.0.0.1 --port "${PATHGUARD_PORT:-8000}"
else
  install_walks
  psql -Xq -v ON_ERROR_STOP=1 -f ../db/course_queries.sql
  PATHGUARD_TEST_DATABASE_URL="$DATABASE_URL" DATA_MODE=mock python -m pytest -q tests/test_postgres_integration.py
  DEMO_REPLAY=true DATA_MODE=postgres python -m pytest -q tests/test_replay.py::test_demo_replay
fi
