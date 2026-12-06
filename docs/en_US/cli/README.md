# Command-Line Interface

The backend exposes a command-line module:

```bash
python -m rhosocial.activerecord.backend.impl.bigquery
```

Its `info` subcommand reports the dialect's capability surface, `query` runs
SQL, `status` reports the project's client settings, recent job aggregates,
logical storage and datasets, the five `named-*` commands execute Python-named
expressions, procedures, procedure graphs and migrations, `partition` plans
and applies the eight partition lifecycle intents, and fifteen
introspection families answer metadata questions from `INFORMATION_SCHEMA`
(or, for the three data families, from a billed scan). The introspection
families are **top-level subcommands** -- `tables`, not `introspect tables` --
because that is how callers already spell them.

## Connection flags

| Flag | Environment | Description |
| :--- | :--- | :--- |
| `--project` | `BIGQUERY_PROJECT`, or `GOOGLE_CLOUD_PROJECT` | The project to read. |
| `--dataset` | `BIGQUERY_DATASET` | The default dataset. A dataset is BigQuery's schema level, so it is what the schema argument defaults to. |
| `--location` | `BIGQUERY_LOCATION` | Region qualifier for the `INFORMATION_SCHEMA` views. |
| `--credentials-path` | `BIGQUERY_CREDENTIALS_PATH`, or `GOOGLE_APPLICATION_CREDENTIALS` | Path to a service-account key file. |
| `--credentials-json` | `BIGQUERY_CREDENTIALS_JSON` | The key's JSON, inline. Ignored when `--credentials-path` is given. |
| `--api-endpoint` | `BIGQUERY_API_ENDPOINT` | Endpoint override, e.g. `http://localhost:9050` for the emulator. |
| `--async`, `--use-async` | — | Run through the async backend. Both spellings set the same flag; `--use-async` is the historical one. |
| `--named-connection` | — | A named connection (qualified Python name), e.g. `myapp.connections.prod`. Takes precedence over the explicit connection flags. |
| `--conn-param` | — | `KEY=VALUE` override for `--named-connection`. Repeatable. |

`--named-connection` and `--conn-param` are accepted by every command that
connects; `named-connection` itself manages named connections rather than
opening one. A named connection wins over `--project` / `--dataset` / the
credential flags: change its fields with `--conn-param` instead, so there is
only ever one place a value came from.

## Examples

```bash
# Project and datasets
python -m rhosocial.activerecord.backend.impl.bigquery database \
  --project my-project
python -m rhosocial.activerecord.backend.impl.bigquery datasets \
  --project my-project

# The project's status report (all types; -o json for a script)
python -m rhosocial.activerecord.backend.impl.bigquery status all \
  --project my-project --location us
python -m rhosocial.activerecord.backend.impl.bigquery status performance \
  --project my-project --location us -o json

# One dataset's tables and partitions
python -m rhosocial.activerecord.backend.impl.bigquery tables \
  --project my-project --dataset my_dataset
python -m rhosocial.activerecord.backend.impl.bigquery partitions orders \
  --project my-project --dataset my_dataset

# A column's values (billed scan)
python -m rhosocial.activerecord.backend.impl.bigquery value-samples orders \
  --column status --project my-project --dataset my_dataset

# SQL, from an argument, a file, or stdin (a script is one job)
python -m rhosocial.activerecord.backend.impl.bigquery query \
  --project my-project --dataset my_dataset \
  "CREATE TEMP TABLE t AS SELECT 1 AS x; SELECT x FROM t"
python -m rhosocial.activerecord.backend.impl.bigquery query \
  --named-connection myapp.connections.prod -f query.sql

# A named expression, procedure or migration
python -m rhosocial.activerecord.backend.impl.bigquery named-expression \
  myapp.queries.high_value_orders --project my-project --dataset my_dataset
python -m rhosocial.activerecord.backend.impl.bigquery named-procedure \
  myapp.procedures.monthly_report --project my-project --dataset my_dataset \
  --param month=2026-03
python -m rhosocial.activerecord.backend.impl.bigquery named-migration \
  myapp.migrations.v1.CreateOrders --project my-project --dataset my_dataset

# Manage named connections
python -m rhosocial.activerecord.backend.impl.bigquery named-connection \
  --list myapp.connections

# Plan a partitioned table (render only, no connection)
python -m rhosocial.activerecord.backend.impl.bigquery partition build \
  --strategy RANGE --table events --definition "DATE(ts)" \
  --cluster-key tenant --dry-run --project my-project
```

## `query`

`query` takes its SQL from the positional argument, `-f/--file`, or stdin (in
that order), and prints the result through the same `-o` formats as the other
commands. BigQuery runs a multi-statement script as one job, so a script is
passed through as written; there is no single-statement restriction. Errors
from the connection or the query are reported through the output provider and
exit 1.

## `status`

`status` takes one of five types: `all` (the default), `config`,
`performance`, `storage` or `databases`. `all` prints the nested overview;
the other four print one flat listing. `-o table` renders the overview through
rich, `-o json` is the machine format, and `all` falls back to JSON for
`csv`/`tsv`, because the nested document is not a single table.

