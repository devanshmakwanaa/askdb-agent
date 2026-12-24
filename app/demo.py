"""The demo page: ask the Formula 1 database a question and watch the agent work.

    streamlit run app/demo.py
"""

import re
import time
from pathlib import Path

import streamlit as st

from askdb import demo_support
from askdb.db import short
from askdb.setups import checked_steps

DEMO_SETUP = checked_steps    # the agent that does best on the practice questions
DATA = Path("data")
STYLE = """<style>
.st-key-answer h3 {padding: 0 0 .4rem; line-height: 1.5rem}   /* level with the word Answer beside it */
[data-testid="InputInstructions"] {display: none}            /* covers the question on a phone */
</style>"""


def row(label):
    """One line of the result: a label on the left, and room for its content on the right."""
    left, right = st.columns([1, 6])
    left.markdown(f"**{label}**")
    return right


def plain(value, width=80):
    """Text from the database, shown as it is even if it looks like Markdown."""
    return re.sub(r"([\\`*_{}\[\]()<>#+!|$~:])", r"\\\1", short(value, width))


def unique(columns):
    """SQL may return two columns with the same name, a table on a page may not."""
    seen = {}
    names = []
    for column in columns:
        seen[column] = seen.get(column, 0) + 1
        names.append(column if seen[column] == 1 else f"{column} ({seen[column]})")
    return names


def result_text(outcome):
    text = plain(outcome, width=300)
    return f":orange[{text}]" if outcome.startswith("Error") else text


def show_answer(place, attempt, database):
    if attempt.sql is None:
        place.write("The agent didn't find a query for this question. Try asking it another way.")
        return
    result = database.peek(attempt.sql, rows=10)
    if result.error:
        place.write(f"The agent's query doesn't work: {plain(result.error, width=300)}")
    elif result.total == 0:
        place.write("The query found no rows.")
    elif result.total == 1 and len(result.columns) <= 4:
        place.container(key="answer").subheader(", ".join(map(plain, result.rows[0])), anchor=False)
        place.caption(", ".join(map(plain, result.columns)))
    else:
        columns = unique(map(plain, result.columns))
        place.table([dict(zip(columns, map(plain, values))) for values in result.rows], border="horizontal", hide_index=True)
        if result.total > len(result.rows):
            place.caption(f"{result.total} rows, showing the first {len(result.rows)}")


def answer(text):
    question = demo_support.demo_question(text, DATA)
    database, chat = demo_support.connect()
    answer_place = row("Answer")
    steps_place = row("Steps").empty()
    steps = []

    def show_step(step):
        steps.extend(demo_support.describe(step))
        steps_place.table([{"": number, "What the agent did": did, "Result": result_text(outcome)}
                           for number, (did, outcome) in enumerate(steps, 1)], border="horizontal", hide_index=True)

    start = time.perf_counter()
    with answer_place, st.spinner("Working on it"):
        attempt = DEMO_SETUP(question, database, chat, on_step=show_step)
    seconds = time.perf_counter() - start

    show_answer(answer_place, attempt, database)
    database.close()
    if attempt.stop in ("step_limit", "too_long") and attempt.sql:
        answer_place.warning("The agent ran out of steps. This comes from its last query that worked, so check it.")
    if attempt.sql:
        row("SQL").code(attempt.sql, language="sql", wrap_lines=True)
    row("Cost").write(f"{len(attempt.steps)} model calls, {attempt.tokens_in + attempt.tokens_out:,} tokens, "
                      f"{seconds:.0f} seconds")
    row("Model").write(f"`{demo_support.MODEL}` on Groq. The score in the README comes from a smaller open model. "
                       "Both can be wrong, so read the SQL before you rely on an answer.")


st.set_page_config(page_title="Ask the Formula 1 database", page_icon="🏁")
st.html(STYLE)
st.title("Ask the Formula 1 database", anchor=False)
st.write("The agent writes SQL for your question, runs it, and corrects itself when a step goes wrong.")
with st.form("ask", border=False):
    box, button = st.columns([6, 1], vertical_alignment="bottom")
    typed = box.text_input("Your question", "Which driver won the most races in 2008?")
    asked = button.form_submit_button("Ask", type="primary", width="stretch")

if asked and typed.strip():
    page = st.empty()
    try:
        with page.container():
            answer(typed.strip())
    except Exception as error:
        message = demo_support.explain(error)
        if message is None:
            raise
        page.error(message)
