# Command Line: Inspecting Dialect Support

The BigQuery backend ships a CLI for answering, without writing code, what this
dialect answers and where it differs from the shared vocabulary — and, once
connected, what a project's catalogue actually holds.

```bash
python -m rhosocial.activerecord.backend.impl.bigquery --help
```

Subcommands: `info`, `query`, `status`, the five `named-*` commands
(`named-expression`, `named-procedure`, `named-procedure-graph`,
`named-migration`, `named-connection`), the `partition` group (eight
lifecycle intents, planned and reported before anything runs), and fifteen
**top-level** introspection families: `tables`, `views`, `routines`,
`columns`, `datasets`, `database`, `partitions`, `unused-indexes`,
`table-stats`, `runtime`, `index-stats`, `dependencies`, `column-profiles`,
`value-samples`, `join-coverage`. `info` is the only one that connects to
nothing; `query`, `status` and the four statement-running `named-*` commands
use a live project, `named-connection` manages configuration instead, a
`partition --dry-run` renders from the dialect alone, and each introspection
name is a question defined in the package's `cli/introspect.py`.
There is no wrapping `introspect` command: the families are spelled directly.

## `info`: no database needed

`info` builds the dialect class and connects to nothing:

```bash
python -m rhosocial.activerecord.backend.impl.bigquery info
python -m rhosocial.activerecord.backend.impl.bigquery info -v
python -m rhosocial.activerecord.backend.impl.bigquery info -vv
python -m rhosocial.activerecord.backend.impl.bigquery info -o json
```

This is the entry point for "what does the framework believe this engine can
do". It answers the **capability surface**, not "what the project currently
has". The version it prints (`3.0.0`) is the backend's configured feature level;
BigQuery reports no server release over SQL, and the JSON says exactly that in
`database.version_source`.

### Reading the output

The command ends with a section like this:

```text
Capability Groups (support degree):
  73 groups (42 generic, 31 specific); 788 members: 487 reuse, 170 override, 131 proprietary; 301 answers differ from the shared vocabulary

  Shared vocabulary (generic layer)
    cte                                   2 members  (2 reuse)  yes=1 no=0
    ddl_column                           68 members  (68 reuse)  yes=0 no=0
    ...
  This backend's own vocabulary (specific layer)
    data_type                            51 members  (51 proprietary)  yes=28 no=0
    constraint                           50 members  (22 override, 28 proprietary)  yes=19 no=29
    introspection                        38 members  (25 override, 13 proprietary)  yes=11 no=3
    ...
```

The four counts are **provenance**, not switch values:

| Word | Means |
|------|-------|
| `reuse` | generic's implementation is in force |
| `override` | this backend replaced generic's |
| `proprietary` | vocabulary generic never declared — this engine's own |
| `absent` | nothing declares it |

The 31 specific groups are capability **domains**, not modules. Before the
domain-naming pass the specific layer held 19 groups, two of them catch-alls
(`bigquery:capabilities`, 59 members from a dozen domains, and
`bigquery:types`, 46); the pass split them one module per domain, moved the four
`ALTER TABLE` probes out of the composition skeleton, and left 31 groups, none
empty, with no `capabilities` / `types` / `mixins` / `dialect` group remaining.
The largest are `data_type` (51), `constraint` (50) and `introspection` (38).

Switches get their own tally, `yes=… no=…`. An `unresolved=…` entry means that
probe raised — usually an insufficient server version or a missing compile-time
extension, and **not** a refusal. This backend reports `unresolved=0` in every
group: its switches are declarations read from the dialect, and no probe here
asks a server, so there is nothing that can fail to answer.

`-v` appends the difference list: which `generic:` groups this backend has
rewritten, member by member, and which `bigquery:` groups are its own
vocabulary entirely. Here every generic member is `reuse`, so the list is
exactly the 31 `bigquery:` groups and their 301 members — the specific layer
and the differences are the same set.

### `-vv`: the diagnostic view

`-vv` adds a line per member with the **answer, the provenance, and the class
whose declaration is in force**:

```text
    advanced_grouping                     1 members  (1 proprietary)  yes=1 no=0
        supports_advanced_grouping               True         proprietary <- BigQueryAdvancedGroupingMixin
    cte                                   5 members  (4 override, 1 proprietary)  yes=3 no=1
        format_with_statement                    -            override   <- BigQueryCTEMixin
        supports_basic_cte                       True         override   <- BigQueryCTEMixin
        supports_cte                             True         proprietary <- BigQueryCTEMixin
        supports_materialized_cte                False        override   <- BigQueryCTEMixin
        supports_recursive_cte                   True         override   <- BigQueryCTEMixin
```

