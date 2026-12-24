"""Run one setup over a set of questions, mark each answer, and log one line per question.

Safe to stop at any time: running the same command again only does what is missing.
"""

import argparse
import json
import math
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from queue import SimpleQueue

from askdb.compare import rows_match, rows_match_exact
from askdb.db import Database
from askdb.llm import Chat, OpenAIChat
from askdb.questions import Question, load_questions, split
from askdb.setups import SETUPS


def choose(questions: list[Question], part: str, dropped: set[int]) -> list[Question]:
    """The split comes first, so dropping a question never moves another one into or out of the exam."""
    practice, exam = split(questions)
    chosen = {"trial": practice[:20], "practice": practice, "exam": exam}[part]
    return [q for q in chosen if q.id not in dropped]


def mark(sql: str | None, q: Question, db: Database) -> tuple[bool, bool, str | None]:
    """Right by our rule, right by BIRD's stricter rule, and what went wrong if the query didn't run."""
    if sql is None:
        return False, False, "no query"
    expected = db.run(q.answer_sql)
    if expected.error:
        raise RuntimeError(f"BIRD's own answer didn't run: {expected.error}")
    got = db.run(sql)
    if got.error:
        return False, False, got.error
    return rows_match(got.rows, expected.rows), rows_match_exact(got.rows, expected.rows), None


def run_setup(setup: str, questions: list[Question], dsn: str, chat: Chat, out: Path, commit: str,
              workers: int = 4, max_minutes: float = math.inf) -> list[int]:
    """Answer and log every question that isn't in the log yet. Returns the ids that are still missing.

    After `max_minutes` it starts no new question, so a session with a time limit can end cleanly.
    """
    run = {"setup": setup, "model": chat.model, "commit": commit}
    done = _resume(out, run, questions)
    todo = [q for q in questions if q.id not in done]
    databases = SimpleQueue()   # one connection per worker
    for _ in range(workers):
        databases.put(Database(dsn))
    write = threading.Lock()
    missing: dict[int, str] = {}   # id -> why
    start = time.perf_counter()

    def answer(q: Question) -> None:
        if time.perf_counter() - start >= max_minutes * 60:
            raise TimeoutError("out of time")
        db = databases.get()
        try:
            attempt = SETUPS[setup](q, db, chat)
            correct, exact, error = mark(attempt.sql, q, db)
        finally:
            databases.put(db)
        line = json.dumps({
            "question_id": q.id, "db_id": q.db_id, "difficulty": q.difficulty, **run,
            "sql": attempt.sql, "correct": correct, "exact": exact, "error": error, "stop": attempt.stop,
            "steps": attempt.steps, "tokens_in": attempt.tokens_in, "tokens_out": attempt.tokens_out,
            "seconds": round(attempt.seconds, 2)})
        with write, out.open("a", encoding="utf-8") as log:
            log.write(line + "\n")

    with ThreadPoolExecutor(workers) as pool:
        jobs = {pool.submit(answer, q): q for q in todo}
        for count, job in enumerate(as_completed(jobs), 1):
            try:
                job.result()
            except Exception as error:
                # Not marked wrong: a dead model server or database says nothing about the answer.
                missing[jobs[job].id] = f"{type(error).__name__}: {error}"
            else:
                if count % 10 == 0:
                    left = (time.perf_counter() - start) / count * (len(todo) - count) / 60
                    print(f"{setup}: {count} of {len(todo)}, about {left:.0f} minutes left", flush=True)
    while not databases.empty():
        databases.get().close()
    print(f"{setup}: {len(todo)} questions in {(time.perf_counter() - start) / 60:.1f} minutes", flush=True)
    for reason, count in Counter(missing.values()).items():
        print(f"{setup}: {count} without an answer yet. {reason}", flush=True)
    return sorted(missing)


def load_log(path: Path) -> list[dict]:
    """Every finished line. If a session died mid-write, the half line at the end is left out."""
    return [json.loads(line) for line in path.read_text(encoding="utf-8").split("\n")[:-1]]


def _resume(out: Path, run: dict, questions: list[Question]) -> set[int]:
    """The ids already in the log, after removing a half-written last line."""
    if not out.exists():
        out.parent.mkdir(parents=True, exist_ok=True)
        return set()
    log = load_log(out)
    done = {line["question_id"] for line in log}
    if any(line[key] != value for line in log for key, value in run.items()) or not done <= {q.id for q in questions}:
        raise ValueError(f"{out} holds a different run. Give this one its own file.")
    with out.open("rb+") as file:
        file.truncate(file.read().rfind(b"\n") + 1)
    return done


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="python -m askdb.run", description=__doc__.splitlines()[0])
    p.add_argument("--data", type=Path, required=True, help="folder that askdb.fetch filled")
    p.add_argument("--dsn", required=True, help="PostgreSQL login of askdb_reader")
    p.add_argument("--setup", choices=SETUPS, required=True)
    p.add_argument("--part", choices=("trial", "practice", "exam"), required=True)
    p.add_argument("--base-url", required=True, help="model server, such as http://127.0.0.1:8000/v1")
    p.add_argument("--model", required=True)
    p.add_argument("--commit", required=True, help="commit of the code that is running")
    p.add_argument("--out", type=Path, required=True, help="log file, one line per question")
    p.add_argument("--extra-body", type=json.loads, help="extra settings for the model server, as JSON")
    p.add_argument("--dropped", type=Path, help="questions to leave out, written by askdb.check")
    p.add_argument("--max-minutes", type=float, default=math.inf, help="start no new question after this long")
    p.add_argument("--final", action="store_true", help="needed for the exam, which is run once")
    return p


def main(arguments: list[str] | None = None) -> None:
    args = parser().parse_args(arguments)
    if args.part == "exam" and not args.final:
        raise SystemExit("The exam is run once, with the code frozen. If that is what you want, add --final.")
    dropped = json.loads(args.dropped.read_text(encoding="utf-8")) if args.dropped else []
    questions = choose(load_questions(args.data), args.part, {line["question_id"] for line in dropped})
    chat = OpenAIChat(args.base_url, args.model, extra_body=args.extra_body)
    missing = run_setup(args.setup, questions, args.dsn, chat, args.out, args.commit, max_minutes=args.max_minutes)
    if missing:
        raise SystemExit(f"{len(missing)} missing, run it again")
    print(f"{len(questions)} done")


if __name__ == "__main__":
    main()
