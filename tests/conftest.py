import json
import os
import uuid
from pathlib import Path

import psycopg
import pytest
from psycopg.conninfo import make_conninfo

from askdb.db import Database
from askdb.questions import Question

ROOT = Path(__file__).parent.parent

# How many questions BIRD Mini-Dev 2026 has for each database.
SIZES = {"california_schools": 30, "card_games": 52, "codebase_community": 49,
         "debit_card_specializing": 30, "european_football_2": 51, "financial": 32,
         "formula_1": 66, "student_club": 48, "superhero": 52,
         "thrombosis_prediction": 50, "toxicology": 40}


def make_question(id=1, db_id="formula_1", answer_sql="SELECT count(*) FROM drivers", **fields):
    return Question(**{
        "id": id, "db_id": db_id, "question": "How many drivers are there?", "hint": "",
        "difficulty": "simple", "prompt": "Task Overview:\nHow many drivers are there?",
        "tables": ("drivers", "races", "results"), "answer_sql": answer_sql, **fields})


@pytest.fixture
def fake_questions():
    db_ids = [db_id for db_id, size in SIZES.items() for _ in range(size)]
    return [make_question(id=i, db_id=db_id) for i, db_id in enumerate(db_ids)]


def write_data(folder, rows):
    """Questions in the same three files BIRD publishes."""
    schema = "\n\n".join(f'CREATE TABLE "{table}" (\n    "{column}" bigint, -- unique number; example: [2, 3]\n);'
                         for table, column in [("results", "resultid"), ("drivers", "driverid"), ("races", "raceid")])

    def prompt(row):
        block = f"{row['evidence']}\n{row['question']}" if row["evidence"] else row["question"]
        return (f"Task Overview:\nWrite SQL.\n\nDatabase Engine:\nPostgreSQL\n\nDatabase Schema:\n{schema}\n"
                f"This schema describes the database.\n\nQuestion:\n{block}\n\nInstructions:\n- Return only what is asked.")

    def write_lines(name, lines):
        path = folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("".join(json.dumps(line) + "\n" for line in lines), encoding="utf-8")

    write_lines("data/mini_dev_postgresql.jsonl", reversed(rows))
    write_lines("baseline_inference/mini_dev_postgresql.jsonl",
                [{"question_id": r["question_id"], "prompt": prompt(r)} for r in rows])
    schemas = folder / "baseline_inference/schemas/postgresql.json"
    schemas.parent.mkdir(parents=True)
    schemas.write_text(json.dumps({r["db_id"]: schema for r in rows}), encoding="utf-8")
    return folder


@pytest.fixture
def data_dir(tmp_path):
    return write_data(tmp_path / "bird", [
        {"question_id": 0, "db_id": "formula_1", "question": "How many drivers are there?",
         "evidence": "", "SQL": "SELECT count(*) FROM drivers", "difficulty": "simple"},
        {"question_id": 1, "db_id": "formula_1", "question": "How many races were held in 2008?",
         "evidence": "2008 refers to year", "SQL": "SELECT count(*) FROM races WHERE year = 2008",
         "difficulty": "moderate"}])


@pytest.fixture(scope="session")
def admin_dsn():
    dsn = os.environ.get("ASKDB_TEST_ADMIN_DSN")
    if not dsn:
        pytest.fail("Set ASKDB_TEST_ADMIN_DSN to a PostgreSQL superuser login, for example "
                    "'host=127.0.0.1 user=postgres password=postgres dbname=postgres'. "
                    "The tests make their own throwaway database there.")
    return dsn


@pytest.fixture(scope="session")
def test_database(admin_dsn):
    """A throwaway copy of the tiny Formula 1 database, dropped at the end."""
    name = f"askdb_test_{uuid.uuid4().hex[:8]}"
    with psycopg.connect(admin_dsn, autocommit=True) as conn:
        conn.execute(f"CREATE DATABASE {name}")
    owner = make_conninfo(admin_dsn, dbname=name)
    with psycopg.connect(owner, autocommit=True) as conn:
        for script in ("tests/fixture_db.sql", "sql/reader.sql"):
            conn.execute((ROOT / script).read_text(encoding="utf-8"))
    yield owner
    with psycopg.connect(admin_dsn, autocommit=True) as conn:
        conn.execute(f"DROP DATABASE {name} WITH (FORCE)")


@pytest.fixture
def dsn(test_database):
    """The same database, as the read-only login the agents use."""
    return make_conninfo(test_database, user="askdb_reader", password="askdb_reader")


@pytest.fixture
def db(dsn):
    database = Database(dsn)
    yield database
    database.close()


@pytest.fixture
def admin_count(test_database):
    def count(table):
        with psycopg.connect(test_database) as conn:
            return conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
    return count


@pytest.fixture
def question():
    return make_question()
