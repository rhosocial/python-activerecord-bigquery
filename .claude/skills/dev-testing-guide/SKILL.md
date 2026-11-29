---
name: dev-testing-guide
description: Interactive guide for running rhosocial-activerecord tests. Asks which of the four test classes, how the environment was prepared, and what parallelism to use, then gives the exact commands. Covers environment checks, scope and budget, the coverage gate, failure handling, version matrix, temp databases, the dev wrapper, and building your own CI on a fork.
license: MIT
compatibility: opencode
metadata:
  category: testing
  level: intermediate
  audience: developers
  order: 5
  prerequisites:
    - dev-backend-development
---

# Testing Guide

Guide one test run at a time. **Ask before running anything:**

1. **Which test class?** formal verification, functional verification,
   benchmark, or backend-only.
2. **How was the environment prepared?** virtualenv, `PYTHONPATH`, testsuite
   dependency, and database drivers. If the user has not prepared it, walk
   through §2 first.
3. **What parallelism?** serial, or opt-in parallel with a chosen worker count
   (§4).

Only after those answers are known should you produce commands. Do not pick a
class or a worker count on the user's behalf.

## 1. The four test classes

| Class | Location | What it checks | Who runs it |
|---|---|---|---|
| **Formal verification** | `tests/rhosocial/activerecord_bigquery_test/feature/rules/` | naming, kinds, declaration, layering, capability, layout — rules about test code and engine structure | core and every backend |
| **Functional verification** | `feature/` except `rules/` and `backend/` — `basic`, `query`, `cte`, `setop`, `query_integration`, `mixins`, `cli`, `adapters`, `ddl`, … | framework behavior that must hold on any backend; shared contracts imported through bridges | every backend |
| **Benchmark** | `tests/benchmark/` (`crud`, `relation`, `activerecord_bulk`, `backend`) | performance/load workloads, provider-backed | optional |
| **Backend-only** | `tests/rhosocial/activerecord_bigquery_test/feature/backend/` | dialect SQL, driver behavior, type adapters, connections; `dummy` needs no database | the backend's own maintainers |

Formal verification and backend-only tests are not interchangeable. The first
judges whether code obeys a contract; the second judges how one database is
actually driven.

## 2. Ask how the environment was prepared

A backend is not standalone: it depends on core (`python-activerecord`) and on
the shared testsuite. Both must come from **local paths**, not PyPI — extras
only name bare packages, and a published release may be older than the branch
being developed against. A mismatch usually appears as a missing module or a
dependency-resolution conflict, not as a clear error.

A usable environment needs:

- a virtualenv (`.venv3.14` by default), created with `py -3.14 -m venv
  .venv3.14` on Windows or `python3.14 -m venv .venv3.14` on POSIX;
- core installed editable **first**, then the backend itself, then testsuite —
  installing the backend before core can pull an older core from the index and
  fail on version floors;
- `PYTHONPATH` containing **both** `src` and `tests` — the `tests` half makes
  `providers/registry.py` importable; without it collection fails;
- the database driver for this backend;
- `pytest-benchmark`, only for the benchmark class, from dev requirements.

Paths depend on where the work happens:

| Location | core | testsuite |
|---|---|---|
| repository root | `../python-activerecord` | `../python-activerecord-testsuite` |
| `.worktree/<branch>/` | `../../../python-activerecord/.worktree/<branch>` | `../../../python-activerecord-testsuite` |

A worktree is three levels below the organisation directory. A wrong depth
does not fail parsing — it reports "Distribution not found". Resolve the path
before installing.

Ask which shell is actually in use — Windows 11 + PowerShell 7, Ubuntu, or
macOS — and give commands for that shell, never for all three at once.

```bash
# Ubuntu / macOS (bash), from a worktree
python3.14 -m venv .venv3.14
source .venv3.14/bin/activate
export PYTHONPATH=src:tests
python -m pip install -e ../../../python-activerecord/.worktree/<branch>
python -m pip install -e ".[test,dev]"
python -m pip install -e ../../../python-activerecord-testsuite
```

