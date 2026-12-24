import shutil
import subprocess
import uuid

import psycopg
import pytest
from conftest import ROOT
from psycopg.conninfo import make_conninfo

pytestmark = pytest.mark.skipif(not (shutil.which("bash") and shutil.which("psql")), reason="needs bash and psql")

# Like BIRD's dump: 75 tables that belong to a role nobody here has, and rows loaded with COPY.
DUMP = "".join(f"CREATE TABLE public.t{i} (id integer, name text);\nALTER TABLE public.t{i} OWNER TO xiaolongli;\n"
               for i in range(75)) + "COPY public.t0 (id, name) FROM stdin;\n1\tMünchen\n2\t\\N\n\\.\n"


@pytest.fixture
def load(tmp_path, admin_dsn):
    name = f"askdb_test_{uuid.uuid4().hex[:8]}"

    def run(dump):
        (tmp_path / "BIRD_dev.sql").write_text(dump, encoding="utf-8")
        result = subprocess.run(["bash", "scripts/load_postgres.sh", str(tmp_path / "BIRD_dev.sql"), admin_dsn, name],
                                cwd=ROOT, capture_output=True, text=True)
        return result, make_conninfo(admin_dsn, dbname=name, user="askdb_reader", password="askdb_reader")

    yield run
    with psycopg.connect(admin_dsn, autocommit=True) as conn:
        conn.execute(f"DROP DATABASE IF EXISTS {name} WITH (FORCE)")


def test_loading_twice_loads_once_and_lets_the_reader_in(load):
    for _ in range(2):
        result, reader = load(DUMP)
        assert result.returncode == 0, result.stderr
    with psycopg.connect(reader) as conn:
        assert conn.execute("SELECT * FROM t0 ORDER BY id").fetchall() == [(1, "München"), (2, None)]
        assert conn.execute("SELECT upper('ü')").fetchone() == ("Ü",)
        with pytest.raises(psycopg.errors.ReadOnlySqlTransaction):
            conn.execute("DELETE FROM t0")


def test_a_broken_load_leaves_nothing_behind(load):
    result, _ = load(DUMP + "nonsense;")
    assert result.returncode != 0 and "nonsense" in result.stderr
    assert load(DUMP)[0].returncode == 0


def test_a_dump_with_tables_missing_is_reported(load):
    result, _ = load(DUMP.replace("CREATE TABLE public.t74 ", "CREATE TABLE IF NOT EXISTS public.t73 ")
                     .replace("ALTER TABLE public.t74 ", "ALTER TABLE public.t73 "))
    assert result.returncode != 0 and "74 tables instead of 75" in result.stderr
