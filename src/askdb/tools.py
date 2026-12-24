"""The tools each agent gets. A tool always answers in plain text, also when something is wrong."""

import re
from collections.abc import Callable
from dataclasses import dataclass, field

from askdb.db import Database, LookupFailed, Result, short, table_text

LONGEST_ANSWER = 4000   # characters, about 1,000 tokens


@dataclass(frozen=True)
class Tool:
    run: Callable[..., str]
    description: str
    needs: dict[str, str] = field(default_factory=dict)      # argument name -> what it is for
    optional: dict[str, str] = field(default_factory=dict)


class Toolset:
    """A set of tools, and what the agent has worked out so far."""

    def __init__(self, db: Database, tools: dict[str, Tool]):
        self._db = db
        self._tools = tools
        self.submitted: str | None = None   # the query the agent handed in
        self.last_good: str | None = None   # the last query that ran without an error

    @property
    def specs(self) -> list[dict]:
        """The tool list in the form the model server expects."""
        return [{"type": "function", "function": {
            "name": name, "description": tool.description,
            "parameters": {"type": "object", "required": list(tool.needs), "properties": {
                n: {"type": "string", "description": d} for n, d in {**tool.needs, **tool.optional}.items()}}}}
                for name, tool in self._tools.items()]

    def call(self, name: str, arguments: dict | None) -> str:
        tool = self._tools.get(name)
        if tool is None:
            return f"There is no tool called {name}. Use one of these: {', '.join(self._tools)}."
        if arguments is None:
            return "Those arguments were not valid JSON. Please send the call again."
        given = {n: str(arguments[n]) for n in (*tool.needs, *tool.optional) if arguments.get(n) is not None}
        if any(need not in given for need in tool.needs):
            return f"{name} needs: {', '.join(tool.needs)}."
        try:
            answer = tool.run(**given)
        except LookupFailed as error:
            answer = f"Error: {error}"
        if len(answer) > LONGEST_ANSWER:
            return answer[:LONGEST_ANSWER] + "\n(cut here: too long to show in full)"
        return answer

    def hand_in(self, sql: str) -> str:
        """Take the final query, unless it fails here the way it would fail when it is marked."""
        error = self._db.run(sql).error
        if error:
            return f"Error: {error}"
        self.submitted = sql
        return "Submitted."


class RunAndFixTools(Toolset):
    def __init__(self, db: Database):
        super().__init__(db, {
            "run_sql": Tool(self._run_sql, "Run one SELECT on the database and see its first rows, or the error.",
                            {"sql": "one PostgreSQL SELECT statement"}),
            "submit": Tool(self.hand_in, "Hand in your final query. This ends the task.",
                           {"sql": "the final PostgreSQL SELECT statement"}),
        })

    def _run_sql(self, sql: str) -> str:
        result = self._db.peek(sql)
        if result.error is None:
            self.last_good = sql
        return show(result)


class CheckedStepsTools(Toolset):
    """Builds the query from small steps, and keeps a step only once it has run."""

    def __init__(self, db: Database, tables: tuple[str, ...]):
        super().__init__(db, {
            "table_details": Tool(self._table_details, "See a table's columns, how it links to other tables, "
                                  "and three sample rows.", {"table": "the table's name"}),
            "real_values": Tool(self._real_values, "See what a column really stores, most common first and 20 at "
                                "most, so that your filters use the real spelling.",
                                {"table": "the table's name", "column": "the column's name"},
                                {"contains": "only show values that contain this text"}),
            "run_step": Tool(self._run_step, "Run one step of the query and see its row count and first rows. Later "
                             "steps can select from it by name. Reusing a name replaces that step and drops the ones "
                             "after it.", {"name": "a short name for the step, such as wins_2008",
                                           "sql": "one plain PostgreSQL SELECT, without WITH"}),
            "submit": Tool(self._submit, "Hand in the query you have built. Its result is the last step's result. "
                           "This ends the task."),
        })
        self._tables = tables
        self._steps: list[tuple[str, str]] = []

    def _table_details(self, table: str) -> str:
        return self._db.describe(self._own(table))

    def _real_values(self, table: str, column: str, contains: str = "") -> str:
        values = self._db.stored_values(self._own(table), column, contains)
        if not values:
            return f"No value in {column} contains '{contains}'." if contains else f"No value in {column}: it is empty."
        return "\n".join(f"{short(value)} ({count} {'row' if count == 1 else 'rows'})" for value, count in values)

    def _run_step(self, name: str, sql: str) -> str:
        name, sql = name.strip().lower(), sql.strip().rstrip("; \n")
        if not re.fullmatch(r"[a-z_][a-z0-9_]*", name):
            return "Please name the step with lower-case letters, digits and underscores, such as wins_2008."
        if name in self._tables:
            return f"{name} is already a table. Please give the step another name."
        if _starts_with_with(sql):
            return "Please make a step one plain SELECT. Each part of a WITH can be a step of its own."
        names = [step for step, _ in self._steps]
        earlier = self._steps[:names.index(name)] if name in names else self._steps
        steps = [*earlier, (name, sql)]
        result = self._db.peek(compose(steps), rows=5)
        if result.error is None:
            self._steps = steps
            self.last_good = compose(steps)
        return f"Steps so far: {', '.join(step for step, _ in self._steps) or 'none'}\n{show(result)}"

    def _submit(self) -> str:
        if not self._steps:
            return "There is nothing to hand in yet. Run a step first."
        return super().hand_in(compose(self._steps))

    def hand_in(self, sql: str) -> str:
        """A query written as plain text may use the steps by name."""
        return super().hand_in(sql if _starts_with_with(sql) else compose([*self._steps, ("answer", sql)]))

    def _own(self, table: str) -> str:
        """All of BIRD's databases share one PostgreSQL database, so keep the agent to its own tables."""
        if table.lower() not in self._tables:
            raise LookupFailed(f"{table} is not in this database. Its tables are: {', '.join(self._tables)}")
        return table


def compose(steps: list[tuple[str, str]]) -> str:
    """One query from named steps: the earlier ones become subqueries, the last one is the main query."""
    *earlier, (_, last) = steps
    if not earlier:
        return last
    return "WITH " + ",\n".join(f"{name} AS (\n{sql}\n)" for name, sql in earlier) + f"\n{last}"


def show(result: Result) -> str:
    """A query's result as the model reads it."""
    if result.error is not None:
        return f"Error: {result.error}"
    size = "1 row" if result.total == 1 else f"{result.total} rows"
    if result.total > len(result.rows):
        size += f", showing the first {len(result.rows)}"
    return f"{size}\n{table_text(result.columns, result.rows)}"


def _starts_with_with(sql: str) -> bool:
    return re.match(r"\s*with\b", sql, re.IGNORECASE) is not None