The column after `<-` is the one worth reading:

- provider is a **domain mixin** → normal; the answer belongs to the domain it is
  about. After the naming pass every `<-` in this backend names a mixin
  (`BigQueryCTEMixin`, `BigQueryAdvancedGroupingMixin`, `BigQueryConstraintMixin`,
  …); none is written on `BigQueryDialect` itself.
- provider is the **dialect class itself** → the answer was written in the
  composition skeleton, which is not a capability domain; a group usually
  disappears from the resolved surface when that happens.
- a switch shows `unresolved(…)` → it depends on the server, and must not be read
  as a refusal.

Note that `supports_basic_cte` and `supports_cte` are both declared by the same
mixin, yet one is `override` and the other `proprietary`: provenance is about the
vocabulary, not about which class wrote the line. Only `supports_basic_cte`
exists in the shared vocabulary; `supports_cte` is this backend's own spelling
of a related question.

### `-o json`

The same structure appears under the `capability_surface` key: `target`,
`dialect_class` (`BigQueryDialect`), `groups` and `differences` (both mappings
keyed by group name), `generic_groups`, `specific_groups` and `totals`.
Per-member detail is **not** carried by default — it repeats a fully-qualified
class name per member and dominates the payload — and is present only at `-vv`.
Measured on this backend, `info -o json` is 52,253 bytes (51 KB) and
`info -o json -vv` is 370,569 bytes (362 KB), about seven times larger. That gap
is the reason the default is a summary.

## `rich` is optional

With it installed the same command renders the protocol matrix and the
capability section as a styled report; without it, the same command emits JSON.
Both are correct outcomes rather than a degradation:

```bash
pip install rich          # if you want the table
```

When calling the CLI from a script, do not depend on the format — ask with
`-o json`.

This backend has one lesson worth recording here. The rich path once built its
console as `Console(..., ascii_only=...)`, an argument rich has never accepted,
so `info` raised `TypeError` whenever rich was installed. No run noticed, because
the test environment carried no rich and therefore always took the JSON branch.
The call is gone, and CI's `Rich rendering smoke` step installs rich and runs
the table tests, so the rendering path is now exercised on every push.
`--rich-ascii` switches table borders to ASCII for the introspection commands;
`info` accepts the flag but draws no tables, so it has no effect there.

## After connecting: the commands that use it

`info` reports what the **dialect class** answers; the JSON names it in
`capability_surface.dialect_class`. The commands below ask a live project a
question, so the server (or emulator) needs a connection.

`query` runs SQL from its positional argument, `-f/--file` or stdin. BigQuery
executes a multi-statement script as one job, so the SQL is passed through as
written. `named-expression`, `named-procedure`, `named-procedure-graph` and
`named-migration` take a Python qualified name and delegate to the shared
implementation the other backends use. `named-connection` lists, shows or
resolves a named connection and needs no connection of its own.

`status` reports the families BigQuery can answer rather than pretending it is
a traditional server. Its five types are `all` (the default), `config`,
`performance`, `storage` and `databases`. `config` is the client-side
connection configuration — BigQuery exposes no server variables, so the
report says that in each item's description rather than inventing a
`SHOW VARIABLES` equivalent. `performance` aggregates the project's
`INFORMATION_SCHEMA.JOBS_BY_PROJECT` rows for the last 24 hours (job count,
bytes processed and slot milliseconds); `storage` sums
`INFORMATION_SCHEMA.TABLE_STORAGE` for total and active logical bytes, and is
empty with the reason when no `--location` is configured, because the
documented region-qualified view is the only one this backend can address
without guessing a project's region. `databases` maps the project's datasets
onto the common database shape; users are not listed because a BigQuery user
is an IAM identity, not a catalog object.

The two aggregate statements were reviewed against the vendor documentation
and are rendered with the same `region-...` qualifier as the other regional
views. They have not been executed against a live project, so verify the
columns on the first run.

