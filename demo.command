#!/bin/bash
# 在当前用户独享的临时目录建库，不连接本机原有数据库。
set -euo pipefail
cd "$(dirname "$0")/backend"
export PATH="/opt/anaconda3/envs/pathguard/bin:/Applications/Postgres.app/Contents/Versions/18/bin:$PATH"
export PGUSER=postgres PGDATABASE=PathGuard PGPORT=5432
unset PGSERVICE PGHOSTADDR PGOPTIONS
root=$(mktemp -d /private/tmp/pathguard.XXXXXXXX)
export PGHOST="$root" PGDATA="$root/data"
initdb -U postgres --locale=C -E UTF8 -A trust >/dev/null
pg_ctl -l "$root/log" -o "-k $root -h ''" start
cleanup() {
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
elif [[ ${1:-test} == demo ]]; then
  install_walks
  psql -Xq -v ON_ERROR_STOP=1 -c 'SELECT sw.demo_replay(-1,true)' >/dev/null
  DEMO_REPLAY=true DATA_MODE=postgres python -m uvicorn app.main:app --host 127.0.0.1 --port "${PATHGUARD_PORT:-8000}"
else
  install_walks
  PATHGUARD_TEST_DATABASE_URL="$DATABASE_URL" DATA_MODE=mock python -m pytest -q tests/test_postgres_integration.py
  DEMO_REPLAY=true DATA_MODE=postgres python -m pytest -q tests/test_replay.py::test_demo_replay
fi
