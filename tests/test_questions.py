import pytest
from conftest import SIZES

from askdb.questions import ANSWERS, SCHEMAS, load_questions, split


def test_split_is_50_and_450_without_overlap(fake_questions):
    practice, exam = split(fake_questions)
    assert (len(practice), len(exam)) == (50, 450)
    assert not {q.id for q in practice} & {q.id for q in exam}


def test_every_database_is_practised(fake_questions):
    assert {q.db_id for q in split(fake_questions)[0]} == set(SIZES)


def test_split_does_not_depend_on_file_order(fake_questions):
    assert split(fake_questions) == split(list(reversed(fake_questions)))


def test_load_joins_prompt_answer_and_tables(data_dir):
    q = load_questions(data_dir)[0]
    assert q.prompt.startswith("Task Overview")
    assert q.answer_sql == "SELECT count(*) FROM drivers"
    assert q.tables == ("drivers", "races", "results")


def test_missing_prompt_stops_the_load(data_dir):
    (data_dir / "baseline_inference/mini_dev_postgresql.jsonl").write_text("", encoding="utf-8")
    with pytest.raises(ValueError, match="question 0 has no prompt"):
        load_questions(data_dir)


def test_a_line_separator_inside_a_question_does_not_split_it(data_dir):
    path = data_dir / ANSWERS
    path.write_text(path.read_text(encoding="utf-8").replace("How many drivers", "How many\u2028drivers"), encoding="utf-8")
    assert "How many\u2028drivers are there?" in {q.question for q in load_questions(data_dir)}


def test_a_schema_without_tables_stops_the_load(data_dir):
    (data_dir / SCHEMAS).write_text('{"formula_1": "TABLE drivers (driverid)"}', encoding="utf-8")
    with pytest.raises(ValueError, match="no tables in the schema of formula_1"):
        load_questions(data_dir)