Connection settings come from flags or the environment: `--project`
(`BIGQUERY_PROJECT` or `GOOGLE_CLOUD_PROJECT`), `--dataset` (`BIGQUERY_DATASET`),
`--location` (`BIGQUERY_LOCATION`), `--credentials-path`
(`BIGQUERY_CREDENTIALS_PATH` or `GOOGLE_APPLICATION_CREDENTIALS`),
`--credentials-json` (`BIGQUERY_CREDENTIALS_JSON`) and `--api-endpoint`
(`BIGQUERY_API_ENDPOINT`, e.g. `http://localhost:9050` for the emulator).
`--use-async` and `--async` run the same commands through the async backend.
`--named-connection` names a connection from a Python module, and
`--conn-param KEY=VALUE` overrides its fields; a named connection takes
precedence over the explicit flags. Output is
`-o table` (default), `json`, `csv` or `tsv`, with `--rich-ascii` for borders.

Unlike `info`, none of these fabricates an answer. A run with an endpoint but no
credentials stops at connect — measured against a local emulator endpoint:

```text
Connection error: Failed to connect to BigQuery: Your default credentials were
not found. …
```

### The catalogue

```bash
python -m rhosocial.activerecord.backend.impl.bigquery database --project my-project -o json
python -m rhosocial.activerecord.backend.impl.bigquery datasets --project my-project -o json
python -m rhosocial.activerecord.backend.impl.bigquery tables \
  --project my-project --dataset my_dataset -o json
python -m rhosocial.activerecord.backend.impl.bigquery columns orders \
  --project my-project --dataset my_dataset -o json
python -m rhosocial.activerecord.backend.impl.bigquery routines \
  --project my-project --dataset my_dataset -o json
python -m rhosocial.activerecord.backend.impl.bigquery partitions orders \
  --project my-project --dataset my_dataset -o json
```

This reads `INFORMATION_SCHEMA`: which datasets, tables, views, columns and
routines really exist, and one table's partition scheme and partitions.
`database` is the project-level question (`@@project_id`); `--dataset` is the
schema every other question is scoped to, because the dataset is BigQuery's
schema level. It is a different question from the capability surface — the
surface says "which statements can I render", introspection says "what the
project actually holds".

Three families read the rows rather than the catalogue and scan the table, so
they are billed: `column-profiles`, `value-samples` and `join-coverage`. Five
more — `unused-indexes`, `table-stats`, `runtime`, `index-stats`,
`dependencies` — exist to be refused: the capability gate exits 2 with the
reason on stderr rather than printing an empty row, because "the project has no
such counters" and "this engine cannot report them" are different answers.

### `introspect_and_adapt()` and the order of questions

The general contract is: connect, adapt, then ask. A backend's
`introspect_and_adapt()` writes the connected server's version into the dialect,
and only afterwards do `supports_*()` answers describe **that server** rather
than the class's defaults.

This backend is the exception that proves the rule. Its
`BigQueryBackend.introspect_and_adapt()` is informational: it verifies the
client can see the configured dataset (or list one dataset), logs a failure
instead of raising, and leaves the dialect untouched — BigQuery's GoogleSQL
surface does not vary by server release. The CLI does not even call it; it
connects and asks the capability gate directly. Consequences:

- `info` is not a conservative offline guess. Its answers are the same ones a
  connected process gets, because there is no version to negotiate.
- "Connect, adapt, then ask" becomes, for this backend, "connect, then ask" —
  and the connecting is needed for the *introspection* questions, not to unlock
  version-gated switches. A switch that reads `unresolved(…)` offline will not
  become definite on connection; here none is unresolved to begin with.
- The printed `3.0.0` is a feature level the backend records, not a server
  version. `BigQueryDialect` accepts a `version` tuple, but no probe in this
  backend gates on it.

## The same implementation, from code

The CLI and your code use one kernel:

```python
from rhosocial.activerecord.backend.dialect import describe_dialect
from rhosocial.activerecord.backend.impl.bigquery.dialect import BigQueryDialect

surface = describe_dialect(BigQueryDialect())                               # summary
detailed = describe_dialect(BigQueryDialect(), include_member_detail=True)  # diagnostic
```

`describe_dialect` needs only the dialect class, never a connection — the same
reason `info` works offline. When `target` is omitted it is derived from the
dialect class' module, which is where the `bigquery:` group prefixes come from.

## See also

- **[Capability boundaries](introduction/capability_boundaries.md)** — what this
  dialect supports and what it refuses instead of emulating
- **[Database introspection](introspection/README.md)** — the questions behind
  the introspection families
- **[CLI usage](cli/README.md)** — connection flags and the other subcommands
- **[The Generic and Specific Layers](https://github.com/Rhosocial/python-activerecord/blob/main/docs/en_US/backend/capability-surface.md)** —
  groups, provenance states and composition strategies
