"""The demo page, run with Streamlit's own test tool."""

import httpx
import openai
import psycopg
import pytest
from conftest import ROOT, write_data
from fake_chat import FakeChat, call
from streamlit.testing.v1 import AppTest

from askdb import demo_support
from askdb.db import Database
from askdb.llm import DailyLimitReached, Reply
from askdb.questions import load_questions

QUESTION = "Which driver won the most races in 2009?"
Y2009 = "SELECT raceid FROM races WHERE year = 2009"
WINNERS = ("SELECT forename, surname, count(*) AS wins FROM results JOIN y2009 USING (raceid) JOIN drivers USING (driverid) "
           "WHERE position = 1 GROUP BY 1, 2 ORDER BY 3 DESC")
SOLVED = [call("table_details", table="races"), call("run_step", name="y2009", sql="SELECT raceid FROM races WHERE yeer = 2009"),
          call("run_step", name="y2009", sql=Y2009), call("run_step", name="winners", sql=WINNERS), call("submit")]


@pytest.fixture
def folder(tmp_path, monkeypatch):
    """A project folder with BIRD's files in data/, opened the way the page is started."""
    write_data(tmp_path / "data", [
        {"question_id": 0, "db_id": "toxicology", "question": "How many atoms are there?", "evidence": "",
         "SQL": "SELECT 1", "difficulty": "simple"},
        {"question_id": 1, "db_id": "formula_1", "question": "How many races were held in 2008?",
         "evidence": "2008 refers to year", "SQL": "SELECT secret", "difficulty": "simple"}])
    monkeypatch.chdir(tmp_path)
    return tmp_path


@pytest.fixture
def ask(folder, dsn, monkeypatch):
    """Types a question, presses Ask, and returns the page. The model is a script of replies."""
    def run(replies, question=QUESTION):
        run.chat = FakeChat(replies)
        monkeypatch.setattr(demo_support, "connect", lambda: (Database(dsn), run.chat))
        page = AppTest.from_file(str(ROOT / "app/demo.py"), default_timeout=20).run()
        assert run.chat.seen == []       # opening the page costs nothing
        page.text_input[0].input(question)
        page.button[0].click().run()
        assert not page.exception
        return page
    return run


def page_text(page):
    parts = [*page.title, *page.subheader, *page.markdown, *page.caption, *page.code, *page.warning, *page.error]
    return "\n".join([str(part.value) for part in parts] + [table.value.to_string() for table in page.table])


def test_page_shows_answer_steps_sql_cost_and_model(ask):
    page = ask(SOLVED)
    text = page_text(page)
    for part in ["Answer", "Jenson, Button, 2", "forename, surname, wins", "Steps", "SQL", "5 model calls, 10 tokens",
                 "openai/gpt-oss-120b"]:
        assert part in text
    assert page.code[0].value == f"WITH y2009 AS (\n{Y2009}\n)\n{WINNERS}"
    assert "secret" not in str(ask.chat.seen) and QUESTION in ask.chat.seen[0][0]["content"]


def test_the_steps_show_the_mistake_and_the_fix(ask):
    steps = ask(SOLVED).table[0].value.to_string()
    order = ["the table `races`", "4 rows", '"yeer" does not exist', 'the column "races.year"', "2 rows", "`winners`",
             "1 row", "Handed in"]
    positions = [steps.index(part) for part in order]
    assert positions == sorted(positions)


def test_several_rows_are_shown_as_a_table(ask):
    page = ask([call("run_step", name="all_results", sql="SELECT a.driverid, b.driverid FROM results a, results b"), call("submit")])
    assert "64 rows, showing the first 10" in page_text(page)
    assert list(page.table[0].value.columns) == ["driverid", "driverid (2)"]     # names may repeat in SQL


def test_data_that_looks_like_formatting_is_shown_as_it_is(ask):
    odd = "*1* :red[x] $2 [a](b) `c`"
    one = ask([call("run_step", name="odd", sql=f"SELECT '{odd}' AS a_b"), call("submit")])
    assert one.subheader[0].value == r"\*1\* \:red\[x\] \$2 \[a\]\(b\) \`c\`" and one.caption[0].value == r"a\_b"
    two = ask([call("run_step", name="odd", sql=f"SELECT '{odd}' AS a_b FROM races"), call("submit")])
    assert two.table[0].value.iloc[0, 0] == one.subheader[0].value


