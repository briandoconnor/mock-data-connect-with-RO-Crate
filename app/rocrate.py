"""Package a Data Connect result set as an RO-Crate (.zip).

The crate bundles the query output (results.json + results.csv) and a valid
ro-crate-metadata.json (JSON-LD, RO-Crate 1.1) describing:
  - the crate root Dataset,
  - a CreateAction + SoftwareApplication capturing the Data Connect query as
    provenance (the SQL, the server, the run time),
  - one File data entity per CRAM row (remote @id), carrying checksum, size and
    population annotations.

This is the whole point of the extension: turn an ephemeral JSON response into a
portable, self-describing, agent-readable archive.
"""

from __future__ import annotations

import csv
import io
import json
import zipfile
from datetime import datetime, timezone
from typing import Any

from . import __version__
from .preview import render_html

_CONTEXT = "https://w3id.org/ro/crate/1.1/context"
_PROFILE = "https://w3id.org/ro/crate/1.1"
_CC0 = "https://creativecommons.org/publicdomain/zero/1.0/"

# Columns (if present in the result set) that identify a CRAM data entity.
_ID_COLS = ("cram_url", "cram_drs_id")


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _csv_bytes(rows: list[dict[str, Any]]) -> bytes:
    if not rows:
        return b""
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=list(rows[0].keys()))
    writer.writeheader()
    writer.writerows(rows)
    return buf.getvalue().encode("utf-8")


def _file_entities(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Describe each result row that looks like a CRAM as an RO-Crate File."""
    id_col = next((c for c in _ID_COLS if rows and c in rows[0]), None)
    if not id_col:
        return []

    entities = []
    for r in rows:
        atid = r.get(id_col)
        if not atid:
            continue
        ent: dict[str, Any] = {
            "@id": atid,
            "@type": "File",
            "encodingFormat": "application/x-cram",
        }
        name = r.get("sample_id")
        if name:
            ent["name"] = f"{name} CRAM alignment"
        if r.get("sample_accession"):
            ent["identifier"] = r["sample_accession"]
        if r.get("cram_size_bytes") is not None:
            ent["contentSize"] = int(r["cram_size_bytes"])
        if r.get("cram_md5"):
            # RO-Crate has no md5 term; expose it as a keyed PropertyValue-ish
            # note plus a plain md5 key for convenience.
            ent["md5"] = r["cram_md5"]
        # Genomics annotations as flat keys (documented in the README).
        for k in (
            "sample_id",
            "population",
            "super_population",
            "sex",
            "assembly",
            "sequencing_center",
            "mean_coverage",
        ):
            if r.get(k) is not None:
                ent[k] = r[k]
        entities.append(ent)
    return entities


def build_metadata(
    rows: list[dict[str, Any]],
    query: str,
    table_name: str,
    server_url: str = "http://localhost:8000",
) -> dict[str, Any]:
    """Build the ro-crate-metadata.json graph."""
    now = _now()
    file_entities = _file_entities(rows)

    root_parts = [{"@id": "results.json"}, {"@id": "results.csv"}]
    root_parts += [{"@id": e["@id"]} for e in file_entities]

    graph: list[dict[str, Any]] = [
        {
            "@type": "CreativeWork",
            "@id": "ro-crate-metadata.json",
            "conformsTo": {"@id": _PROFILE},
            "about": {"@id": "./"},
        },
        {
            "@id": "./",
            "@type": "Dataset",
            "name": f"Data Connect result set: {table_name}",
            "description": (
                "Result of a GA4GH Data Connect search over mock 1000 Genomes "
                "CRAM metadata, packaged as an RO-Crate. Data values are "
                "synthetic and for demonstration only."
            ),
            "datePublished": now,
            "license": {"@id": _CC0},
            "mainEntity": {"@id": "results.json"},
            "hasPart": root_parts,
        },
        {
            "@id": _CC0,
            "@type": "CreativeWork",
            "name": "CC0 1.0 Public Domain Dedication",
        },
        {
            "@id": "results.json",
            "@type": ["File", "Dataset"],
            "name": "Query results (JSON)",
            "description": "Data Connect Table response: data_model + data rows.",
            "encodingFormat": "application/json",
        },
        {
            "@id": "results.csv",
            "@type": "File",
            "name": "Query results (CSV)",
            "description": "Flat CSV rendering of the same result rows.",
            "encodingFormat": "text/csv",
        },
        {
            "@id": "#data-connect-query",
            "@type": "CreateAction",
            "name": "GA4GH Data Connect search",
            "description": query,
            "startTime": now,
            "endTime": now,
            "instrument": {"@id": "#mock-data-connect"},
            "object": {"@id": f"{server_url}/table/{table_name}"},
            "result": [{"@id": "results.json"}, {"@id": "results.csv"}],
        },
        {
            "@id": "#mock-data-connect",
            "@type": "SoftwareApplication",
            "name": "Mock GA4GH Data Connect server",
            "version": __version__,
            "url": "https://github.com/ga4gh/data-connect",
            "description": (
                "Mock Data Connect implementation with an RO-Crate output "
                "extension (?format=ro-crate)."
            ),
        },
    ]
    graph.extend(file_entities)

    return {"@context": _CONTEXT, "@graph": graph}


def build_crate_zip(
    rows: list[dict[str, Any]],
    data_model: dict[str, Any],
    query: str,
    table_name: str,
    server_url: str = "http://localhost:8000",
) -> bytes:
    """Return the RO-Crate as zip bytes."""
    metadata = build_metadata(rows, query, table_name, server_url)

    results_payload = {
        "data_model": data_model,
        "data": rows,
    }
    results_json = json.dumps(results_payload, indent=2, default=str).encode("utf-8")
    results_csv = _csv_bytes(rows)
    preview_html = render_html(metadata, rows).encode("utf-8")
    metadata_json = json.dumps(metadata, indent=2, default=str).encode("utf-8")

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("ro-crate-metadata.json", metadata_json)
        z.writestr("ro-crate-preview.html", preview_html)
        z.writestr("results.json", results_json)
        if results_csv:
            z.writestr("results.csv", results_csv)
    return buf.getvalue()
