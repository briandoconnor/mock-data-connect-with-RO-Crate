"""File-backed data store for the mock Data Connect server.

Uses DuckDB in-process (no server) and seeds a single table from a checked-in
CSV. DuckDB gives us a real SQL engine for POST /search while staying dependency
-light: the whole "database" is one CSV you can read and diff in git.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import duckdb

# The single mock table exposed by this server.
TABLE_NAME = "onethousand_genomes_cram"

_ROOT = Path(__file__).resolve().parent.parent
_CSV_PATH = _ROOT / "data" / "cram_files.csv"

# DuckDB -> JSON Schema type mapping (draft 2020-12).
_DUCK_TO_JSON = {
    "BOOLEAN": ("boolean", None),
    "TINYINT": ("integer", None),
    "SMALLINT": ("integer", None),
    "INTEGER": ("integer", None),
    "BIGINT": ("integer", None),
    "HUGEINT": ("integer", None),
    "UBIGINT": ("integer", None),
    "FLOAT": ("number", None),
    "DOUBLE": ("number", None),
    "DECIMAL": ("number", None),
    "VARCHAR": ("string", None),
    "DATE": ("string", "date"),
    "TIMESTAMP": ("string", "date-time"),
}


class DataStore:
    """Thin wrapper around an in-memory DuckDB connection."""

    def __init__(self, csv_path: Path = _CSV_PATH):
        self.csv_path = csv_path
        # In-memory database; seeded fresh on startup from the CSV.
        self.con = duckdb.connect(database=":memory:")
        self._load()

    def _load(self) -> None:
        if not self.csv_path.exists():
            raise FileNotFoundError(f"seed CSV not found: {self.csv_path}")
        self.con.execute(
            f"CREATE TABLE {TABLE_NAME} AS "
            "SELECT * FROM read_csv_auto(?, header=true)",
            [str(self.csv_path)],
        )

    # -- introspection --------------------------------------------------

    def list_tables(self) -> list[dict[str, Any]]:
        return [
            {
                "name": TABLE_NAME,
                "description": (
                    "Mock 1000 Genomes high-coverage CRAM files and sample "
                    "metadata. Accessions and file statistics are synthetic."
                ),
                "data_model": self.table_schema(TABLE_NAME),
            }
        ]

    def _columns(self, table: str) -> list[tuple[str, str]]:
        rows = self.con.execute(f"DESCRIBE {table}").fetchall()
        # DESCRIBE returns: column_name, column_type, null, key, default, extra
        return [(r[0], r[1]) for r in rows]

    def table_schema(self, table: str) -> dict[str, Any]:
        """Build a JSON Schema data_model for a table's columns."""
        props: dict[str, Any] = {}
        for name, duck_type in self._columns(table):
            base = duck_type.split("(")[0].upper()
            json_type, fmt = _DUCK_TO_JSON.get(base, ("string", None))
            prop: dict[str, Any] = {"type": json_type}
            if fmt:
                prop["format"] = fmt
            props[name] = prop
        return {
            "$id": f"https://mock.data-connect.local/table/{table}/schema",
            "$schema": "https://json-schema.org/draft/2020-12/schema",
            "description": f"Automatically derived schema for {table}",
            "type": "object",
            "properties": props,
        }

    # -- data access ----------------------------------------------------

    def _rows_to_dicts(self, cur) -> list[dict[str, Any]]:
        cols = [d[0] for d in cur.description]
        return [dict(zip(cols, row)) for row in cur.fetchall()]

    def table_data(self, table: str, limit: int = 100, offset: int = 0):
        cur = self.con.execute(
            f"SELECT * FROM {table} LIMIT ? OFFSET ?", [limit, offset]
        )
        return self._rows_to_dicts(cur)

    def run_sql(self, query: str) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        """Execute an arbitrary SELECT and return (rows, derived_schema)."""
        cur = self.con.execute(query)
        rows = self._rows_to_dicts(cur)
        # Derive a JSON Schema from the result cursor description.
        props: dict[str, Any] = {}
        for name, type_code, *_ in cur.description:
            props[name] = {"type": _infer_json_type(rows, name)}
        schema = {
            "$schema": "https://json-schema.org/draft/2020-12/schema",
            "description": "Result set schema derived from the search query",
            "type": "object",
            "properties": props,
        }
        return rows, schema


def _infer_json_type(rows: list[dict[str, Any]], col: str) -> str:
    for r in rows:
        v = r.get(col)
        if v is None:
            continue
        if isinstance(v, bool):
            return "boolean"
        if isinstance(v, int):
            return "integer"
        if isinstance(v, float):
            return "number"
        return "string"
    return "string"


# Module-level singleton used by the FastAPI app.
STORE = DataStore()
