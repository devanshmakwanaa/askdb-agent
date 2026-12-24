"""Read-only access to PostgreSQL.

Nothing a model writes can change the data. The login may only SELECT, every query runs in a
read-only transaction that is always rolled back, and a server-side cursor accepts nothing but
one SELECT.
"""

import time
from collections.abc import Sequence
from dataclasses import dataclass

import psycopg
from psycopg import errors
from psycopg.sql import SQL, Identifier


class LookupFailed(LookupError):
    """Nothing to show for a table or column. The message is written for the model to read."""


@dataclass(frozen=True)
class Result:
    columns: list[str]
    rows: list[tuple]
    total: int            # how many rows the query returns, even when `rows` holds only a few
    error: str | None
    seconds: float


class Database:
    def __init__(self, dsn: str, time_limit: float = 30, row_limit: int = 100_000):
        self._dsn = dsn
        self._time_limit = time_limit
        self._row_limit = row_limit
        self._conn: psycopg.Connection | None = None

    def run(self, sql: str) -> Result:
        """Every row, for marking."""
        return self._select(sql, self._row_limit + 1, count_all=False)

    def peek(self, sql: str, rows: int = 10) -> Result:
        """The first rows and the full count, for a model to look at."""
        return self._select(sql, rows, count_all=True)

    def tables(self) -> set[str]:
        """Every table's name, in lower case."""
        return {name for name, in self._query("SELECT lower(table_name) FROM information_schema.tables "
                                              "WHERE table_schema = 'public'")}

    def describe(self, table: str) -> str:
        """A table's columns, links and size, with three sample rows."""
        table = self._known_table(table)
        links = {column: target for column, target in self._query(
            """SELECT a.attname, c.confrelid::regclass || '.' || b.attname
               FROM pg_constraint c
               JOIN pg_attribute a ON a.attrelid = c.conrelid AND a.attnum = c.conkey[1]
               JOIN pg_attribute b ON b.attrelid = c.confrelid AND b.attnum = c.confkey[1]
               WHERE c.contype = 'f' AND c.conrelid = %s::regclass""", [f'public."{table}"'])}
        lines = [f"  {name} {kind}" + (f" -> {links[name]}" if name in links else "")
                 for name, kind in self._columns(table).items()]
        sample = self.peek(SQL("SELECT * FROM {}").format(Identifier(table)).as_string(), rows=3)
        return "\n".join([f"{table}: {sample.total} rows", *lines, "First rows:",
                          table_text(sample.columns, sample.rows, width=40)])

    def stored_values(self, table: str, column: str, contains: str = "", limit: int = 20) -> list[tuple[str, int]]:
        """What a column really holds, most common first, so filters use the real spelling."""
        table = self._known_table(table)
        names = self._columns(table)
        name = next((n for n in names if n.lower() == column.lower()), None)
        if name is None:
            raise LookupFailed(f"no column called {column} in {table}. Its columns are: {', '.join(names)}")
        pattern = "%" + contains.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        return self._query(
            SQL("SELECT {0}::text, count(*) FROM {1} WHERE {0}::text ILIKE %s GROUP BY 1 ORDER BY 2 DESC, 1 LIMIT %s")
            .format(Identifier(name), Identifier(table)), [pattern, limit])

    def close(self) -> None:
        if self._conn is not None:
            self._conn.close()

    def _select(self, sql: str, rows: int, count_all: bool) -> Result:
        sql = sql.strip().rstrip(";")
        start = time.perf_counter()
        try:
            with self._read_only() as conn:
                with conn.cursor(name="askdb") as cursor:
                    cursor.execute(sql)
                    found = cursor.fetchmany(rows)
                    columns = [column.name for column in cursor.description]
                total = len(found)
                if count_all and total == rows:
                    total = conn.execute(f"SELECT count(*) FROM (\n{sql}\n) AS q").fetchone()[0]
        except psycopg.Error as error:
            if self._conn is None or self._conn.closed:
                raise    # the database is gone, which says nothing about the query
            return Result([], [], 0, self._explain(error), time.perf_counter() - start)
        seconds = time.perf_counter() - start
        if not count_all and total > self._row_limit:
            return Result([], [], 0, f"returned more than {self._row_limit} rows; check the joins", seconds)
        return Result(columns, found, total, None, seconds)

    def _query(self, sql, parameters: Sequence = ()) -> list[tuple]:
        try:
            with self._read_only() as conn:
                return conn.execute(sql, parameters).fetchall()
        except psycopg.Error as error:
            if self._conn is None or self._conn.closed:
                raise
            raise LookupFailed(self._explain(error)) from error

    def _read_only(self):
        if self._conn is None or self._conn.closed:
            self._conn = psycopg.connect(self._dsn, options=f"-c statement_timeout={int(self._time_limit * 1000)}")
            self._conn.read_only = True
        return _RolledBack(self._conn)

    def _known_table(self, table: str) -> str:
        found = self._query("SELECT table_name FROM information_schema.tables "
                            "WHERE table_schema = 'public' AND lower(table_name) = lower(%s)", [table])
        if not found:
            raise LookupFailed(f"no table called {table}")
        return found[0][0]

    def _columns(self, table: str) -> dict[str, str]:
        return dict(self._query("SELECT column_name, data_type FROM information_schema.columns "
                                "WHERE table_schema = 'public' AND table_name = %s ORDER BY ordinal_position", [table]))

    def _explain(self, error: psycopg.Error) -> str:
        if isinstance(error, errors.QueryCanceled):
            return f"stopped after the {self._time_limit:g}-second time limit"
        message = error.diag.message_primary or str(error)
        return f"{message} ({error.diag.message_hint})" if error.diag.message_hint else message


class _RolledBack:
    """A transaction that never keeps anything, however it ends."""

    def __init__(self, conn: psycopg.Connection):
        self._conn = conn

    def __enter__(self) -> psycopg.Connection:
        return self._conn

    def __exit__(self, *_) -> None:
        if not self._conn.closed:
            self._conn.rollback()


def table_text(columns: list[str], rows: list[tuple], width: int = 80) -> str:
    """Rows as plain text."""
    return "\n".join([" | ".join(columns), *(" | ".join(short(value, width) for value in row) for row in rows)])


def short(value, width: int = 80) -> str:
    """One value on one line, cut if it is long, so it doesn't fill the model's memory."""
    text = "NULL" if value is None else " ".join(str(value).splitlines())
    return text if len(text) <= width else text[:width] + "…"
