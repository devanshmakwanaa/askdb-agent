import pytest
from fake_chat import FakeChat, call

from askdb.db import Result
from askdb.llm import Reply, ToolCall, TooLong
from askdb.setups import checked_steps, run_and_fix
from askdb.tools import RunAndFixTools, show


def test_fixes_its_own_error(question, db):
    chat = FakeChat([call("run_sql", sql="SELECT surnam FROM drivers"),
                     call("run_sql", sql="SELECT surname FROM drivers"),
                     call("submit", sql="SELECT surname FROM drivers")])
    a = run_and_fix(question, db, chat)
    assert (a.sql, a.stop, len(a.steps)) == ("SELECT surname FROM drivers", "submitted", 3)
    assert 'column "surnam" does not exist' in chat.seen[1][-1]["content"]
    assert chat.seen[0][0]["content"].startswith(question.prompt)


def test_step_limit_hands_in_the_last_working_query(question, db):
    a = run_and_fix(question, db, FakeChat([call("run_sql", sql="SELECT 1")] * 8))
    assert (a.sql, a.stop, len(a.steps)) == ("SELECT 1", "step_limit", 8)


def test_broken_arguments_and_plain_text_get_a_reminder(question, db):
    chat = FakeChat([Reply("", [ToolCall("1", "run_sql", None)], 1, 1),
                     Reply("There are three drivers.", [], 1, 1),
                     call("nonsense", x=1),
                     call("submit", sql="SELECT 3")])
    a = run_and_fix(question, db, chat)
    assert a.sql == "SELECT 3"
    assert "not valid JSON" in chat.seen[1][-1]["content"]
    assert "use a tool" in chat.seen[2][-1]["content"].lower()
    assert "no tool called nonsense" in chat.seen[3][-1]["content"].lower()


def test_wrong_argument_names_get_a_reminder(question, db):
    chat = FakeChat([call("run_sql", query="SELECT 1"), call("submit", sql="SELECT 1")])
    assert run_and_fix(question, db, chat).sql == "SELECT 1"
    assert "run_sql needs: sql" in chat.seen[1][-1]["content"]


def test_a_bare_sql_block_counts_as_handing_in(question, db):
    a = run_and_fix(question, db, FakeChat([Reply("```sql\nSELECT 5\n```", [], 1, 1)]))
    assert (a.sql, a.stop) == ("SELECT 5", "submitted")


def test_the_answer_is_never_shown(question, db):
    chat = FakeChat([call("run_sql", sql="SELECT 1"), call("submit", sql="SELECT 1")])
    run_and_fix(question, db, chat)
    assert question.answer_sql not in str(chat.seen)


def test_every_tool_call_in_a_reply_is_answered(question, db):
    both = Reply("", [ToolCall("a", "run_sql", {"sql": "SELECT 1"}), ToolCall("b", "run_sql", {"sql": "SELECT 2"})], 1, 1)
    chat = FakeChat([both, call("submit", sql="SELECT 2")])
    run_and_fix(question, db, chat)
    assert [m["tool_call_id"] for m in chat.seen[1] if m["role"] == "tool"] == ["a", "b"]


def test_show_says_when_rows_are_missing():
    text = show(Result(["n"], [(1,), (2,)], total=40, error=None, seconds=0))
    assert text.startswith("40 rows, showing the first 2") and "n\n1\n2" in text


def test_very_wide_results_are_cut(db):
    columns = ", ".join(f"repeat('x', 200) AS c{i}" for i in range(80))
    text = RunAndFixTools(db).call("run_sql", {"sql": f"SELECT {columns}"})
    assert len(text) < 4100 and text.endswith("(cut here: too long to show in full)")


def test_an_empty_argument_counts_as_missing(db):
    assert "run_sql needs: sql" in RunAndFixTools(db).call("run_sql", {"sql": None})


def test_a_conversation_that_outgrows_the_model_hands_in_the_last_working_query(question, db):
    chat = FakeChat([call("run_sql", sql="SELECT 1"), TooLong("maximum context length is 16384 tokens")])
    a = run_and_fix(question, db, chat)
    assert (a.sql, a.stop, len(a.steps)) == ("SELECT 1", "too_long", 1)


@pytest.mark.parametrize("agent", [run_and_fix, checked_steps])
def test_each_step_is_reported_as_it_happens(question, db, agent):
    seen = []
    a = agent(question, db, FakeChat([call("nonsense"), Reply("```sql\nSELECT 5\n```", [], 1, 1)]), on_step=seen.append)
    assert seen == a.steps and len(seen) == 2


def test_a_query_that_fails_is_not_accepted(question, db):
    chat = FakeChat([call("submit", sql="SELECT nope FROM drivers"),
                     Reply("```sql\nSELECT nada FROM drivers\n```", [], 1, 1), call("submit", sql="SELECT 3")])
    a = run_and_fix(question, db, chat)
    assert (a.sql, a.stop, len(a.steps)) == ("SELECT 3", "submitted", 3)
    assert '"nope" does not exist' in chat.seen[1][-1]["content"]
    assert chat.seen[2][-1]["role"] == "user" and '"nada" does not exist' in chat.seen[2][-1]["content"]
    assert a.steps[1]["calls"] == [{"tool": "reply", "arguments": {"sql": "SELECT nada FROM drivers"},
                                    "result": 'Error: column "nada" does not exist'}]
