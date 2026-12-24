"""The three ways of answering a question that this project compares."""

import time
from collections.abc import Callable

from askdb.agent import run_agent
from askdb.db import Database
from askdb.llm import Attempt, Chat, TooLong, extract_sql
from askdb.questions import Question
from askdb.tools import CheckedStepsTools, RunAndFixTools

RUN_AND_FIX = """\
This time you have tools, so don't write the query in your reply. Test it with run_sql first, and check the \
rows against the question: the right columns, the right filter, a sensible number of rows. An empty result \
can be correct, so only change a query when you can say what is wrong with it. When you are satisfied, call \
submit with your final query."""

CHECKED_STEPS = """\
This time you have tools, so don't write the query in your reply. Build it in small steps. Look up any table \
or stored value you are unsure about first. Then use run_step for one piece at a time: filter, join, group, \
pick the final columns. A step can use earlier steps by name. Read the row count after each step, because a \
wrong join usually shows up there. When the last step returns exactly what the question asks for, call submit."""


def single_prompt(q: Question, db: Database, chat: Chat) -> Attempt:
    """BIRD's own prompt, one reply, no tools. This is the score to beat."""
    start = time.perf_counter()
    try:
        reply = chat.ask([{"role": "user", "content": q.prompt}])
    except TooLong:
        return Attempt(None, [], 0, 0, time.perf_counter() - start, "too_long")
    sql = extract_sql(reply.text)
    return Attempt(sql, [{"said": reply.text, "calls": []}], reply.tokens_in, reply.tokens_out,
                   time.perf_counter() - start, "submitted" if sql else "no_sql")


def run_and_fix(q: Question, db: Database, chat: Chat, **options) -> Attempt:
    """The same prompt, plus the chance to run a query, read the result and try again."""
    return run_agent(q, chat, RunAndFixTools(db), RUN_AND_FIX, **options)


def checked_steps(q: Question, db: Database, chat: Chat, **options) -> Attempt:
    """The same prompt, plus tools to look things up and build the query one tested step at a time."""
    return run_agent(q, chat, CheckedStepsTools(db, q.tables), CHECKED_STEPS, **options)


SETUPS: dict[str, Callable[[Question, Database, Chat], Attempt]] = {
    "single_prompt": single_prompt, "run_and_fix": run_and_fix, "checked_steps": checked_steps}
