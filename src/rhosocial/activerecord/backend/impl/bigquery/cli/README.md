# Introspection families — BigQuery metadata, from the command line

The introspection families are top-level subcommands (`tables`, not
`introspect tables`): each asks a BigQuery project a question and prints
the answer. Every question runs through the backend's introspector, so what the
CLI reports is what the library sees — the same objects, the same types, the
same parsing — rather than a second implementation that can drift from it.

```bash
python -m rhosocial.activerecord.backend.impl.bigquery <TYPE> [NAME] [OPTIONS]
```

## What it can ask about

Fifteen types, each gated by the dialect support switch that answers for it
(`_TYPE_CAPABILITIES` in `introspect.py`). A type whose switch is `False` is
refused with exit code 2 rather than answered with an empty row: "this project
cannot report per-index use counters" and "this project has no counters" are
different answers, and only one of them is what happened.

| Type | Reads | Notes |
| :--- | :--- | :--- |
| `tables` | `INFORMATION_SCHEMA.TABLES` | Tables and views, with `table_type` distinguishing `BASE TABLE`, `VIEW`, `MATERIALIZED VIEW` and `EXTERNAL`. |
| `views` | `INFORMATION_SCHEMA.VIEWS` | Views, with their definitions. |
| `routines` | `INFORMATION_SCHEMA.ROUTINES` | Persistent UDFs (scalar, aggregate and table functions) and stored procedures, with their definition, return type and determinism. |
| `columns` | `INFORMATION_SCHEMA.COLUMNS` | One table's columns: name, type, nullability, ordinal position, default, and the generation and identity facts a real server answers. |
| `datasets` | `INFORMATION_SCHEMA.SCHEMATA` | The project's datasets. A dataset is BigQuery's namespace level above a table, so it stands where a schema would elsewhere. |
| `database` | `SELECT @@project_id` | The project this run connected to. The project-level question, so it takes no dataset and no name. |
| `partitions` | `PARTITIONS` + `COLUMNS` + `TABLE_OPTIONS` | One table's partition state in core's neutral shape: `scheme` (`null` when the table is not partitioned), the partitioning key and one bound per partition, with `require_partition_filter` and the clustering columns in `raw`. |
| `column-profiles` | the table's rows | Every column's null count, distinct count, bounds and the table's row count. **A full scan, billed.** |
| `value-samples` | the table's rows | One column's most frequent values. |
| `join-coverage` | two columns' rows | How two columns' value domains overlap, both directions. |
| `unused-indexes` | — | Refused: no `INFORMATION_SCHEMA` view reports index use. |
| `table-stats` | — | Refused: no usage counters exist to read. |
| `runtime` | — | Refused: BigQuery reports no runtime metrics. |
| `index-stats` | — | Refused: there are no per-index counters. |
| `dependencies` | — | Refused: no view names an object's dependants. |

`ddl` is not offered at all: `supports_ddl_extraction()` answers `False` and
no extraction statement exists here, so a subcommand would only ever be a
refusal. `TABLES.ddl` is a field of the table listing, not a DDL-extraction
family.

`NAME` is required for `columns`, `partitions`, `column-profiles`,
`value-samples` and `join-coverage`; optional for `routines` and
`dependencies`; refused for `database`. The list types take no name. A `NAME` given where it is refused
exits 2 rather than being parsed and dropped, and a flag the type does not read
(`--column`, `--right-table`, `--right-column`) is refused the same way.

## Options

| Option | Default | Description |
| :--- | :--- | :--- |
| `-o, --output` | `table` | `table` (rich), `json`, `csv`, `tsv`. |
| `--project` | `BIGQUERY_PROJECT`, or `GOOGLE_CLOUD_PROJECT` | The project to read. |
| `--dataset` | `BIGQUERY_DATASET` | The dataset to read. Stands where `--schema` would in another backend. |
| `--location` | `BIGQUERY_LOCATION` | Region qualifier for the `INFORMATION_SCHEMA` views. |
| `--credentials-path` | `BIGQUERY_CREDENTIALS_PATH`, or `GOOGLE_APPLICATION_CREDENTIALS` | Path to a service-account key file. |
| `--credentials-json` | `BIGQUERY_CREDENTIALS_JSON` | The key's JSON, inline. |
| `--api-endpoint` | `BIGQUERY_API_ENDPOINT` | Endpoint override, for an emulator. |
| `--use-async`, `--async` | off | Drive the asynchronous backend. |
| `--named-connection` | — | Named connection from a Python module. Takes precedence over the explicit flags. |
| `--conn-param` | — | `KEY=VALUE` override for `--named-connection`. Repeatable. |
| `--rich-ascii` | off | ASCII borders for the rich table. |
| `--include-system` | off | No effect: `INFORMATION_SCHEMA` lists no system tables here. |

## Beyond introspection: `status`

The package also has a `status` subcommand, which reports the families BigQuery
can answer about a project rather than one object in it. It takes one of five
types: `all` (default), `config`, `performance`, `storage` or `databases`.

| Type | Reads | Notes |
| :--- | :--- | :--- |
| `config` | the client configuration | Project, dataset, location and API endpoint. BigQuery exposes no server variables; the items say they are client-side settings. |
| `performance` | `region-REGION.INFORMATION_SCHEMA.JOBS_BY_PROJECT` | Job count, bytes processed and slot milliseconds for the last 24 hours. A missing `--location` reads `region-us` and marks the default. |
| `storage` | `region-REGION.INFORMATION_SCHEMA.TABLE_STORAGE` | Total and active logical bytes; empty with the reason when no location is set or the view cannot be read. |
| `databases` | `INFORMATION_SCHEMA.SCHEMATA` | The project's datasets in core's brief database shape. |
| `all` | all of the above | One nested report; `csv`/`tsv` fall back to JSON. |

