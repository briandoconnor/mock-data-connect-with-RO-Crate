# mock-data-connect

A dependency-light mock of the [GA4GH Data Connect](https://github.com/ga4gh/data-connect)
API, with one extension: **it can package `/search` results as an
[RO-Crate](https://www.researchobject.org/ro-crate/) archive** instead of (or in
addition to) the normal JSON `Table` response.

Everything runs locally in a conda env on an M2 Mac. The "database" is a single
in-process DuckDB instance seeded from a checked-in CSV, so there's no separate
service to run.

## What's here

```
mock-data-connect/
├── environment.yml          # conda env (FastAPI, uvicorn, duckdb, requests)
├── data/cram_files.csv      # ~12 mock 1000 Genomes CRAM records (the "database")
├── app/
│   ├── main.py              # FastAPI: /tables, /table/{name}/info, /data, /search
│   ├── store.py             # DuckDB load + SQL execution + schema derivation
│   ├── rocrate.py           # build the RO-Crate zip from a result set
│   └── preview.py           # render a crate to standalone HTML
└── scripts/
    ├── run_server.sh        # start the server
    ├── query_demo.py        # run a search, print JSON, save the RO-Crate
    └── view_rocrate.py      # render a crate to an HTML page
```

## Setup

```bash
conda env create -f environment.yml
conda activate mock-data-connect
```

(If you prefer plain pip: `pip install fastapi 'uvicorn[standard]' duckdb requests`.)

## Run it

```bash
./scripts/run_server.sh            # http://127.0.0.1:8000  (docs at /docs)
```

In another shell:

```bash
python scripts/query_demo.py       # runs a query, saves out/data-connect-result.crate.zip
python scripts/view_rocrate.py out/data-connect-result.crate.zip --open
```

## The API

Standard Data Connect surface (subset):

| Method | Path                     | Purpose                                  |
|--------|--------------------------|------------------------------------------|
| GET    | `/tables`                | list tables + data models                |
| GET    | `/table/{name}/info`     | table + JSON Schema `data_model`          |
| GET    | `/table/{name}/data`     | paginated rows                           |
| POST   | `/search`                | run a SQL query, return a `Table` object |

Table name: `onethousand_genomes_cram`. Only read-only `SELECT` / `WITH`
queries are accepted.

### JSON search

```bash
curl -s -X POST http://127.0.0.1:8000/search \
  -H 'content-type: application/json' \
  -d '{"query": "SELECT sample_id, population, mean_coverage FROM onethousand_genomes_cram WHERE super_population = '\''EUR'\''"}'
```

Returns a Data Connect `Table`:

```json
{
  "data_model": { "$schema": "...", "type": "object", "properties": { ... } },
  "data": [ { "sample_id": "HG00096", ... } ],
  "pagination": { "next_page_url": null }
}
```

### RO-Crate search (the extension)

Add `?format=ro-crate` to the same request to get a `.zip` back:

```bash
curl -s -X POST 'http://127.0.0.1:8000/search?format=ro-crate' \
  -H 'content-type: application/json' \
  -d '{"query": "SELECT * FROM onethousand_genomes_cram WHERE super_population = '\''AFR'\''"}' \
  -o result.crate.zip
```

The crate contains:

- `ro-crate-metadata.json` — RO-Crate 1.1 JSON-LD describing the crate, the
  query as a `CreateAction` (SQL, server, run time), and **one `File` data
  entity per CRAM row** with checksum, size, and population annotations.
- `results.json` — the full Data Connect `Table` object (`data_model` + `data`).
- `results.csv` — flat CSV of the same rows.
- `ro-crate-preview.html` — human-readable rendering of the crate.

## Why this is interesting

A normal Data Connect response is an ephemeral JSON blob. Wrapping the same
result in an RO-Crate makes it portable and self-describing: the query provenance
travels with the data, each CRAM is a first-class entity with a checksum, and any
RO-Crate-aware tool (or agent) can read it without knowing anything about this
server. That's the thread that connects to the reproducibility-for-agents work.

## Notes

- Accessions (`SAMEA-MOCK-*`), file sizes, md5s, and coverage numbers are
  **synthetic**. Sample IDs and populations follow the real IGSR / 1000 Genomes
  high-coverage vocabulary so the shape is realistic.
- The RO-Crate uses a couple of non-standard flat keys (`population`,
  `mean_coverage`, etc.) on `File` entities for readability. For a production
  crate you'd model these with a proper vocabulary (e.g. Bioschemas) and
  `PropertyValue` nodes.
