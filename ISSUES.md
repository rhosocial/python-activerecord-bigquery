# Issue Policy

This document defines what can be reported in `python-activerecord-bigquery` and where. The same
policy applies across the rhosocial-activerecord series; each repository
carries its own copy with repository-specific routing.

## Discussions first

The issue tracker is for confirmed, actionable work. Start with
[Discussions](https://github.com/rhosocial/python-activerecord-bigquery/discussions):

- suspected BigQuery defects and debugging help → **General**;
- BigQuery-specific feature ideas → **Ideas**;
- usage questions → **Q&A**.

A maintainer converts a discussion into an issue when the item is confirmed and
in scope, or asks the reporter to open one with the matching form. An issue that
turns out to be premature may be converted back to a discussion. Security
reports never go through Discussions.

## Accepted categories

| Category | Starts in | Becomes an issue when |
|---|---|---|
| Backend-specific defect | **General** discussion if suspected; **Bug Report** directly if already reproducible | reproduced and specific to this backend |
| Backend-specific feature | **Ideas** discussion | accepted for design |
| Core defect or cross-backend feature | core repository | never here |
| New backend request | core **Ideas & Feedback** discussion | never here |
| Test case request | testsuite Discussions | never here |
| Security vulnerability | private advisory | never public |

## 1. Backend defects

A defect is a reproducible behavior that contradicts documented or expected
behavior in a supported release. If you can reproduce it on the latest release
and provide a minimal reproduction, open a **Bug Report** directly. If you are
not sure whether it is a BigQuery backend defect, start a **General** discussion
first. Good reports include:

- the affected component and `rhosocial-activerecord-bigquery` version;
- the `rhosocial-activerecord` core version;
- the BigQuery server version;
- the Python driver (google-cloud-bigquery) and its version;
- Python and operating system;
- a minimal, self-contained reproduction (model, schema, data, query);
- expected and actual behavior;
- the full traceback and, when relevant, the generated SQL;
- whether the behavior is a regression, and in which version it last worked.

Route by owner:

- core library, built-in SQLite, cross-backend behavior, documentation →
  [`python-activerecord`](https://github.com/rhosocial/python-activerecord/issues);
- testsuite package, plugin, or harness →
  [`python-activerecord-testsuite`](https://github.com/rhosocial/python-activerecord-testsuite/issues);
- another database backend → that backend's repository.

Do not use the public issue tracker or Discussions for security
vulnerabilities.

## 2. Backend-specific feature requests

Start an **Ideas** discussion. A maintainer asks you to open a **Feature
Request** when the proposal is accepted for design. A feature request belongs
here only when it is specific to the BigQuery backend, for example dialect support,
driver integration, type adapters, or a BigQuery-specific DDL capability. Include:

- the problem and the use case;
- the proposed API, including both synchronous and asynchronous forms where
  applicable;
- the SQL or dialect feature it relies on, and which BigQuery versions and driver
  versions support it;
- alternatives you considered;
- whether it can be delivered in a backward-compatible release;
- whether it also requires a core library change. If it does, the core part is
  a core feature request, not a backend feature request.

Cross-backend features belong in the core repository. A request for a new
database backend belongs in the core repository's **Ideas & Feedback**
discussion.

## Out of scope

The issue tracker is not for:

- items that are still at the discussion stage — use Discussions;
- core library defects or cross-backend features (use the core repository);
- new database backend requests (use the core repository);
- test case requests or testsuite defects (use the testsuite repository);
- defects in another backend (use that backend's repository);
- usage questions, installation help, or debugging your application;
- third-party integration problems;
- code review, consulting, or architecture advice for forks;
- pull requests, including documentation pull requests;
- security vulnerabilities (use [SECURITY.md](SECURITY.md));
- requests for other language ports (Go, Rust, TypeScript) — those are separate
  projects.

## Before you submit

1. Confirm the item is confirmed and actionable.
2. Search existing issues and discussions.
3. Reproduce on the latest release or the current release branch.
4. Confirm the problem is specific to this backend and not to the core library
   or the testsuite.
5. Use the matching issue form; blank issues are disabled.
6. Link the discussion where the item was confirmed, or write
   `maintainer-created`.
7. Remove credentials, tokens, and other secrets.
8. Use English, or include an English translation.

## Triage and outcomes

Issues are triaged on a best-effort basis. We may:

- ask for more information;
- transfer the issue to the repository that owns the component;
- convert it back to a discussion if it is not yet confirmed;
- close it as out of scope or as a duplicate.

There is no service-level agreement. Opening an issue does not guarantee that a
change will be made.

Closing an out-of-scope, duplicate, or unactionable issue is scope management,
not a Code of Conduct enforcement action. Conduct is governed separately by
[CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md).

## Templates

- [Bug Report](https://github.com/rhosocial/python-activerecord-bigquery/issues/new?template=01-bug.yml)
- [Feature Request](https://github.com/rhosocial/python-activerecord-bigquery/issues/new?template=02-feature.yml)
- [Test Case Request](https://github.com/rhosocial/python-activerecord-testsuite/issues/new?template=02-test-case.yml)
- [General discussion](https://github.com/rhosocial/python-activerecord-bigquery/discussions/new?category=general)
- [Ideas discussion](https://github.com/rhosocial/python-activerecord-bigquery/discussions/new?category=ideas)
