# Command-Line Interface

The backend exposes a command-line module:

```bash
python -m rhosocial.activerecord.backend.impl.bigquery
```

Its `info` subcommand reports the dialect's capability surface, `query` runs
SQL, `status` reports the project's client settings, recent job aggregates,
logical storage and datasets, the five `named-*` commands execute Python-named
expressions, procedures, procedure graphs and migrations, and fifteen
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

## Table lifecycle suggestions

The shared `partition` CLI group (`status`, `list`, `plan`, `apply`) is registered only by
backends that supply an adapter for it; this backend's CLI does not, so `partition` is not
one of the subcommands above. The CREATE / DROP TABLE plans are reached from Python:

```python
from rhosocial.activerecord.backend.expression.objects import Table
from rhosocial.activerecord.backend.suggestion import DropTableRequest

answer = dialect.suggest_drop_table(DropTableRequest(table=Table(dialect, "events")))
```

On backends with the group, the equivalent commands are `partition plan --table T --op
build` (CREATE-time partitioning), `partition apply --table T --op build --yes`,
`partition plan --table T --op table_drop` and `partition apply --table T --op table_drop
--yes`, plus `partition status` for the capability matrix. Their exit codes are 0 for a
valued answer, 1 for a refusal, 2 for no action, 3 for a structurally absent operation, 4
for a usage error and 5 for an execution failure.

The runnable walkthrough is
`src/rhosocial/activerecord/backend/impl/bigquery/examples/partition_maintenance_regression.py`;
`partition_cli_regression.ps1` prints the commands above with this backend's
structural-absence annotation and the documented exit codes.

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
