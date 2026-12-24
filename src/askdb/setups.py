"""The three ways of answering a question that this project compares."""

import time

from askdb.db import Database
from askdb.llm import Attempt, Chat, extract_sql
from askdb.questions import Question


def single_prompt(q: Question, db: Database, chat: Chat) -> Attempt:
    """BIRD's own prompt, one reply, no tools. This is the score to beat."""
    start = time.perf_counter()
    reply = chat.ask([{"role": "user", "content": q.prompt}])
    sql = extract_sql(reply.text)
    return Attempt(sql, [{"said": reply.text, "calls": []}], reply.tokens_in, reply.tokens_out,
                   time.perf_counter() - start, "submitted" if sql else "no_sql")