def test_no_rows_and_no_query_are_explained(ask):
    page = ask([call("run_step", name="none", sql="SELECT 1 AS n WHERE false"), call("submit")])
    assert "no rows" in page_text(page)
    assert "didn't find a query" in page_text(ask([Reply("I can't.", [], 1, 1)] * 8))


def test_running_out_of_steps_is_admitted(ask):
    page = ask([call("run_step", name="y2009", sql=Y2009)] * 8)
    assert "ran out of steps" in page.warning[0].value


def test_daily_limit_is_explained_and_the_question_kept(ask):
    page = ask([DailyLimitReached("requests per day")])
    assert "free daily limit" in page.error[0].value
    assert page.text_input[0].value == QUESTION
    assert "Steps" not in page_text(page)       # no empty headings left above the message


def test_database_down_is_explained(ask, monkeypatch):
    page = ask([psycopg.OperationalError("connection refused")])
    assert "docker compose up" in page.error[0].value and "connection refused" in page.error[0].value


def groq_error(kind, status):
    return kind("said no", response=httpx.Response(status, request=httpx.Request("POST", "http://groq")), body=None)


@pytest.mark.parametrize("error, advice", [
    (demo_support.NotReady("Add your key to .env"), "Add your key"),
    (FileNotFoundError("data/mini_dev_postgresql.jsonl"), "python -m askdb.fetch --data data"),
    (groq_error(openai.AuthenticationError, 401), "didn't accept the key"),
    (openai.APIConnectionError(request=httpx.Request("POST", "http://groq")), "internet connection"),
    (groq_error(openai.InternalServerError, 503), "said no"),
])
def test_every_known_problem_says_what_to_do(error, advice):
    assert advice in demo_support.explain(error)


def test_a_bug_is_not_hidden():
    assert demo_support.explain(KeyError("oops")) is None


def test_a_visitors_question_gets_birds_own_prompt(folder):
    q = demo_support.demo_question(r"Who won at \1 Monza?", folder / "data")
    example = load_questions(folder / "data")[1]
    assert q.prompt == example.prompt.replace("2008 refers to year\nHow many races were held in 2008?", r"Who won at \1 Monza?")
    assert (q.question, q.hint, q.answer_sql, q.tables) == (r"Who won at \1 Monza?", "", "", ("drivers", "races", "results"))


@pytest.mark.parametrize("call, expected", [
    (("real_values", {"table": "status", "column": "status"}, "Finished (5 rows)\n+1 Lap (3 rows)"),
     ("Checked the values in `status.status`", "2 values")),
    (("real_values", {"table": "status", "column": "status", "contains": "x"}, "No value in status contains 'x'."),
     ("Checked the values in `status.status`", "No value in status contains 'x'.")),
    (("run_sql", {"sql": "SELECT 1"}, "1 row\n?column?\n1"), ("Ran a query", "1 row")),
    (("run_step", {"name": "a b", "sql": "SELECT 1"}, "Please name the step with lower-case letters."),
     ("Built the step `a b`", "Please name the step with lower-case letters.")),
    (("run_step", None, "Those arguments were not valid JSON."), ("Built the step", "Those arguments were not valid JSON.")),
    (("reply", {"sql": "SELECT 1"}, "Submitted."), ("Wrote its query as plain text", "")),
    (("reply", {"sql": "SELECT x"}, 'Error: column "x" does not exist'),
     ("Wrote its query as plain text", 'Error: column "x" does not exist')),
    (("nonsense", {}, "There is no tool called nonsense."), ("Tried `nonsense`", "There is no tool called nonsense.")),
])
def test_steps_are_told_in_plain_words(call, expected):
    tool, arguments, result = call
    assert demo_support.describe({"said": "", "calls": [{"tool": tool, "arguments": arguments, "result": result}]}) == [expected]


def test_a_plain_text_reply_is_a_step_too():
    assert demo_support.describe({"said": "Let me think.", "calls": []}) == [("Replied in plain text", "")]


def test_connect_reads_the_env_file(tmp_path, monkeypatch, dsn):
    monkeypatch.chdir(tmp_path)
    for name in ("GROQ_API_KEY", "ASKDB_DSN"):
        monkeypatch.delenv(name, raising=False)
    with pytest.raises(demo_support.NotReady, match="GROQ_API_KEY"):
        demo_support.connect()
    (tmp_path / ".env").write_text(f"GROQ_API_KEY=made-up\nASKDB_DSN={dsn}\n", encoding="utf-8")
    database, chat = demo_support.connect()
    assert database.run("SELECT 1").rows == [(1,)] and chat.model == "openai/gpt-oss-120b"
    database.close()
