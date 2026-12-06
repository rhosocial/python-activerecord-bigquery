# tests/rhosocial/activerecord_bigquery_test/feature/backend/dialect/test_batch_limits_suggestion.py
"""BigQuery's static batch dimensions: the documented parameter ceiling."""

import pytest
from rhosocial.activerecord.backend.suggestion import BatchLimitsSuggestion
from rhosocial.activerecord.backend.suggestion.protocols import (
    BatchLimitsSuggestionSupport,
)

from rhosocial.activerecord.backend.impl.bigquery.dialect import BigQueryDialect


@pytest.fixture
def dialect():
    return BigQueryDialect()


class TestBigQueryBatchLimits:
    def test_the_declared_limit_is_the_documented_parameter_ceiling(self, dialect):
        """The answer carries GoogleSQL's 10,000-parameter cap and no row cap."""
        limits = dialect.suggest_batch_limits()

        assert limits == BatchLimitsSuggestion(
            max_parameters=10000, max_sql_length=1024 * 1024
        )
        assert limits.max_rows is None
        assert limits.default_rows is None

    def test_the_rendered_length_is_the_documented_character_count(self, dialect):
        """"Maximum SQL query character length", 1,024k with the quota page's
        k=1024 -- a count of characters, so the execution boundary can warn
        against it where no row cap could be derived."""
        assert dialect.suggest_batch_limits().max_sql_length == 1024 * 1024

    def test_the_suggestion_satisfies_the_support_protocol(self, dialect):
        assert isinstance(dialect, BatchLimitsSuggestionSupport)

    @pytest.mark.parametrize(
        ("parameters_per_row", "expected"),
        [
            (1, 10000),
            (3, 3333),
            (10000, 1),
            (10001, 0),
        ],
    )
    def test_rows_per_batch_divides_the_parameter_budget(
        self, dialect, parameters_per_row, expected
    ):
        """One row's share of the 10,000 parameters sets the row cap."""
        assert dialect.suggest_batch_limits().rows_per_batch(parameters_per_row) == expected

    def test_no_bound_parameters_leaves_the_batch_uncapped(self, dialect):
        """A statement that binds nothing has only row limits, and none are set."""
        assert dialect.suggest_batch_limits().rows_per_batch(0) is None
