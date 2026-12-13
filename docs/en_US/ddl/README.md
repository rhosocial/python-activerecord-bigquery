# BigQuery DDL specifics

DDL is where the cloud-warehouse model shows most. The authoritative, example-by-example
treatment of dataset naming is
[Schema namespaces and datasets](../modeling/schema_namespace.md#ddl-takes-a-dataset-of-its-own);
this page is the short index of what is particular here.

## Datasets are schemas

`CREATE SCHEMA` / `DROP SCHEMA` create and delete **datasets**:

```python
CreateSchemaStatement(d, "sales").to_sql()[0]
# CREATE SCHEMA `sales`

CreateSchemaStatement(d, "sales", if_not_exists=True).to_sql()[0]
# CREATE SCHEMA IF NOT EXISTS `sales`
```

`AUTHORIZATION` is refused, and `CASCADE` is refused through the expression layer even
though BigQuery's own grammar accepts it — dropping a non-empty dataset needs a hand-written
statement. The connection config's dataset is not consulted when DDL is built; a migration
names the dataset it means on the statement itself.

## Tables and views

* `CREATE TABLE`, `DROP TABLE IF EXISTS`, `ALTER TABLE ADD/DROP COLUMN IF NOT EXISTS/EXISTS`
  and `TRUNCATE TABLE` are supported.
* `CREATE OR REPLACE TABLE` and `CREATE TABLE ... LIKE` / `... CLONE` are supported.
* BigQuery has no `COMMENT` keyword; an inline table comment is rendered as
  `OPTIONS(description='...')`.
* Views use `CREATE OR REPLACE VIEW`: `CREATE VIEW ... IF NOT EXISTS` and
  `DROP VIEW IF EXISTS` are both refused.
* `AUTO_INCREMENT` is not GoogleSQL. Use `GENERATED ... AS IDENTITY`; generated columns are
  stored, never `VIRTUAL`.
* Sequences are not implemented on this backend.

## Materialized views

Materialized views name their target with a `MaterializedView` object carrying a dataset
(and optionally a project). Refresh is a creation option, changed with
`ALTER MATERIALIZED VIEW ... SET OPTIONS(...)` — there is no `REFRESH MATERIALIZED VIEW`.
Replicas take two view objects, so a replica and its source can live in different datasets.
See
[Materialized views](../modeling/schema_namespace.md#materialized-views).

## Indexes and constraints

BigQuery has no secondary indexes. `CREATE INDEX` / `DROP INDEX` still render for the
statement layer, and a `schema_name` on them qualifies the *index name*, not the table;
index introspection and full-text index support both answer `False`. Clustering and search
indexes are separate resources the expression layer does not model.

## Table lifecycle suggestion plans

`suggest_create_table` and `suggest_drop_table` answer an ordered plan, not only a flat
statement list. Every step names the role it plays (`TableStepRole`), so a consumer can tell
a sequence prelude from the table itself and from the objects that must wait for it:

- `steps` / `step_roles` — execution order. A step's `statement` is the rendered
  expression when the plan knows it, or `None` when the consumer materialises it (the
  CREATE TABLE statement is always the consumer's).
- `failure_policy` — `SINGLE_STATEMENT` for one statement, `STOP_AND_REPORT` for a
  multi-step chain on this backend, `ATOMIC` only where DDL joins a transaction.
- `advisories` — non-blocking warnings (`non_transactional_chain`,
  `external_interference`, `no_success_guarantee`). An advisory never turns a valued
  answer into a refusal: the chain is still returned and still executable.
- `alternatives` / `reason` — what else to try when an answer is refused.

BigQuery specifics:

- **DDL is a job, not a table transaction.** A multi-step CREATE or DROP is
  `STOP_AND_REPORT` with all three advisories. A single statement is
  `SINGLE_STATEMENT` and carries none.
- **Partitioning is table-level.** `PARTITION BY` / `CLUSTER BY` belong to the table
  statement, so a partition request never adds a `PARTITION_CHILD` step.
- **Index steps are placeholders.** Plain `CREATE INDEX` is not BigQuery grammar, so an
  index shape keeps a named `INDEX` step with no statement.
- **Comments are inline.** `OPTIONS(description=...)` travels on the table statement, so
  no `COMMENT` step is planned.
- **No sequence object.** An externally owned sequence keeps a named `SEQUENCE` step with
  no statement; the dispositions report an owned sequence as `kept` and the external one
  as `external_owner`. BigQuery drops neither.
- **Foreign keys travel with the table on CREATE.** `defers_foreign_keys` is `False`, so
  no trailing `CONSTRAINT` step is planned. DROP is the reverse: an inbound foreign key is
  the first step, materialised as `ALTER TABLE ... DROP CONSTRAINT`.
- **Generated keys are client-side.** The answer is `CLIENT` / `EMULATED`, so no sequence
  prelude precedes the table.

A one-statement DROP keeps the historical answer:

```python
from rhosocial.activerecord.backend.expression.objects import Table
from rhosocial.activerecord.backend.suggestion import DropTableRequest

answer = dialect.suggest_drop_table(DropTableRequest(table=Table(dialect, "events")))
answer.failure_policy  # FailurePolicy.SINGLE_STATEMENT
answer.advisories      # ()
```

The runnable walkthrough is
`src/rhosocial/activerecord/backend/impl/bigquery/examples/partition_maintenance_regression.py`;
the CLI companion is `partition_cli_regression.ps1` in the same directory.

