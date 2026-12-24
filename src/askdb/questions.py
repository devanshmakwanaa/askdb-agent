"""Load BIRD's questions, and set the exam aside before any tuning starts."""

import json
import random
import re
from dataclasses import dataclass
from pathlib import Path

ANSWERS = Path("data/mini_dev_postgresql.jsonl")
PROMPTS = Path("baseline_inference/mini_dev_postgresql.jsonl")
SCHEMAS = Path("baseline_inference/schemas/postgresql.json")


@dataclass(frozen=True)
class Question:
    id: int
    db_id: str
    question: str
    hint: str
    difficulty: str
    prompt: str               # BIRD's own prompt, word for word
    tables: tuple[str, ...]   # the tables that belong to this question's database
    answer_sql: str           # for marking only; never shown to a model


def load_questions(data_dir: Path) -> list[Question]:
    prompts = {row["question_id"]: row["prompt"] for row in _read_lines(data_dir / PROMPTS)}
    tables = {db_id: table_names(schema)
              for db_id, schema in json.loads((data_dir / SCHEMAS).read_text(encoding="utf-8")).items()}
    for db_id, names in tables.items():
        if not names:
            raise ValueError(f"no tables in the schema of {db_id}")
    questions = []
    for row in sorted(_read_lines(data_dir / ANSWERS), key=lambda row: row["question_id"]):
        if row["question_id"] not in prompts:
            raise ValueError(f"question {row['question_id']} has no prompt in {PROMPTS}")
        questions.append(Question(
            id=row["question_id"], db_id=row["db_id"], question=row["question"],
            hint=row["evidence"], difficulty=row["difficulty"], prompt=prompts[row["question_id"]],
            tables=tables[row["db_id"]], answer_sql=row["SQL"]))
    return questions


def table_names(schema: str) -> tuple[str, ...]:
    names = re.findall(r'CREATE TABLE\s+(?:"?public"?\.)?"?(\w+)"?\s*\(', schema)
    return tuple(sorted(name.lower() for name in names))


def split(questions: list[Question], practice_size: int = 50) -> tuple[list[Question], list[Question]]:
    """Practice and exam. Each database gets a fair share of the practice questions.

    The choice depends only on the ids, so everyone who runs this gets the same exam.
    """
    by_db: dict[str, list[Question]] = {}
    for q in sorted(questions, key=lambda q: q.id):
        by_db.setdefault(q.db_id, []).append(q)

    # Round every share down, then hand the leftover places to the largest remainders.
    exact = {db_id: practice_size * len(qs) / len(questions) for db_id, qs in by_db.items()}
    share = {db_id: int(size) for db_id, size in exact.items()}
    leftover = practice_size - sum(share.values())
    for db_id in sorted(exact, key=lambda d: (share[d] - exact[d], d))[:leftover]:
        share[db_id] += 1

    practice = []
    for db_id in sorted(by_db):
        practice += random.Random(f"askdb:{db_id}").sample(by_db[db_id], share[db_id])
    random.Random("askdb").shuffle(practice)

    chosen = {q.id for q in practice}
    exam = sorted((q for q in questions if q.id not in chosen), key=lambda q: q.id)
    return practice, exam


def _read_lines(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").split("\n") if line.strip()]
