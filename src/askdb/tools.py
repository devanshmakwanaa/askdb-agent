"""The tools each agent gets. A tool always answers in plain text, also when something is wrong."""

from collections.abc import Callable
from dataclasses import dataclass

from askdb.db import Database, Result, table_text

LONGEST_ANSWER = 4000   # characters, about 1,000 tokens


@dataclass(frozen=True)
class Tool:
    run: Callable[..., str]
    description: str
    needs: dict[str, str]    # argument name -> what it is for


class Toolset:
    """A set of tools, and what the agent has worked out so far."""

    def __init__(self, tools: dict[str, Tool]):
        self._tools = tools
        self.submitted: str | None = None   # the query the agent handed in
        self.last_good: str | None = None   # the last query that ran without an error

    @property
    def specs(self) -> list[dict]:
        """The tool list in the form the model server expects."""
        return [{"type": "function", "function": {
            "name": name, "description": tool.description,
            "parameters": {"type": "object", "required": list(tool.needs),
                           "properties": {n: {"type": "string", "description": d} for n, d in tool.needs.items()}}}}
                for name, tool in self._tools.items()]

    def call(self, name: str, arguments: dict | None) -> str:
        tool = self._tools.get(name)
        if tool is None:
            return f"There is no tool called {name}. Use one of these: {', '.join(self._tools)}."
        if arguments is None:
            return "Those arguments were not valid JSON. Please send the call again."
        if any(need not in arguments for need in tool.needs):
            return f"{name} needs: {', '.join(tool.needs)}."
        return tool.run(**{need: str(arguments[need]) for need in tool.needs})


class RunAndFixTools(Toolset):
    def __init__(self, db: Database):
        super().__init__({
            "run_sql": Tool(self._run_sql, "Run one SELECT on the database and see its first rows, or the error.",
                            {"sql": "one PostgreSQL SELECT statement"}),
            "submit": Tool(self._submit, "Hand in your final query. This ends the task.",
                           {"sql": "the final PostgreSQL SELECT statement"}),
        })
        self._db = db

    def _run_sql(self, sql: str) -> str:
        result = self._db.peek(sql)
        if result.error is None:
            self.last_good = sql
        return show(result)

    def _submit(self, sql: str) -> str:
        self.submitted = sql
        return "Submitted."


def show(result: Result) -> str:
    """A query's result as the model reads it."""
    if result.error is not None:
        return f"Error: {result.error}"
    size = "1 row" if result.total == 1 else f"{result.total} rows"
    if result.total > len(result.rows):
        size += f", showing the first {len(result.rows)}"
    text = f"{size}\n{table_text(result.columns, result.rows)}"
    if len(text) > LONGEST_ANSWER:
        return text[:LONGEST_ANSWER] + "\n(cut here; select fewer columns)"
    return text
