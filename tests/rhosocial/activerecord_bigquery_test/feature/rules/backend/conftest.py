# tests/rhosocial/activerecord_bigquery_test/feature/rules/backend/conftest.py
from __future__ import annotations

import importlib

import pytest

from rhosocial.activerecord.backend.impl.bigquery.expression_registry import (
    BIGQUERY_EXPRESSION_REGISTRY,
)
from rhosocial.activerecord.testsuite.feature.rules.backend.support import impl_root_of
from rhosocial.activerecord.testsuite.feature.rules.contracts.subject import (
    ExpressionSubject,
    Root,
)
from rhosocial.activerecord.testsuite.feature.rules.contracts.suggestion import (
    SuggestionSubject,
)

IMPL = "rhosocial.activerecord.backend.impl.bigquery"
PREFIX = "BigQuery"


@pytest.fixture
def subject() -> ExpressionSubject:
    """bigquery's namespace, described without spelling its root."""
    expression = importlib.import_module(f"{IMPL}.expression")
    root = impl_root_of(expression)
    return ExpressionSubject(
        label="bigquery",
        roots=(Root("bigquery", root, IMPL),),
        prefix=PREFIX,
        open_package_root=root,
        impl_module_prefix=IMPL,
    )


@pytest.fixture
def registry():
    """bigquery's frozen published expression table, as a value."""
    return BIGQUERY_EXPRESSION_REGISTRY


SUGGESTION_BASELINE = {
    "SUG-01": frozenset(
        {
            "create_table_layout_suggestion.py::state=actions",
        }
    ),
}


@pytest.fixture
def suggestion_subject() -> SuggestionSubject:
    """This backend's suggestion tree, described by its own package."""
    suggestion = importlib.import_module(f"{IMPL}.suggestion")
    backend = impl_root_of(suggestion)
    label = IMPL.rsplit(".", 1)[-1]
    return SuggestionSubject(label=label, roots=(Root(label, backend, IMPL),))


@pytest.fixture
def suggestion_baseline():
    """This backend's pinned suggestion-shape violations."""
    return SUGGESTION_BASELINE
