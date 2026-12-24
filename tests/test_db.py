import pytest

from askdb.db import Database, table_text


@pytest.mark.parametrize("method", ["run", "peek"])
@pytest.mark.parametrize("sql", [
    "DELETE FROM drivers", "UPDATE drivers SET surname = 'x'", "DROP TABLE drivers",
    "CREATE TABLE t (a int)", "CREATE TEMP TABLE t (a int)",
    "SELECT 1; DELETE FROM drivers", "COMMIT; DELETE FROM drivers",
    "WITH d AS (DELETE FROM drivers RETURNING *) SELECT * FROM d",
])
def test_writes_are_refused(db, admin_count, method, sql):
    assert getattr(db, method)(sql).error
    assert admin_count("drivers") == 3


def test_an_error_does_not_break_the_next_query(db):
    assert 'column "nope" does not exist' in db.run("SELECT nope FROM drivers").error
    assert db.run("SELECT count(*) FROM drivers;").rows == [(3,)]


def test_slow_query_stops(dsn):
    r = Database(dsn, time_limit=1).run("SELECT pg_sleep(5)")
    assert r.error == "stopped after the 1-second time limit"
    assert r.seconds < 3


def test_huge_result_stops(dsn):
    r = Database(dsn, row_limit=1000).run("SELECT * FROM generate_series(1, 5000000)")
    assert (r.rows, r.error) == ([], "returned more than 1000 rows; check the joins")


def test_peek_counts_everything_but_shows_a_few(db):
    r = db.peek("SELECT * FROM generate_series(1, 200000) ORDER BY 1 DESC", rows=2)
    assert (r.rows, r.total) == ([(200000,), (199999,)], 200000)


def test_describe_shows_links_and_size(db):
    text = db.describe("results")
    assert "raceid integer -> races.raceid" in text and "8 rows" in text


def test_stored_values_finds_the_real_spelling(db):
    assert db.stored_values("drivers", "nationality", "brit") == [("British", 2)]


def test_unknown_names_are_refused(db):
    with pytest.raises(LookupError):
        db.describe("drivers; DROP TABLE drivers")


def test_long_text_is_shortened_for_the_model():
    line = table_text(["body"], [("x" * 500,)]).splitlines()[-1]
    assert line.endswith("…") and len(line) <= 81
