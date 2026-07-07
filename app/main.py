"""Mock GA4GH Data Connect server (FastAPI) with an RO-Crate output extension.

Implements a practical subset of the Data Connect spec:
  GET  /tables                 - list tables
  GET  /table/{name}/info      - table + JSON Schema data_model
  GET  /table/{name}/data      - paginated rows
  POST /search                 - run a SQL query, return a Table object
                                 add ?format=ro-crate to download an RO-Crate zip

Spec: https://github.com/ga4gh/data-connect
"""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI, HTTPException, Query, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from . import __version__
from .rocrate import build_crate_zip
from .store import STORE, TABLE_NAME

app = FastAPI(
    title="Mock GA4GH Data Connect (with RO-Crate output)",
    version=__version__,
    description=(
        "A dependency-light mock of the GA4GH Data Connect API that can return "
        "search results either as the standard JSON Table object or packaged as "
        "an RO-Crate archive (?format=ro-crate)."
    ),
)


class SearchRequest(BaseModel):
    query: str


def _table_object(rows: list[dict[str, Any]], data_model: dict[str, Any]) -> dict:
    return {
        "data_model": data_model,
        "data": rows,
        "pagination": {"next_page_url": None},
    }


@app.get("/")
def service_info() -> dict:
    return {
        "id": "org.nimbus.mock-data-connect",
        "name": "Mock GA4GH Data Connect",
        "version": __version__,
        "description": "Mock Data Connect server with RO-Crate output extension.",
        "spec": "https://github.com/ga4gh/data-connect",
        "endpoints": ["/tables", "/table/{name}/info", "/table/{name}/data", "/search"],
        "extensions": {"ro_crate": "POST /search?format=ro-crate"},
    }


@app.get("/tables")
def list_tables() -> dict:
    return {"tables": STORE.list_tables(), "pagination": {"next_page_url": None}}


@app.get("/table/{name}/info")
def table_info(name: str) -> dict:
    if name != TABLE_NAME:
        raise HTTPException(status_code=404, detail=f"unknown table: {name}")
    return {
        "name": name,
        "description": STORE.list_tables()[0]["description"],
        "data_model": STORE.table_schema(name),
    }


@app.get("/table/{name}/data")
def table_data(
    name: str,
    limit: int = Query(100, ge=1, le=1000),
    offset: int = Query(0, ge=0),
) -> dict:
    if name != TABLE_NAME:
        raise HTTPException(status_code=404, detail=f"unknown table: {name}")
    rows = STORE.table_data(name, limit=limit, offset=offset)
    return _table_object(rows, STORE.table_schema(name))


def _validate_query(query: str) -> None:
    stripped = query.strip().lower().lstrip("(")
    if not (stripped.startswith("select") or stripped.startswith("with")):
        raise HTTPException(
            status_code=400,
            detail="only read-only SELECT / WITH queries are supported",
        )


@app.post("/search")
def search(
    body: SearchRequest,
    request: Request,
    format: str = Query("json", description="json (default) or ro-crate"),
) -> Response:
    _validate_query(body.query)
    try:
        rows, data_model = STORE.run_sql(body.query)
    except Exception as exc:  # duckdb errors -> 400
        raise HTTPException(status_code=400, detail=f"query error: {exc}") from exc

    if format.lower() in ("ro-crate", "rocrate", "ro_crate"):
        server_url = str(request.base_url).rstrip("/")
        zip_bytes = build_crate_zip(
            rows, data_model, body.query, TABLE_NAME, server_url=server_url
        )
        return Response(
            content=zip_bytes,
            media_type="application/zip",
            headers={
                "Content-Disposition": 'attachment; filename="data-connect-result.crate.zip"',
                "X-RO-Crate-Profile": "https://w3id.org/ro/crate/1.1",
            },
        )

    return JSONResponse(_table_object(rows, data_model))