```powershell
# Windows 11 / PowerShell 7, from a worktree
py -3.14 -m venv .venv3.14
.\.venv3.14\Scripts\Activate.ps1
$env:PYTHONPATH="src;tests"
# worktree venvs are uv-managed and have no pip:
uv pip install --python .venv3.14 -e ../../../python-activerecord/.worktree/<branch>
uv pip install --python .venv3.14 -e ".[test,dev]"
uv pip install --python .venv3.14 -e ../../../python-activerecord-testsuite
```

Substitute the real branch and paths. If the user has not prepared the
environment, give the right block and wait. Do not silently work around a
missing driver by stubbing it.

Health check, platform-neutral:

```bash
python -m pytest --collect-only -q
```

On Windows, `./scripts/dev.ps1 doctor` performs the same checks and resolves
the virtualenv and `PYTHONPATH` for you (§6).

### Database environment

Local and CI runs use the emulator declared in
`tests/config/bigquery_scenarios.yaml` (an HTTP endpoint such as
`http://localhost:9050`). Start it before the suite; it is the only scenario
that can actually connect in those runs. If you add a real-GCP scenario, give
it real credentials and disable anonymous access — the emulator cannot
represent every production behaviour, so a green emulator run is not proof
that the SQL works on BigQuery. Prefer a real instance for final validation.

## 3. Scope and budget — suggestions, not limits

Ask the user how much to run. All of these are valid choices:

- the whole tree, or just one feature topic / subdirectory;
- a time budget — 180 seconds is a useful default for an interactive task, but
  a dedicated run may have no limit at all;
- an import check or `--collect-only` first, or straight to execution.

Offer the directed-directory + 180-second option as a **recommendation** for an
interactive session, not as a rule. A user with a fast machine or a deliberately
long run may want the full suite uncapped; honour that choice without argument.

Whatever the choice, do not turn a failing full run into a retry with `-x` or
`-k` and call that a fix — that is still a full-suite attempt in disguise.

### Staged tracking when failures are dispersed

`-x` is useful for a single failure. With failures spread across several
topics it becomes a trap: every fix forces a fresh full run, and each retry
replays all the tests that already passed. The cost compounds.

When failures are dispersed, switch to staged tracking:

1. Treat each feature topic / subdirectory as a unit.
2. Run one unit at a time; use `-x` only inside that unit.
3. Keep a short ledger of units that passed. A green unit is not run again
   merely because another unit failed.
4. After a fix, re-run only the unit that failed plus any unit whose covered
   code the fix touched. Everything else stays green and untouched.
5. When a fix touches shared code, invalidate the units that depend on it —
   decide by what the code covers, not by guesswork.

This is a progress strategy, distinct from the minimum parallel unit (§4):
that rule says how one directory may run in parallel; staged tracking says
which directories still need running at all.

Tell the user which units are green and which remain, so the next run is a
deliberate choice rather than a reflex.

## 4. Ask about parallelism

Parallel is supported but **opt-in**. Two rules decide it:

- never parallelize without the testsuite plugin loaded — shared SQLite
  connections and temp files collide otherwise;
- parallel runs must use `--dist=loadgroup`, because a test directory is the
  minimum parallel unit: one directory = one database = one declaration. Any
  other distribution is a `UsageError`.

Ask the user for a worker count; `-n 4` is the working local default. On
Windows with pooled DB scenarios, add `--db-pool-size 0` (slot locking uses
POSIX-only `fcntl`).

## 5. Commands by class

Commands are written as single platform-neutral lines. Run them in the shell
already in use — bash on Ubuntu/macOS, PowerShell 7 on Windows. Do not add a
line-continuation character: Windows uses a backtick, POSIX uses a backslash,
and neither is needed here.

```bash
# formal verification
python -m pytest -q -p no:warnings -n 4 --dist=loadgroup tests/rhosocial/activerecord_bigquery_test/feature/rules

# functional verification — pick the topic the change touches
python -m pytest -q -p no:warnings -n 4 --dist=loadgroup tests/rhosocial/activerecord_bigquery_test/feature/basic

# benchmark (optional) — addopts excludes it by default, so opt in explicitly
python -m pytest -q tests/benchmark -m benchmark
# quick functional check without timing
python -m pytest -q tests/benchmark -m benchmark --benchmark-disable

# backend-only
python -m pytest -q -p no:warnings -n 4 --dist=loadgroup tests/rhosocial/activerecord_bigquery_test/feature/backend
```