The two aggregate statements are hand-written (no expression builder exists for
either view), cited to their vendor pages in
`introspection/status_introspector.py`, and have **not** been run against a live
project.

## Beyond introspection: `partition`

The package also has a `partition` subcommand, which plans one of the eight
partition lifecycle intents against the backend's own suggestions and prints
the plan before anything runs. Every intent takes `--strategy WORD`
(required), `--table NAME`, `--dry-run` and the connection flags; the six
destructive ones additionally take `--yes`, without which a non-interactive
run refuses.

BigQuery declares partitioning once, at CREATE time, so only two intents have
a mechanism here:

| Intent | Answer |
| :--- | :--- |
| `build` | The table-level `PARTITION BY` / `CLUSTER BY` clause, from `--definition` (the partition expression, e.g. `DATE(ts)` or `RANGE_BUCKET(...)`) and `--cluster-key` (the clustering columns). |
| `table_drop` | `DROP TABLE` — dropping the table is the only way to remove the partitioning declaration. |

The other six (`add`, `drop`, `split`, `merge`, `retention`, `table_alter`)
report the refusal with the alternatives BigQuery does offer — predicate DML
for add/drop, the partition-expiration table option for retention, a rebuild
for `table_alter`, separate tables / `CREATE OR REPLACE TABLE` for
split/merge — rather than being screened out by the CLI.

A `--dry-run` renders and writes nothing, so it connects to nothing: the plan
is read from the dialect alone. A live run opens the connection once and
closes it on the way out. `introspect_and_adapt()` is not consulted: this
backend adapts no dialect fact from a server, so the capability switches the
plan reads are declared ones.

```bash
# Plan a partitioned table: renders, writes nothing, opens no connection
python -m rhosocial.activerecord.backend.impl.bigquery partition build \
  --strategy RANGE --table events --definition "DATE(ts)" \
  --cluster-key tenant --dry-run --project my-project --dataset my_dataset

# An intent BigQuery has no mechanism for reports the refusal
python -m rhosocial.activerecord.backend.impl.bigquery partition drop \
  --strategy RANGE --table events --name p0 --project my-project --dataset my_dataset
```

## Notes

*   **Read-only.** The introspection commands never write. They do not create, drop, or
    alter anything, so it is safe to run against a project whose schema
    matters.
*   **A dataset, not a schema.** BigQuery has no schemas. `--dataset` maps
    onto the `schema` argument the core introspector takes, and the CLI says
    *dataset* so a user is not sent looking for a thing that does not exist.
*   **`columns` asks for the documented column list.** The statement projects
    every column `INFORMATION_SCHEMA.COLUMNS` documents, because that is what
    a real server answers. An endpoint that lacks one of those names fails the
    whole question during analysis rather than answering it `NULL`, so one that
    does is re-asked a narrower projection instead — and the parsed column
    records which names its row carried (`extra["columns_asked"]`), so a name
    that was never asked reports `None` rather than an answer of "no".
*   **A profile costs a scan.** BigQuery bills by bytes read, so
    `column-profiles` reads the whole table and is the most expensive thing
    this CLI can be asked. The sentence on stderr before the rows says so;
    each row's `source='aggregate'` says the figures are exact counts.
*   **There are no type, sequence or operator types here.** BigQuery has no
    standalone user-defined types, no sequences and no user-defined
    operators, so none of those families is invented. Identity columns are
    reported under `columns`, not as a sequence family. Reservations,
    capacity commitments and job history are Admin API / operational
    resources rather than schema objects, so they are out of scope too.
*   **Nothing here was run against a live project.** The statements are
    written from the official documentation (cited beside each one in the
    source). Verify the first run against your project before relying on the
    shapes.
*   **The `version` is not a server version.** BigQuery has no server release
    to ask about; the backend reports a feature level, and says so rather than
    inventing a number.
*   **One question per invocation.** A CLI process is one connection that
    opens, answers, and closes — there is no cache carried between runs.

## Examples

```bash
# Datasets, and the project itself
python -m rhosocial.activerecord.backend.impl.bigquery datasets --project my-project
python -m rhosocial.activerecord.backend.impl.bigquery database --project my-project

# One dataset's tables, views and routines
python -m rhosocial.activerecord.backend.impl.bigquery tables --dataset events -o json
python -m rhosocial.activerecord.backend.impl.bigquery views --dataset events
python -m rhosocial.activerecord.backend.impl.bigquery routines --dataset events
python -m rhosocial.activerecord.backend.impl.bigquery routines add_one --dataset events

# One table's columns, and its partitions
python -m rhosocial.activerecord.backend.impl.bigquery columns orders --dataset events
python -m rhosocial.activerecord.backend.impl.bigquery partitions orders --dataset events

# What the rows hold: a profile, the most frequent values, an overlap
python -m rhosocial.activerecord.backend.impl.bigquery column-profiles orders --dataset events
python -m rhosocial.activerecord.backend.impl.bigquery value-samples orders --column status --dataset events
python -m rhosocial.activerecord.backend.impl.bigquery join-coverage orders \
    --column buyer_id --right-table users --right-column id --dataset events

# A family this project declines: refused, not answered with an empty row
python -m rhosocial.activerecord.backend.impl.bigquery unused-indexes --dataset events

# Against a local emulator
python -m rhosocial.activerecord.backend.impl.bigquery tables \
    --project test --dataset events --api-endpoint http://localhost:9050
```
