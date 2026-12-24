"""Run BIRD's own answers, and list the ones that can't be used to mark anything."""

import argparse
import json
from pathlib import Path

from askdb.compare import rows_match
from askdb.db import Database
from askdb.questions import Question, load_questions


def check_answers(questions: list[Question], db: Database) -> list[tuple[int, str]]:
    """Every question whose answer fails or changes between two runs, and why."""
    dropped = []
    for count, q in enumerate(questions, 1):
        first, second = db.run(q.answer_sql), db.run(q.answer_sql)
        if first.error or second.error:
            dropped.append((q.id, first.error or second.error))
        elif not rows_match(first.rows, second.rows):
            dropped.append((q.id, "gives different rows each time"))
        if count % 100 == 0:
            print(f"{count} of {len(questions)}", flush=True)
    return dropped


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="python -m askdb.check", description=__doc__.splitlines()[0])
    p.add_argument("--data", type=Path, required=True, help="folder that askdb.fetch filled")
    p.add_argument("--dsn", required=True, help="PostgreSQL login of askdb_reader")
    p.add_argument("--out", type=Path, required=True, help="where to write the list, for askdb.run --dropped")
    return p


def main(arguments: list[str] | None = None) -> None:
    args = parser().parse_args(arguments)
    questions, database = load_questions(args.data), Database(args.dsn)
    absent = {table for q in questions for table in q.tables} - database.tables()
    if absent:
        raise SystemExit(f"The database has no {', '.join(sorted(absent))}. Load it again with load_postgres.sh.")
    dropped = check_answers(questions, database)
    for id, reason in dropped:
        print(f"question {id}: {reason}")
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps([{"question_id": id, "reason": reason} for id, reason in dropped], indent=2) + "\n",
                        encoding="utf-8")
    print(f"{len(questions)} answers checked, {len(dropped)} dropped")


if __name__ == "__main__":
    main()
