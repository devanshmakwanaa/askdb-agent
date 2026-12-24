"""What the demo page needs besides its layout."""

import os
import re
from dataclasses import replace
from pathlib import Path

import openai
import psycopg
from dotenv import dotenv_values

from askdb.db import Database
from askdb.llm import Chat, DailyLimitReached, OpenAIChat
from askdb.questions import Question, load_questions

DATABASE = "formula_1"
MODEL = "openai/gpt-oss-120b"
GROQ = "https://api.groq.com/openai/v1"
LOCAL_DATABASE = "host=127.0.0.1 port=5433 dbname=BIRD user=askdb_reader password=askdb_reader"   # docker-compose.yml


class NotReady(Exception):
    """Something still has to be set up. The message says what."""


def demo_question(text: str, data_dir: Path) -> Question:
    """A visitor's question, asked with the same prompt as the questions in the test."""
    example = next(q for q in load_questions(data_dir) if q.db_id == DATABASE)
    prompt, found = re.subn(r"(?<=\nQuestion:\n).*?(?=\n\nInstructions:)", lambda _: text, example.prompt,
                            count=1, flags=re.DOTALL)
    if not found:
        raise ValueError("BIRD's prompt has changed: there is no question between its headings")
    return replace(example, id=-1, question=text, hint="", difficulty="", prompt=prompt, answer_sql="")


def connect() -> tuple[Database, Chat]:
    """The database and the model. The logins come from the file .env in the project folder."""
    settings = {**dotenv_values(".env"), **os.environ}
    key = settings.get("GROQ_API_KEY")
    if not key:
        raise NotReady("There is no Groq key yet. Make a free one at https://console.groq.com/keys, copy `.env.example` "
                       "to `.env`, and paste the key after `GROQ_API_KEY=`.")
    database = Database(settings.get("ASKDB_DSN") or LOCAL_DATABASE)
    database.run("SELECT 1")    # fails here, before a model call is spent, if the database is down
    # Groq's free plan allows 8,000 tokens a minute, and long thinking would use most of that.
    return database, OpenAIChat(GROQ, MODEL, api_key=key, extra_body={"reasoning_effort": "low"})


def describe(step: dict) -> list[tuple[str, str]]:
    """What the agent did in one step and what came of it, in plain words."""
    if not step["calls"]:
        return [("Replied in plain text", "")]
    return [_describe_call(call["tool"], call["arguments"] or {}, call["result"]) for call in step["calls"]]


def _describe_call(tool: str, arguments: dict, result: str) -> tuple[str, str]:
    lines = result.splitlines()
    if tool == "table_details":
        rows = re.match(r"\S+: (\d+ rows)", lines[0])
        return f"Looked at the table `{arguments.get('table')}`", rows.group(1) if rows else lines[0]
    if tool == "real_values":
        found = re.search(r"\(\d+ rows?\)$", lines[0])
        return (f"Checked the values in `{arguments.get('table')}.{arguments.get('column')}`",
                f"{len(lines)} value{'s' * (len(lines) != 1)}" if found else lines[0])
    if tool == "run_step":
        name = f" `{arguments['name']}`" if "name" in arguments else ""
        outcome = lines[1] if lines[0].startswith("Steps so far") else lines[0]
        return f"Built the step{name}", outcome.split(",")[0] if not outcome.startswith("Error") else outcome
    if tool == "run_sql":
        return "Ran a query", lines[0].split(",")[0] if not lines[0].startswith("Error") else lines[0]
    if tool in ("submit", "reply"):
        did = "Handed in the query" if tool == "submit" else "Wrote its query as plain text"
        return did, "" if lines[0] == "Submitted." else lines[0]
    return f"Tried `{tool}`", lines[0]


def explain(error: Exception) -> str | None:
    """What went wrong and what to do about it. None means it is a bug, which should stay visible."""
    match error:
        case NotReady():
            return str(error)
        case FileNotFoundError():
            return "BIRD's files aren't here yet. Run `python -m askdb.fetch --data data` in the project folder first."
        case psycopg.OperationalError():
            return ("The database isn't answering. Run `docker compose up` in the project folder, wait until it says "
                    f"that BIRD's databases are ready, and ask again. PostgreSQL said: {error}")
        case DailyLimitReached():
            return "Groq's free daily limit is used up. Your question is still in the box, so you can ask it again tomorrow."
        case openai.AuthenticationError():
            return "Groq didn't accept the key in `.env`. Check that it was copied completely."
        case openai.APIConnectionError():
            return "Groq can't be reached. Check your internet connection and ask again."
        case openai.APIError():
            return f"Groq returned an error, so there is no answer. Asking again often works. It said: {error}"
    return None
