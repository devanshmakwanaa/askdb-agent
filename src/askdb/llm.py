"""Talk to any model server that speaks the OpenAI API: vLLM on Kaggle, Groq for the demo."""

import json
import re
from dataclasses import dataclass
from typing import Protocol

from openai import APIStatusError, OpenAI, RateLimitError


class DailyLimitReached(Exception):
    """Today's free calls are used up."""


class TooLong(Exception):
    """The conversation no longer fits in the model's memory."""


@dataclass(frozen=True)
class ToolCall:
    id: str
    name: str
    arguments: dict | None   # None when the model's JSON was broken


@dataclass(frozen=True)
class Reply:
    text: str
    tool_calls: list[ToolCall]
    tokens_in: int
    tokens_out: int


@dataclass(frozen=True)
class Attempt:
    """One try at one question."""
    sql: str | None
    steps: list[dict]        # one per model call: what it said, and each tool call with its result
    tokens_in: int
    tokens_out: int
    seconds: float
    stop: str                # "submitted", "step_limit", "too_long" or "no_sql"


class Chat(Protocol):
    model: str

    def ask(self, messages: list[dict], tools: list[dict] | None = None) -> Reply: ...


class OpenAIChat:
    def __init__(self, base_url: str, model: str, api_key: str = "none", max_tokens: int = 2048,
                 extra_body: dict | None = None):
        self.model = model
        self._client = OpenAI(base_url=base_url, api_key=api_key, timeout=600)
        self._max_tokens = max_tokens
        self._extra_body = extra_body

    def ask(self, messages: list[dict], tools: list[dict] | None = None) -> Reply:
        options = {"tools": tools} if tools else {}
        try:
            response = self._client.chat.completions.create(
                model=self.model, messages=messages, temperature=0, max_tokens=self._max_tokens,
                extra_body=self._extra_body, **options)
        except RateLimitError as error:
            if "per day" in str(error):
                raise DailyLimitReached(str(error)) from error
            raise
        except APIStatusError as error:
            if error.status_code == 413 or "context length" in str(error):    # 413 is Groq's word for it
                raise TooLong(str(error)) from error
            raise
        message = response.choices[0].message
        calls = [ToolCall(c.id, c.function.name, _parse(c.function.arguments)) for c in message.tool_calls or []]
        return Reply(message.content or "", calls, response.usage.prompt_tokens, response.usage.completion_tokens)


def _parse(arguments: str) -> dict | None:
    try:
        value = json.loads(arguments or "{}")
    except json.JSONDecodeError:
        return None
    return value if isinstance(value, dict) else None


def extract_sql(text: str) -> str | None:
    """The query in a model's reply. If it wrote several, the last one is its final answer."""
    blocks = re.findall(r"```\w*\s*\n(.*?)(?:```|\Z)", text, re.DOTALL)
    if blocks:
        sql = blocks[-1]
    elif re.match(r"\s*(SELECT|WITH)\b", text, re.IGNORECASE):
        sql = text
    else:
        return None
    return sql.strip().rstrip(";").strip() or None
