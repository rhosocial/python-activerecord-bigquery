# tests/rhosocial/activerecord_bigquery_test/feature/backend/dialect/test_collection_suggestion_verdict.py
"""Collection suggestions distinguish listed, unlisted and unpublished.

The table answers one question -- "which member does this backend suggest for
this key" -- and the verdict says why a key has no member. A key that is
missing from a published table is ``unlisted``; a key looked up in an
unpublished table is ``unpublished``, not a missing member. Reading the second
as the first is what makes an unpublished answer look like a suggestion the
backend simply does not carry.

The BigQuery answers are ordinary published tables, so their members are
``listed`` and a type the backend does not commit to is ``unlisted``.
"""

import pytest
from rhosocial.activerecord.backend.suggestion import (
    ColumnTypeSuggestion,
    DataAdapterSuggestion,
    DataTypeSuggestion,
    SpecificColumnTypeSuggestion,
    SpecificDataTypeSuggestion,
    SubstituteTypeSuggestion,
)

from rhosocial.activerecord.backend.impl.bigquery.dialect import BigQueryDialect


@pytest.fixture
def dialect():
    return BigQueryDialect()


def test_a_published_table_lists_members_and_reports_absent_ones():
    suggestion = ColumnTypeSuggestion({int: object, float: None})
    assert suggestion.published is True
    assert suggestion.verdict(int) == "listed"
    assert suggestion.verdict(float) == "unlisted"
    assert suggestion.verdict(str) == "unlisted"


def test_an_unpublished_table_is_a_third_verdict():
    suggestion = ColumnTypeSuggestion({}, published=False)
    assert suggestion.published is False
    assert suggestion.verdict(int) == "unpublished"


def test_specific_and_substitute_tables_share_the_verdict_vocabulary():
    specific_column = SpecificColumnTypeSuggestion({int: object})
    assert specific_column.verdict(int) == "listed"
    assert specific_column.verdict(str) == "unlisted"

    data_type = DataTypeSuggestion({int: object}, published=False)
    assert data_type.verdict(int) == "unpublished"

    specific_data = SpecificDataTypeSuggestion({int: object})
    assert specific_data.verdict(int) == "listed"
    assert specific_data.verdict(str) == "unlisted"

    substitute = SubstituteTypeSuggestion({"json": dict})
    assert substitute.verdict("json") == "listed"
    assert substitute.verdict("array") == "unlisted"

    adapters = DataAdapterSuggestion({int: (object, int)})
    assert adapters.verdict(int) == "listed"
    assert adapters.verdict(str) == "unlisted"


def test_bigquery_answers_are_published_tables(dialect):
    assert dialect.suggest_column_types().published is True
    assert dialect.suggest_data_types().published is True


def test_a_published_bigquery_table_lists_its_member_and_unlists_others(dialect):
    columns = dialect.suggest_column_types()
    assert columns.verdict(str) == "listed"
    assert columns.verdict(complex) == "unlisted"

    data_types = dialect.suggest_data_types()
    assert data_types.verdict(int) == "listed"
    assert data_types.verdict(complex) == "unlisted"
