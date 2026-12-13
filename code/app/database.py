"""Read-only access to the challenge's SQLite databases."""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any


DATABASE_FILES = {
    "ab_tests": "ab_tests.sqlite",
    "ad_limits": "ad_limits.sqlite",
    "ads": "ads.sqlite",
    "case_scopes": "case_scopes.sqlite",
    "delivery_report": "delivery_report.sqlite",
    "outcome_reports": "outcome_reports.sqlite",
    "secondary_reports": "secondary_reports.sqlite",
    "video_segment_metrics": "video_segment_metrics.sqlite",
}

SQLITE_PARAMETER_LIMIT = 900


def connect_database(
    database_path: str | Path | None = None,
    *,
    read_only: bool = False,
    timeout: float = 10.0,
) -> sqlite3.Connection:
    """
    Open a SQLite connection.

    With no path, an in-memory database is opened for tests.
    Source challenge databases should always be opened read-only.
    """
    if database_path is None:
        if read_only:
            raise ValueError("A database path is required for read-only access.")

        connection = sqlite3.connect(":memory:", timeout=timeout)
    else:
        path = Path(database_path).expanduser().resolve()

        if not path.is_file():
            raise FileNotFoundError(f"SQLite database not found: {path}")

        if read_only:
            database_uri = f"{path.as_uri()}?mode=ro"
            connection = sqlite3.connect(
                database_uri,
                uri=True,
                timeout=timeout,
            )
        else:
            connection = sqlite3.connect(str(path), timeout=timeout)

    # connection.row_factory = sqlite3.Row

    if read_only:
        connection.execute("PRAGMA query_only = ON")

    return connection


class DatabaseStore:
    """Manage read-only connections to the challenge databases."""

    def __init__(self, dataset_dir: str | Path | None = None):
        if dataset_dir is None:
            repository_root = Path(__file__).resolve().parents[2]
            dataset_dir = repository_root / "dataset"

        self.dataset_dir = Path(dataset_dir).expanduser().resolve()
        self._connections: dict[str, sqlite3.Connection] = {}

        if not self.dataset_dir.is_dir():
            raise FileNotFoundError(
                f"Dataset directory not found: {self.dataset_dir}"
            )

    def connect(self, database_name: str) -> sqlite3.Connection:
        """Return a cached read-only connection to a known database."""
        if database_name not in DATABASE_FILES:
            raise ValueError(
                f"Unknown database '{database_name}'. "
                f"Expected one of: {', '.join(DATABASE_FILES)}"
            )

        if database_name not in self._connections:
            database_path = self.dataset_dir / DATABASE_FILES[database_name]

            connection = connect_database(
                database_path,
                read_only=True,
            )

            connection.row_factory = sqlite3.Row

            self._connections[database_name] = connection

        return self._connections[database_name]

    def fetch_all(
        self,
        database_name: str,
        query: str,
        parameters: tuple[Any, ...] = (),
    ) -> list[dict[str, Any]]:
        """
        Execute a read-only SELECT query and return dictionaries.

        SQL statements are application-authored. Never pass SQL generated
        by the LLM into this method.
        """
        statement = query.lstrip().lower()

        if not (statement.startswith("select") or statement.startswith("with")):
            raise ValueError("Only SELECT queries are permitted.")

        connection = self.connect(database_name)
        cursor = connection.execute(query, parameters)

        return [dict(row) for row in cursor.fetchall()]

    def fetch_one(
        self,
        database_name: str,
        query: str,
        parameters: tuple[Any, ...] = (),
    ) -> dict[str, Any] | None:
        """Execute a read-only SELECT query and return one dictionary."""
        rows = self.fetch_all(database_name, query, parameters)
        return rows[0] if rows else None

    def close(self) -> None:
        """Close all cached database connections."""
        for connection in self._connections.values():
            connection.close()

        self._connections.clear()

    def __enter__(self) -> "DatabaseStore":
        return self

    def __exit__(self, exc_type, exc_value, traceback) -> None:
        self.close()


def fetch_by_ids(
    store: DatabaseStore,
    database_name: str,
    table_name: str,
    id_column: str,
    ids: list[str],
    *,
    extra_condition: str = "",
    extra_parameters: tuple[Any, ...] = (),
) -> list[dict[str, Any]]:
    """
    Fetch rows using a list of IDs without exceeding SQLite's
    parameter limit.

    Table and column names must be application-controlled constants.
    """
    if not ids:
        return []

    results: list[dict[str, Any]] = []

    for start in range(0, len(ids), SQLITE_PARAMETER_LIMIT):
        batch = ids[start : start + SQLITE_PARAMETER_LIMIT]
        placeholders = ", ".join("?" for _ in batch)

        query = (
            f"SELECT * FROM {table_name} "
            f"WHERE {id_column} IN ({placeholders})"
        )

        if extra_condition:
            query += f" AND ({extra_condition})"

        results.extend(
            store.fetch_all(
                database_name,
                query,
                tuple(batch) + extra_parameters,
            )
        )

    return results