| Type | Reads | Notes |
| :--- | :--- | :--- |
| `config` | the client configuration | Project, dataset, location and API endpoint. BigQuery exposes no server variables, so each item says it is a client-side setting. |
| `performance` | `region-REGION.INFORMATION_SCHEMA.JOBS_BY_PROJECT` | Job count, bytes processed and slot milliseconds for the last 24 hours. Without `--location`, reads `region-us` and records the default in `extra`. |
| `storage` | `region-REGION.INFORMATION_SCHEMA.TABLE_STORAGE` | Total and active logical bytes. Returns an empty `StorageInfo` with the reason when `--location` is absent or the view cannot be read. |
| `databases` | `INFORMATION_SCHEMA.SCHEMATA` | The project's datasets mapped onto the common database shape; owner, location and timestamps stay in `extra`. |
| `all` | all of the above | The same five answers nested in one document. |

Users are not listed: a BigQuery user is an IAM identity, not a catalog object,
so the user directory is empty by design rather than by a failed lookup. The
two aggregate statements were reviewed against the vendor documentation and
have not been executed against a live project; verify the column names on the
first run.

## The `named-*` commands

`named-expression`, `named-procedure`, `named-procedure-graph` and
`named-migration` take a qualified Python name and dispatch to the shared
implementation the other backends use; `--list` and `--describe` work without
a connection, and `--dry-run` previews the SQL without executing it.
`named-expression` also accepts `--dialect-version` to probe capability tags
against a feature level other than the backend's configured one (e.g.
`3.0.0`).

`named-connection` lists, shows or resolves a named connection:
`--list <module>`, `--show <qualified-name>`, `--describe <qualified-name>`.
It needs no connection of its own.

## `partition`

`partition` plans one of the eight partition lifecycle intents and prints the
plan before anything runs. Every intent takes `--strategy WORD` (required),
`--table NAME` and `--dry-run`; the six destructive intents (`drop`, `split`,
`merge`, `retention`, `table_alter`, `table_drop`) also take `--yes`, without
which a non-interactive run refuses. The verbs, the flags, the report
vocabulary and the JSON payload belong to the core group and are documented in
the [core CLI reference for the partition group](https://github.com/Rhosocial/python-activerecord/blob/main/docs/en_US/cli/partition.md);
this page covers only what BigQuery answers.

BigQuery declares partitioning once, at CREATE time, and its partitioning
capability is declared rather than version-gated, so the group answers
`capability=native` here.

```bash
# Render the table-level PARTITION BY / CLUSTER BY clause, writing nothing
python -m rhosocial.activerecord.backend.impl.bigquery partition build \
  --strategy RANGE --table events \
  --definition "DATE(ts)" --cluster-key tenant --dry-run

# Drop the whole table -- the only way to remove the declaration
python -m rhosocial.activerecord.backend.impl.bigquery partition table_drop \
  --strategy RANGE --table events --yes
```

#### What BigQuery answers, verb by verb

| Verb | BigQuery's answer |
|------|-------------------|
| `build` | The table-level `PARTITION BY` / `CLUSTER BY` clause for CREATE TABLE |
| `table_drop` | `DROP TABLE` — dropping the table is the only way to remove the declaration |
| `add` | Refused: BigQuery has no `ADD PARTITION` statement, and a partition exists only once rows land in it. The alternative the refusal names is DML — INSERT the rows, which creates the partition implicitly |
| `drop` | Refused: BigQuery has no `DROP PARTITION` statement. The alternative is DML — DELETE the rows the partition holds |
| `retention` | Refused: BigQuery has no partition-level retention DDL. The alternative is the partition-expiration table option — set `partition_expiration_days` on the table |
| `table_alter` | Refused: a table's partitioning cannot be changed in place. The alternative is a rebuild — recreate the table with the new partitioning |
| `split` | Refused: BigQuery has no `SPLIT PARTITION` statement. The alternative is writing the source rows into separate tables per range |
| `merge` | Refused: BigQuery has no `MERGE PARTITIONS` statement. The alternative is rewriting the rows into one partition with `CREATE OR REPLACE TABLE` |

#### BigQuery-specific words to watch

- `--definition` carries the partition expression (`DATE(ts)`,
  `RANGE_BUCKET(...)`) and `--cluster-key` the clustering columns: on BigQuery
  these are two separate arguments of the clause, so `--key` — the partition
  key column list every other engine reads — is deliberately **not** read
  here, and the clause is built from the definition rather than from the
  `--strategy` word.
- A build with clustering only and no partition expression is a valid answer;
  the report then says the partitioning property was not honoured.
- The engine can address a partition by the `table_name$partition_id`
  decorator, but that is not one of the group's verbs: the group answers at
  the table level only.
- A `--dry-run` renders and writes nothing, so it connects to nothing: the plan
  is read from the dialect alone. A live run opens the connection once and
  closes it on the way out. `introspect_and_adapt()` is not consulted, because
  this backend adapts no dialect fact from a server.

## Types and output

Fifteen introspection types are offered: `tables`, `views`, `routines`, `columns`,
`datasets`, `database`, `partitions`, `column-profiles`, `value-samples`, `join-coverage`,
`unused-indexes`, `table-stats`, `runtime`, `index-stats`, `dependencies`. The list is
derived from the same mapping that gates each type on its support switch, so a family
cannot be advertised and forgotten by the probe. Unsupported types exit 2 with the reason
on stderr. `ddl` is not offered because no extraction statement exists.

Every type accepts `-o table` (default), `json`, `csv` or `tsv`, and `--rich-ascii`
switches table borders to ASCII. There is no `--limit`: value samples use the
introspector's own default of 100.

For `info`'s capability report, its provenance states and the `-vv` detail, see
[Inspecting dialect support](../cli.md).

The full type table, NAME rules and the warning about billed scans are in
[Database introspection](../introspection/README.md#command-line-introspection).
