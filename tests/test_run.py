import json

import pytest
from conftest import make_question, write_data
from fake_chat import FakeChat, call

from askdb.llm import Reply
from askdb.run import choose, load_log, main, mark, run_setup

RIGHT, WRONG, BROKEN = (Reply(f"```sql\n{s}\n```", [], 1, 1) for s in
                        ("SELECT count(*) FROM drivers", "SELECT 99", "SELECT nope FROM drivers"))
COMMAND = "--data d --dsn x --setup single_prompt --part exam --base-url u --model m --commit c --out o"


@pytest.fixture
def three_questions():
    return [make_question(id=i) for i in (1, 2, 3)]


@pytest.fixture
def out(tmp_path):
    return tmp_path / "results" / "log.jsonl"


def test_choose_picks_the_part_and_leaves_out_dropped(fake_questions):
    sizes = {part: len(choose(fake_questions, part, set())) for part in ("trial", "practice", "exam")}
    assert sizes == {"trial": 20, "practice": 50, "exam": 450}
    first = choose(fake_questions, "exam", set())[0]
    assert len(choose(fake_questions, "exam", {first.id})) == 449


def test_each_question_gets_one_marked_line(three_questions, dsn, out):
    chat = FakeChat([RIGHT, WRONG, BROKEN])
    assert run_setup("single_prompt", three_questions, dsn, chat, out, "abc123", workers=1) == []
    log = load_log(out)
    assert [line["correct"] for line in log] == [True, False, False]
    assert "does not exist" in log[2]["error"] and {line["commit"] for line in log} == {"abc123"}
    assert list(log[0]) == ["question_id", "db_id", "difficulty", "setup", "model", "commit", "sql", "correct",
                            "exact", "error", "stop", "steps", "tokens_in", "tokens_out", "seconds"]


def test_an_agents_steps_are_logged(three_questions, dsn, out):
    run_setup("run_and_fix", three_questions[:1], dsn, FakeChat([
        call("run_sql", sql="SELECT 1"), call("submit", sql="SELECT 3")]), out, "abc123")
    line = load_log(out)[0]
    assert line["correct"] and line["steps"][0]["calls"][0]["result"].startswith("1 row")


def test_mark_uses_both_rules(db):
    q = make_question(answer_sql="SELECT 0.333333")
    assert mark("SELECT 0.33333", q, db) == (True, False, None)
    assert mark(None, q, db) == (False, False, "no query")


def test_running_again_only_does_what_is_missing(three_questions, dsn, out):
    run_setup("single_prompt", three_questions[:2], dsn, FakeChat([RIGHT, WRONG]), out, "abc123", workers=1)
    with out.open("a", encoding="utf-8") as f:
        f.write('{"question_id": 3, "sq')            # the session died mid-write
    assert [line["question_id"] for line in load_log(out)] == [1, 2]
    chat = FakeChat([RIGHT])
    run_setup("single_prompt", three_questions, dsn, chat, out, "abc123")
    assert [line["question_id"] for line in load_log(out)] == [1, 2, 3] and len(chat.seen) == 1


def test_a_dead_model_server_is_not_marked_wrong(three_questions, dsn, out):
    chat = FakeChat([RIGHT, ConnectionError("server gone"), RIGHT])
    assert run_setup("single_prompt", three_questions, dsn, chat, out, "abc123", workers=1) == [2]
    assert [line["question_id"] for line in load_log(out)] == [1, 3]


def test_a_broken_answer_key_is_not_marked_wrong(dsn, out):
    q = make_question(answer_sql="SELECT nope")
    assert run_setup("single_prompt", [q], dsn, FakeChat([RIGHT]), out, "abc123") == [q.id]


@pytest.mark.parametrize("setup, commit, ids", [
    ("single_prompt", "def456", (1, 2)),     # the code changed
    ("run_and_fix", "abc123", (1, 2)),       # another setup
    ("single_prompt", "abc123", (2, 3)),     # other questions
])
def test_two_different_runs_never_share_a_log(three_questions, dsn, out, setup, commit, ids):
    run_setup("single_prompt", three_questions[:1], dsn, FakeChat([RIGHT]), out, "abc123")
    with pytest.raises(ValueError, match="different run"):
        run_setup(setup, [q for q in three_questions if q.id in ids], dsn, FakeChat([]), out, commit)
    assert len(load_log(out)) == 1


def test_many_workers_log_every_question_once(dsn, out, capsys):
    questions = [make_question(id=i) for i in range(40)]
    assert run_setup("single_prompt", questions, dsn, FakeChat([RIGHT] * 40), out, "abc123", workers=4) == []
    assert "single_prompt: 40 questions in 0.0 minutes" in capsys.readouterr().out
    assert sorted(line["question_id"] for line in load_log(out)) == list(range(40))


def test_exam_needs_the_final_flag():
    with pytest.raises(SystemExit, match="add --final"):
        main(COMMAND.split())


def test_the_command_runs_a_part_and_says_what_is_missing(fake_questions, tmp_path, dsn, out, monkeypatch, capsys):
    data = write_data(tmp_path / "bird", [
        {"question_id": q.id, "db_id": q.db_id, "question": q.question, "evidence": q.hint, "SQL": q.answer_sql,
         "difficulty": q.difficulty} for q in fake_questions])
    first, *others = choose(fake_questions, "trial", set())
    dropped = tmp_path / "dropped.json"
    dropped.write_text(json.dumps([{"question_id": first.id, "reason": "times out"}]), encoding="utf-8")
    chat = FakeChat([ConnectionError("server gone"), *[RIGHT] * 19])
    monkeypatch.setattr("askdb.run.OpenAIChat", lambda *_, **__: chat)
    command = ["--data", str(data), "--dsn", dsn, "--setup", "single_prompt", "--part", "trial", "--base-url", "u",
               "--model", "m", "--commit", "c", "--out", str(out), "--dropped", str(dropped)]
    with pytest.raises(SystemExit, match="1 missing, run it again"):
        main(command)
    main(command)
    assert "19 done" in capsys.readouterr().out
    assert {line["question_id"] for line in load_log(out)} == {q.id for q in others}


def test_out_of_time_leaves_the_rest_for_the_next_run(three_questions, dsn, out, capsys):
    chat = FakeChat([RIGHT] * 3)
    assert run_setup("single_prompt", three_questions, dsn, chat, out, "abc123", max_minutes=0) == [1, 2, 3]
    assert chat.seen == [] and "out of time" in capsys.readouterr().out
    assert run_setup("single_prompt", three_questions, dsn, chat, out, "abc123") == []