Paths below are this repository's own (`tests/rhosocial/activerecord_bigquery_test/feature/...`).

## 6. The dev wrapper (Windows only)

`scripts/dev.ps1` resolves the virtualenv, sets `PYTHONPATH`, and streams output
verbatim. Tests are serial by default; `-Parallel` mirrors CI. Ubuntu and macOS
have no equivalent wrapper — set `PYTHONPATH` as in §2 and run §5's commands
directly.

```powershell
./scripts/dev.ps1 doctor
./scripts/dev.ps1 test                       # serial
./scripts/dev.ps1 test -Parallel             # -n auto --dist=loadgroup
./scripts/dev.ps1 test <path> -k <expr>
./scripts/dev.ps1 cov -Parallel
```

Prefer it on Windows; it removes the two most common setup mistakes.

## 7. Coverage gate

CI holds the SQLite expression / dialect / mixins layer at **100% line and
branch coverage**. A local pass on the broader suite does not guarantee it.
Reproduce the gate before claiming a change is clean:

```bash
python -m pytest tests/rhosocial/activerecord_bigquery_test/feature/backend/sqlite -q -p no:warnings --cov=rhosocial.activerecord.backend.impl.sqlite.dialect --cov=rhosocial.activerecord.backend.impl.sqlite.expression --cov=rhosocial.activerecord.backend.impl.sqlite.mixins --cov-branch --cov-fail-under=100 --cov-report=term-missing
```

New lazy re-export code and new DDL branches must be covered, not just imported.

## 8. Failure handling and output discipline

- Show the complete, unfiltered output — do not pipe through `grep`, `head`, or
  `tail` when reporting a run.
- Read the short failure summary first; one root cause often explains a matrix
  of failed jobs.
- A refusal that names a missing capability is correct behavior, not a failure
  to "fix" by changing the test.
- Do not change a test's assertion to match new behavior until you have decided
  which contract is authoritative. State the decision explicitly.
- A check that was not run cannot have passed.

## 9. Python version matrix and free-threaded builds

Supported interpreters span 3.8–3.15, including free-threaded 3.13t / 3.14t.
Fixtures that use newer syntax are versioned modules selected by `__requires_python__`
and `resolve()`; the test does not branch on the interpreter. When a failure
appears only on one interpreter, check which fixture variant it loaded before
changing code.

Free-threaded builds expose races hidden by the GIL. If a failure is
version-specific, reproduce on that interpreter rather than reasoning from the
GIL-enabled run.

## 10. Temporary databases and pre-submit checks

File-based SQLite scenarios leave `test_activerecord_*.sqlite` in the system
temp dir after an interrupted run; clean them up:

```bash
# Ubuntu / macOS
find /tmp -name "test_activerecord_*.sqlite" -delete
```

```powershell
# Windows 11 / PowerShell 7
Get-ChildItem -Path $env:TEMP -Name "test_activerecord_*.sqlite" | Remove-Item
```

Before submitting: run the directed tests the change touches, the formal rules
for the affected subject, and the coverage gate. Add a changelog fragment when
the change is user-visible. Do not submit on the strength of a green CI you did
not trigger for this commit.

## 11. You cannot use our CI — build your own

Our CI belongs to this organisation; a fork or a downstream user cannot rely on
it to validate their branch. Fork the repository and configure your own GitHub
Actions workflow. A useful workflow runs, on push and pull request:

1. environment setup and `doctor`;
2. formal verification (`feature/rules`);
3. functional verification for the topics you touch;
4. backend-only tests for your backend;
5. the coverage gate where applicable;
6. benchmarks on a schedule or on demand, not on every commit.

Keep the same `PYTHONPATH`, plugin, and `--dist=loadgroup` requirements locally
and in the workflow — a workflow that runs a different command shape is not
testing the same thing.
