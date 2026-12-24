import psycopg
import pytest
from fake_chat import FakeChat, call

from askdb.db import Database
from askdb.llm import Reply
from askdb.setups import SETUPS, checked_steps
from askdb.tools import CheckedStepsTools, compose

Y2008 = "SELECT raceid FROM races WHERE year = 2008"
WINS = "SELECT driverid, count(*) AS n FROM results JOIN y2008 USING (raceid) GROUP BY 1 ORDER BY n DESC"


@pytest.fixture
def tools(db, question):
    return CheckedStepsTools(db, question.tables)


def test_compose_keeps_the_last_order_by():
    assert compose([("y2008", Y2008), ("wins", WINS)]) == f"WITH y2008 AS (\n{Y2008}\n)\n{WINS}"
    assert compose([("y2008", Y2008)]) == Y2008


def test_steps_build_on_each_other(question, db):
    a = checked_steps(question, db, FakeChat([
        call("run_step", name="y2008", sql=Y2008), call("run_step", name="wins", sql=WINS), call("submit")]))
    assert a.sql == compose([("y2008", Y2008), ("wins", WINS)])
    assert db.run(a.sql).error is None


def test_a_failed_step_is_not_kept(tools):
    assert "Error" in tools.call("run_step", {"name": "bad", "sql": "SELECT nope"})
    tools.call("run_step", {"name": "good", "sql": "SELECT 1"})
    assert tools.last_good == "SELECT 1"


def test_rewriting_a_step_drops_the_later_ones(tools):
    for name, sql in [("y2008", Y2008), ("wins", WINS), ("y2008", Y2008.replace("2008", "2009"))]:
        text = tools.call("run_step", {"name": name, "sql": sql})
    assert tools.last_good == Y2008.replace("2008", "2009")
    assert "steps so far: y2008" in text.lower() and "wins" not in text


@pytest.mark.parametrize("arguments, reason", [
    ({"name": "a", "sql": "WITH x AS (SELECT 1) SELECT * FROM x"}, "one plain select"),
    ({"name": "drivers", "sql": "SELECT 1"}, "already a table"),
    ({"name": "Bad Name", "sql": "SELECT 1"}, "lower-case letters"),
])
def test_unusable_steps_are_explained(tools, arguments, reason):
    assert reason in tools.call("run_step", arguments).lower()


def test_a_closing_semicolon_does_not_break_the_next_step(tools):
    tools.call("run_step", {"name": "y2008", "sql": Y2008 + " ;\n"})
    assert "Error" not in tools.call("run_step", {"name": "wins", "sql": WINS})


def test_other_databases_tables_are_hidden(db):
    text = CheckedStepsTools(db, ("drivers",)).call("table_details", {"table": "races"})
    assert "not in this database" in text


def test_real_values_shows_the_stored_spelling(tools):
    text = tools.call("real_values", {"table": "Drivers", "column": "nationality"})
    assert "British (2 rows)" in text and "Brazilian (1 row)" in text
    assert "British" in tools.call("real_values", {"table": "drivers", "column": "nationality", "contains": "brit"})


@pytest.mark.parametrize("arguments, reason", [
    ({"table": "drivers", "column": "nationality", "contains": "French"}, "no value"),
    ({"table": "drivers", "column": "country"}, "no column called country"),
    ({"table": "nope", "column": "country"}, "not in this database"),
])
def test_lookups_that_find_nothing_are_explained(tools, arguments, reason):
    assert reason in tools.call("real_values", arguments).lower()


def test_long_stored_values_are_shortened(question):
    class Posts:
        def stored_values(self, *_):
            return [("x" * 5000, 2)] * 20
    text = CheckedStepsTools(Posts(), question.tables).call("real_values", {"table": "drivers", "column": "surname"})
    assert len(text) < 2500 and "… (2 rows)" in text


def test_a_lookup_that_takes_too_long_is_explained(dsn, test_database, question):
    db = Database(dsn, time_limit=0.2)
    with psycopg.connect(test_database) as admin:
        admin.execute("LOCK TABLE drivers")    # makes any read of it wait
        text = CheckedStepsTools(db, question.tables).call("real_values", {"table": "drivers", "column": "surname"})
    db.close()
    assert "time limit" in text


def test_submit_before_any_step_is_explained(tools):
    assert "run a step first" in tools.call("submit", {}).lower()
    assert tools.submitted is None


@pytest.mark.parametrize("written, expected", [
    ("SELECT count(*) FROM y2008", compose([("y2008", Y2008), ("answer", "SELECT count(*) FROM y2008")])),
    ("WITH a AS (SELECT 1) SELECT * FROM a", "WITH a AS (SELECT 1) SELECT * FROM a"),
])
def test_a_bare_sql_block_can_use_the_steps(question, db, written, expected):
    a = checked_steps(question, db, FakeChat([
        call("run_step", name="y2008", sql=Y2008), Reply(f"```sql\n{written}\n```", [], 1, 1)]))
    assert (a.sql, a.stop) == (expected, "submitted")
    assert db.run(a.sql).error is None


def test_all_three_setups_are_listed():
    assert list(SETUPS) == ["single_prompt", "run_and_fix", "checked_steps"]


def test_steps_that_give_too_many_rows_are_not_accepted(dsn, question):
    db = Database(dsn, row_limit=5)
    a = checked_steps(question, db, FakeChat([
        call("run_step", name="all_results", sql="SELECT * FROM results"), call("submit"),
        call("run_step", name="total", sql="SELECT count(*) FROM all_results"), call("submit")]))
    db.close()
    assert "more than 5 rows" in a.steps[1]["calls"][0]["result"] and a.sql.endswith("SELECT count(*) FROM all_results")
