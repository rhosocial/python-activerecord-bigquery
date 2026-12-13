# Transactions and DML

## Session-level transactions

BigQuery transactions are attached to a session. The backend's transaction manager opens
one with `BEGIN TRANSACTION`, commits on success and rolls back on error:

```python
with backend.transaction():
    # statements run inside the BigQuery session
    ...
```

The async backend has the equivalent async manager. `isolation_level` is accepted for API
compatibility but is not mapped to a BigQuery clause. Savepoints are maintained by the
manager as a counter rather than as server-side savepoint statements.

> **Emulator caveat:** an endpoint that rejects `ROLLBACK` (the emulator may) causes a
> warning to be logged; the **original** exception is still raised, so the rollback failure
> never masks the error that caused it.

## No `RETURNING`

BigQuery has no `RETURNING` clause on `INSERT`, `UPDATE` or `DELETE`. The rendered DML
returns no rows. To get the affected rows back, either issue a separate `SELECT` with the
same predicate or express the operation as a `MERGE`. This is a service limitation, not a
setting that can be enabled.

The dialect's `suggest_dml_returning` answers per operation:

| Operation | Answer |
|---|---|
| `INSERT` | single-column integer database-generated key → `IMMEDIATE` (a scalar identity); caller key → `FOLLOW_UP` after the write by primary key; natural key → `FOLLOW_UP` after the write by natural key; otherwise `NONE` |
| `UPDATE` | caller key → `FOLLOW_UP` after the write by primary key; otherwise `FOLLOW_UP` after the write by the write predicate |
| `DELETE` | caller key → `FOLLOW_UP` before the write by primary key; otherwise `FOLLOW_UP` before the write by the write predicate |

`INSERT` and `UPDATE` read **after** the write: the row exists, and the read refreshes the
instance from the stored values. `DELETE` reads **before** the write, because once the
statement commits the row cannot be found afterwards; a `DELETE` is never offered an
after-write read.

When the primary key is a single, integer, database-generated column, the backend fills
it itself (`MAX(pk) + 1`) and reports the first value through `QueryResult.last_insert_id`.
The dialect's `suggest_dml_returning` describes that as an immediate scalar identity:
`mechanism=IMMEDIATE`, `result=SCALAR`, `columns=KEY_ONLY`:

- single-row `save()` → `scope=SINGLE`;
- `bulk_create` → `scope=BATCH_SCALAR` — one reported value stands for the whole batch,
  and `batch_keys=FROM_FIRST` says the keys are consecutive, so `first + j` is a
  best-effort assumption.

### The follow-up recipe

`FOLLOW_UP` is never a bare promise. `DMLReturningSuggestion.follow_up` carries a
`FollowUpReadPlan` that makes the read executable:

| Field | BigQuery's value |
|---|---|
| `timing` | `AFTER_WRITE` for `INSERT`/`UPDATE`; `BEFORE_WRITE` for `DELETE` |
| `key_source` | `PRIMARY_KEY` when the caller supplied the key, `NATURAL_KEY` for an `INSERT` with a declared natural key, otherwise `WRITE_PREDICATE` |
| `lock` | `NONE` — the transaction's snapshot already holds the row still |

The plan carries only the recipe; the answer's own `columns=ANY` and `scope=SINGLE` say the
read needs the whole row and repeats once per row for a batch. A follow-up read always runs
in the same transaction as the write — that is what `FOLLOW_UP` means — and BigQuery's
snapshot isolation makes the after-write read see the written row and the delete pre-read
see the row about to disappear.

A `NONE` answer is the writable table with no key to read back by; it carries no recipe,
and a recipe on any non-`FOLLOW_UP` answer is rejected when the suggestion is constructed.
See the core
[DML write-back](https://github.com/rhosocial/python-activerecord/blob/main/docs/en_US/backend/dml_returning.md)
chapter for the full decision flow.

## Affected-row counts

On a normal endpoint the DML result carries the job's affected-row count. In emulator mode
(`api_endpoint` set) the emulator reports no such count, so `update()` and `delete()` recover
one by running a `SELECT COUNT(*)` with the same predicate before the mutation. That
pre-count is qualified with `options.schema_name` using the same qualified-name renderer
the DML statement uses — which is another reason to declare `__schema_name__` on every
model. See
[DDL takes a dataset of its own](../modeling/schema_namespace.md#ddl-takes-a-dataset-of-its-own).

## Mutating statements never carry the dataset on a predicate

The dataset qualifies the target table in the DML statement:

```python
UpdateStatement(
    d, TableExpression(d, "users", schema_name="app"), {"name": Parameter(d, "x")}
).to_sql()
# ('UPDATE `app`.`users` SET `name` = ?', ('x',))
```

A predicate built from a model field carries the table name and the column name, never the
dataset. See
[Columns never carry the dataset](../modeling/schema_namespace.md#columns-never-carry-the-dataset).
