# Contributing to rhosocial-activerecord-bigquery

`rhosocial-activerecord-bigquery` is the BigQuery backend for `rhosocial-activerecord`. It is maintained
by the rhosocial team, and **we do not accept external pull requests** — neither
code nor documentation. The core library, the nine official backends, and the
shared testsuite are maintained together as one controlled system.

Pull request creation is restricted by GitHub to repository collaborators
(`pull_request_creation_policy: collaborators_only`). Forking remains allowed
under the Apache License 2.0.

## Discussions first

Most reports start in
[GitHub Discussions](https://github.com/rhosocial/python-activerecord-bigquery/discussions), not in
the issue tracker. Use Discussions to:

- ask whether a behavior is a BigQuery backend defect, and get help reproducing it;
- propose a BigQuery-specific feature;
- ask a usage question.

A maintainer moves a discussion into an issue when the item is confirmed and
actionable, or asks you to open an issue. Issues are working items, not a
general-purpose inbox. If an issue is opened too early, it may be converted back
to a discussion.

## Where to go

| You want to... | Where |
|---|---|
| Report a suspected BigQuery defect, or get help confirming one | Start a **General** discussion. |
| Report a confirmed, reproducible BigQuery defect | Open a **Bug Report** in this repository. |
| Request a BigQuery-specific feature | Start an **Ideas** discussion. |
| Report a core library defect or request a cross-backend feature | Open an issue in [`python-activerecord`](https://github.com/rhosocial/python-activerecord/issues). |
| Request a database backend that is not supported yet | Start an **Ideas & Feedback** discussion in the core repository. |
| Propose a new or adjusted shared test case | Start a discussion in [`python-activerecord-testsuite`](https://github.com/rhosocial/python-activerecord-testsuite/discussions). |
| Report a security vulnerability | Follow [SECURITY.md](SECURITY.md). Do **not** open a public issue or discussion. |
| Ask a usage question | Start a **Q&A** discussion. |

The full scope, routing rules, and out-of-scope list are in
[ISSUES.md](ISSUES.md). Please read it before opening an issue.

All participation in this project is governed by the
[Code of Conduct](CODE_OF_CONDUCT.md).

## Pull requests

- External pull requests are not accepted. GitHub will not let an account
  without write access create one.
- We do not review, merge, or endorse third-party forks. You are free to fork
  and modify the code under the Apache License 2.0, but a fork is an independent
  project.
- Do not publish a fork under the `rhosocial-activerecord*` package names, and
  do not use the rhosocial name or logo in a way that suggests endorsement.
- Code or patches pasted into an issue or discussion are treated as suggestions,
  not as contributions intended for inclusion.
- Members of the rhosocial organization with write access to the repository
  follow the normal internal branch/PR workflow. See the core
  [`.claude/version_control.md`](https://github.com/rhosocial/python-activerecord/blob/main/.claude/version_control.md)
  and
  [`.claude/testing.md`](https://github.com/rhosocial/python-activerecord/blob/main/.claude/testing.md).

## Before you open an issue

1. Confirm the item is actionable: a reproducible BigQuery defect, or an accepted
   BigQuery-specific feature.
2. Search existing issues and discussions.
3. Reproduce on the latest release or the current release branch.
4. Confirm the problem is specific to this backend. Core and cross-backend
   behavior belongs in the core repository.
5. Provide a minimal, self-contained reproduction.
6. Include the versions listed in the template.
7. Link the discussion where the item was confirmed, or write
   `maintainer-created` if a maintainer asked you to file it directly.
8. Remove credentials, tokens, and other secrets.
9. Use English, or include an English translation.

## What happens after you file

Issues are triaged on a best-effort basis. We may ask for more information,
transfer the issue to the correct repository, convert it back to a discussion,
or close it as out of scope. We do not commit to a response time, and opening an
issue does not guarantee that a change will be made.

## Security

Please report security vulnerabilities privately through the repository's
**Security** tab. See [SECURITY.md](SECURITY.md) for details. Never include
exploit details in a public issue or discussion.

## Supporting the project

- Star the repository and share it with others.
- Report reproducible defects and well-scoped feature requests.
- Sponsor the project through
  [GitHub Sponsors](https://github.com/sponsors/rhosocial) or
  [Open Collective](https://opencollective.com/rhosocial-activerecord).

Thank you for respecting the project's contribution model.
