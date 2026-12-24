import pytest
from fake_chat import FakeChat

from askdb.llm import Reply, TooLong, extract_sql
from askdb.setups import single_prompt


def test_sends_birds_prompt_word_for_word(question, db):
    chat = FakeChat([Reply("```sql\nSELECT 1\n```", [], 10, 5)])
    a = single_prompt(question, db, chat)
    assert chat.seen == [[{"role": "user", "content": question.prompt}]]
    assert (a.sql, a.stop, a.tokens_in, a.tokens_out) == ("SELECT 1", "submitted", 10, 5)


@pytest.mark.parametrize("text, sql", [
    ("Steps...\n```sql\nSELECT 1\n```", "SELECT 1"),
    ("```sql\nSELECT 1\n```\nBetter:\n```sql\nSELECT 2;\n```", "SELECT 2"),
    ("```\nSELECT 3\n```", "SELECT 3"),
    ("SELECT 4 FROM t", "SELECT 4 FROM t"),
    ("I can't answer that", None),
])
def test_extract_sql(text, sql):
    assert extract_sql(text) == sql


def test_no_sql_is_recorded(question, db):
    a = single_prompt(question, db, FakeChat([Reply("no idea", [], 10, 3)]))
    assert (a.sql, a.stop, a.tokens_out) == (None, "no_sql", 3)


def test_a_prompt_that_does_not_fit_is_recorded(question, db):
    a = single_prompt(question, db, FakeChat([TooLong("maximum context length is 16384 tokens")]))
    assert (a.sql, a.stop, a.steps) == (None, "too_long", [])
