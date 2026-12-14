# tests/rhosocial/activerecord_bigquery_test/feature/backend/dialect/test_collection_suggestion_verdict.py
"""Collection suggestions answer one question per key: what did you decide?

The table answers "which member does this backend suggest for this key" and
``verdict`` projects the entry's ``(status, state)`` pair. A key that is missing
from the table is ``satisfied/absent`` -- no decision was needed -- never a
refusal. BigQuery's tables are complete for the framework keys, so a member is
listed and a type the backend does not commit to is absent.
"""

import pytest
from rhosocial.activerecord.backend.expression.types import IntegerType
from rhosocial.activerecord.backend.suggestion import (
    ColumnTypeEntry,
    ColumnTypeSuggestion,
    DataAdapterEntry,
    DataAdapterSuggestion,
    DataTypeEntry,
    DataTypeSuggestion,
    SpecificColumnTypeSuggestion,
    SpecificDataTypeSuggestion,
    SubstituteTypeEntry,
    SubstituteTypeSuggestion,
    SuggestionAnswerStatus,
    SuggestionValueState,
)

from rhosocial.activerecord.backend.impl.bigquery.dialect import BigQueryDialect

_ABSENT = (SuggestionAnswerStatus.SATISFIED, SuggestionValueState.ABSENT)
_VALUED = (SuggestionAnswerStatus.SATISFIED, SuggestionValueState.VALUED)


@pytest.fixture
def dialect():
    return BigQueryDialect()


def test_a_column_table_lists_members_and_reports_absent_ones():
    suggestion = ColumnTypeSuggestion.from_table(
        {
            int: ColumnTypeEntry.valued(object),
            float: ColumnTypeEntry.absent(),
        }
    )
    assert suggestion.verdict(int) == _VALUED
    assert suggestion.verdict(float) == _ABSENT
    assert suggestion.verdict(str) == _ABSENT


def test_specific_and_substitute_tables_share_the_verdict_vocabulary():
    specific_column = SpecificColumnTypeSuggestion.from_table({int: ColumnTypeEntry.valued(object)})
    assert specific_column.verdict(int) == _VALUED
    assert specific_column.verdict(str) == _ABSENT

    data_type = DataTypeSuggestion(
        SuggestionAnswerStatus.SATISFIED,
        SuggestionValueState.VALUED,
        {int: DataTypeEntry.valued(IntegerType())},
    )
    assert data_type.verdict(int) == _VALUED
    assert data_type.verdict(str) == _ABSENT

    specific_data = SpecificDataTypeSuggestion(
        SuggestionAnswerStatus.SATISFIED,
        SuggestionValueState.VALUED,
        {int: DataTypeEntry.valued(IntegerType())},
    )
    assert specific_data.verdict(int) == _VALUED
    assert specific_data.verdict(str) == _ABSENT

    substitute = SubstituteTypeSuggestion(
        SuggestionAnswerStatus.SATISFIED,
        SuggestionValueState.VALUED,
        {"json": SubstituteTypeEntry.for_concept("json", dict)},
    )
    assert substitute.verdict("json") == _VALUED
    assert substitute.verdict("array") == _ABSENT

    adapters = DataAdapterSuggestion(
        SuggestionAnswerStatus.SATISFIED,
        SuggestionValueState.VALUED,
        {int: DataAdapterEntry.valued(object(), int)},
    )
    assert adapters.verdict(int) == _VALUED
    assert adapters.verdict(str) == _ABSENT


def test_bigquery_answers_are_non_empty_tables(dialect):
    assert dialect.suggest_column_types().table
    assert dialect.suggest_data_types().table


def test_a_bigquery_table_lists_its_member_and_unlists_others(dialect):
    columns = dialect.suggest_column_types()
    assert columns.verdict(str) == _VALUED
    assert columns.verdict(complex) == _ABSENT

    data_types = dialect.suggest_data_types()
    assert data_types.verdict(int) == _VALUED
    assert data_types.verdict(complex) == _ABSENT
