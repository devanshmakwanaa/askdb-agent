import json
from dataclasses import replace

import pytest

from askdb.check import check_answers, main
from askdb.questions import SCHEMAS


def test_check_lists_only_answers_that_fail(question, db):
    broken = replace(question, id=2, answer_sql="SELECT nope FROM drivers")
    assert check_answers([question, broken], db) == [(2, 'column "nope" does not exist')]


def test_check_catches_answers_that_change_between_runs(question, db):
    unstable = replace(question, id=1, answer_sql="SELECT random()")
    assert check_answers([unstable], db) == [(1, "gives different rows each time")]


def test_the_command_writes_the_list_the_runner_reads(data_dir, dsn, tmp_path, capsys):
    path = data_dir / "data/mini_dev_postgresql.jsonl"
    path.write_text(path.read_text(encoding="utf-8").replace("FROM races WHERE", "FROM nope WHERE"), encoding="utf-8")
    out = tmp_path / "results" / "dropped.json"
    main(["--data", str(data_dir), "--dsn", dsn, "--out", str(out)])
    assert json.loads(out.read_text(encoding="utf-8")) == [
        {"question_id": 1, "reason": 'relation "nope" does not exist'}]
    assert "2 answers checked, 1 dropped" in capsys.readouterr().out


def test_a_missing_database_is_not_a_bad_answer(question):
    import psycopg

    from askdb.db import Database
    with pytest.raises(psycopg.OperationalError):
        check_answers([question], Database("host=127.0.0.1 port=1 dbname=none"))


def test_a_table_the_database_lacks_stops_the_check(data_dir, dsn, tmp_path):
    path = data_dir / SCHEMAS
    path.write_text(path.read_text(encoding="utf-8").replace("drivers", "pitstops"), encoding="utf-8")
    with pytest.raises(SystemExit, match="pitstops"):
        main(["--data", str(data_dir), "--dsn", dsn, "--out", str(tmp_path / "dropped.json")])
    assert not (tmp_path / "dropped.json").exists()
