#!/usr/bin/env python3
# tools/commit_policy.py
"""Commit policy: one author, one signer, no co-authors.

The policy runs at commit time through two git hooks, split where git
itself splits the two facts:

* ``pre-commit`` (``--hook``) refuses the commit when the configured
  identity is not the canonical one, or when GPG signing is not enabled
  with the canonical key.
* ``commit-msg`` (``--message-file PATH``) refuses the commit when the
  message carries a ``Co-authored-by:`` trailer -- a co-author is a
  second committer in everything but the git field. This check cannot
  live in pre-commit: git writes COMMIT_EDITMSG only after pre-commit
  runs, so the message half must read the file the hook is handed.

``--range A..B`` audits an existing range for records (it is what a
one-off sweep over old branches uses); commits authored before
``POLICY_SINCE`` only warn.

The canonical identity is a constant: a policy that can be reconfigured
per checkout is not a policy. Change the constant and this file together.
"""
from __future__ import annotations

import subprocess
import sys
from datetime import datetime, timezone

POLICY_NAME = "zhao vistart"
POLICY_EMAIL = "vistart@rho.social"
POLICY_KEY = "A56B3E01430C6353"
#: Commits authored before this instant are grandfathered (warn only).
POLICY_SINCE = datetime(2026, 12, 5, 13, 5, tzinfo=timezone.utc)

#: ``git log`` writes this as the RS control character; the format string needs
#: the escape spelling, the parsing needs the byte itself.
_GIT_SEP = "%x1e"
_SEP = "\x1e"
_FIELDS = _GIT_SEP.join(["%H", "%an", "%ae", "%aI", "%cn", "%ce", "%cI", "%GK", "%G?", "%B"])


def _git(*args: str) -> tuple[int, str]:
    """Run git, return (returncode, stdout). stderr is not swallowed."""
    out = subprocess.run(
        ["git", *args], capture_output=True, text=True, encoding="utf-8"
    )
    return out.returncode, out.stdout or ""


def _fail(msg: str) -> None:
    print(f"commit-policy: {msg}", file=sys.stderr)


# ---------------------------------------------------------------- hook modes
def hook_identity_mode() -> int:
    """pre-commit half: identity and signing configuration."""
    rc, name = _git("config", "user.name")
    if rc != 0 or not name.strip():
        _fail("git config user.name is unset; set it to the canonical committer")
        return 1
    name = name.strip()
    rc, email = _git("config", "user.email")
    if rc != 0 or not email.strip():
        _fail("git config user.email is unset; set it to the canonical committer")
        return 1
    email = email.strip()
    if (name, email) != (POLICY_NAME, POLICY_EMAIL):
        _fail(
            f"committer identity is {name!r} <{email}>; "
            f"this repository commits as {POLICY_NAME!r} <{POLICY_EMAIL}> "
            "(git config user.name / user.email)"
        )
        return 1

    rc, key = _git("config", "user.signingkey")
    key = key.strip() if rc == 0 else ""
    if key != POLICY_KEY:
        _fail(
            f"signing key is {key!r}; this repository signs with {POLICY_KEY} "
            "(git config user.signingkey)"
        )
        return 1

    rc, signed = _git("config", "--bool", "commit.gpgsign")
    if rc != 0 or signed.strip() != "true":
        _fail("GPG signing is disabled; this repository requires commit.gpgsign=true")
        return 1
    return 0


def hook_message_mode(message_file: str | None) -> int:
    """commit-msg half: the message itself (git writes it after pre-commit).

    ``pre-commit`` runs before ``COMMIT_EDITMSG`` holds the new message, so
    the message check lives in the ``commit-msg`` hook, which receives the
    finished message file as its argument.
    """
    path = message_file
    if path is None:
        rc, resolved = _git("rev-parse", "--git-path", "COMMIT_EDITMSG")
        path = resolved.strip() if rc == 0 else ""
    try:
        with open(path, encoding="utf-8") as handle:
            message = handle.read()
    except OSError:
        message = ""
    if "co-authored-by:" in message.lower():
        _fail("the commit message carries a Co-authored-by trailer; a commit has exactly one author here")
        return 1
    return 0


# ---------------------------------------------------------------- range mode
def _parse_instant(text: str) -> datetime | None:
    try:
        return datetime.fromisoformat(text)
    except ValueError:
        return None


def range_mode(rng: str) -> int:
    proc = subprocess.run(
        ["git", "log", "-z", "--reverse", f"--format={_FIELDS}", *rng.split()],
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    if proc.returncode != 0:
        _fail(f"git log failed for range {rng!r}: {(proc.stderr or '').strip()}")
        return 1
    records = [r for r in (proc.stdout or "").split("\x00") if r.strip()]
    if not records:
        print(f"commit-policy: {rng} introduces no commits")
        return 0

    failures = 0
    warnings = 0
    for record in records:
        parts = record.split(_SEP)
        if len(parts) < 10:
            continue
        sha, an, ae, aI, cn, ce, cI, gk, gstat, body = parts[:10]
        short = sha[:9]
        authored = _parse_instant(aI) or _parse_instant(cI)
        grandfathered = authored is not None and authored < POLICY_SINCE

        def violation(msg: str) -> None:
            nonlocal failures, warnings
            if grandfathered:
                warnings += 1
                print(f"commit-policy: {short}: {msg} (pre-policy commit, warn only)")
            else:
                failures += 1
                _fail(f"{short}: {msg}")

        if an != POLICY_NAME or ae != POLICY_EMAIL:
            violation(f"author is {an!r} <{ae}>, not {POLICY_NAME!r} <{POLICY_EMAIL}>")
        if cn != POLICY_NAME or ce != POLICY_EMAIL:
            violation(f"committer is {cn!r} <{ce}>, not {POLICY_NAME!r} <{POLICY_EMAIL}>")
        if gstat not in ("G", "U"):
            violation(f"commit is not validly signed (status {gstat!r})")
        if gk.strip() != POLICY_KEY:
            violation(f"signed with key {gk!r}, not {POLICY_KEY}")
        if "co-authored-by:" in body.lower():
            violation("message carries a Co-authored-by trailer")

    if failures:
        _fail(f"{failures} policy violation(s) in {rng}")
        return 1
    print(f"commit-policy: {rng} clean ({warnings} pre-policy warning(s))")
    return 0


def main(argv: list[str]) -> int:
    if argv == ["--hook"]:
        # pre-commit: identity and signing configuration
        return hook_identity_mode()
    if len(argv) == 2 and argv[0] == "--message-file":
        # commit-msg: the finished message (git writes it after pre-commit)
        return hook_message_mode(argv[1])
    if len(argv) == 2 and argv[0] == "--range":
        return range_mode(argv[1])
    print(__doc__)
    return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))