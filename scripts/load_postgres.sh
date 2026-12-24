#!/usr/bin/env bash
# Load BIRD's databases into PostgreSQL 14 or newer, and create the read-only login.
# Running it again changes nothing.
#
#   bash scripts/load_postgres.sh data/BIRD_dev.sql "host=127.0.0.1 user=postgres password=..."
#
# The login must be a superuser. The database is called BIRD, unless a third argument names it.
set -euo pipefail

dump=$1
admin=$2
name=${3:-BIRD}
reader=$(dirname "$0")/../sql/reader.sql

sql() { psql --no-psqlrc --quiet --set ON_ERROR_STOP=1 "$@"; }
count_tables() {
  sql -At -d "$admin dbname=$name" -c "SELECT count(*) FROM information_schema.tables WHERE table_schema = 'public'"
}

# The dump names xiaolongli as the owner of its tables, so that role has to exist. It can't log in.
sql -d "$admin dbname=postgres" --set name="$name" <<'SQL'
SELECT 'CREATE ROLE xiaolongli NOLOGIN'
WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'xiaolongli') \gexec
-- C.UTF-8 sorts text the same way on Linux and in Docker. Windows doesn't have it, so there the server's own order is used.
SELECT format('CREATE DATABASE %I TEMPLATE template0 ENCODING ''UTF8''', :'name')
       || CASE WHEN EXISTS (SELECT FROM pg_collation WHERE lower(replace(collname, '-', '')) = 'c.utf8')
               THEN ' LOCALE ''C.UTF-8''' ELSE '' END
WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = :'name') \gexec
SQL

if [ "$(count_tables)" = 0 ]; then
  echo "Loading BIRD's databases. This takes a few minutes."
  sql -d "$admin dbname=$name" --single-transaction -f "$dump" > /dev/null
  sql -d "$admin dbname=$name" -c "VACUUM ANALYZE"
fi

tables=$(count_tables)
if [ "$tables" != 75 ]; then
  echo "The database $name has $tables tables instead of 75. Delete it and load it again." >&2
  exit 1
fi
sql -d "$admin dbname=$name" -f "$reader"
echo "BIRD's databases are ready."
