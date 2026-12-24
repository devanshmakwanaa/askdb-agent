"""The three ways of answering a question that this project compares."""

import time

from askdb.agent import run_agent
from askdb.db import Database
from askdb.llm import Attempt, Chat, extract_sql
from askdb.questions import Question
from askdb.tools import RunAndFixTools

RUN_AND_FIX = """\
You can test queries with run_sql before you answer. Check the rows against the question: the right \
columns, the right filter, a sensible number of rows. An empty result can be correct, so only change \
a query when you can say what is wrong with it. When you are satisfied, call submit with your final query."""


def single_prompt(q: Question, db: Database, chat: Chat) -> Attempt:
    """BIRD's own prompt, one reply, no tools. This is the score to beat."""
    start = time.perf_counter()
    reply = chat.ask([{"role": "user", "content": q.prompt}])
    sql = extract_sql(reply.text)
    return Attempt(sql, [{"said": reply.text, "calls": []}], reply.tokens_in, reply.tokens_out,
                   time.perf_counter() - start, "submitted" if sql else "no_sql")


def run_and_fix(q: Question, db: Database, chat: Chat) -> Attempt:
    """The same prompt, plus the chance to run a query, read the result and try again."""
    return run_agent(q, chat, RunAndFixTools(db), RUN_AND_FIX)
