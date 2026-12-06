# tests/rhosocial/activerecord_bigquery_test/feature/backend/ddl/test_bigquery_partition_pruning_suggestion.py
"""BigQuery's answer to whether a query will prune its partitions.

The decision tree, over declaration facts alone:

* a partition key column constrained with an equality or a range -- a
  predicate over the partitioning column itself -- reports ``USED``;
* a key column constrained with another shape (a function of the partition
  column, or the ingestion-time pseudo-column) reports ``NOT_USED`` with
  ``SUPPLY_KEY_COLUMN``, naming the declared partition column;
* no key column constrained reports ``NOT_USED`` with ``SUPPLY_RANGE`` for a
  range partitioning and ``SUPPLY_EQUALITY`` for a time-unit one -- and when
  the table declares ``require_partition_filter`` the reason records that
  the engine refuses an unfiltered query, because the table option is a gate
  the advice reports, not a refusal it invents;
* no key column constrained and no declared strategy word reports
  ``UNKNOWN``, the honest answer, never a guess dressed as ``USED``.

``CLUSTER BY`` is a separate layout axis and receives no verdict: the request
carries no clustering fact, so no branch of the tree can depend on one. The
last test pins that separation.
"""

import pytest
from rhosocial.activerecord.backend.suggestion.definitions import (
    ConstraintKind,
    PartitionPruningFallback,
    PartitionPruningRequest,
    PartitionStrategy,
    PruningVerdict,
)
from rhosocial.activerecord.backend.suggestion.protocols import (
    PartitionPruningSuggestionSupport,
)

from rhosocial.activerecord.backend.impl.bigquery.dialect import BigQueryDialect


@pytest.fixture
def dialect():
    return BigQueryDialect()


def _request(**facts):
    """A pruning request; ``key_columns`` is the one fact every branch reads."""
    facts.setdefault("key_columns", ("created_day",))
    return PartitionPruningRequest(**facts)


#: Declared strategy word, the fallback kind that prunes its partitioning.
#: A range partitioning (integer range, ``RANGE_BUCKET``) is pruned by a range
#: over the column; a time-unit column partitioning is pruned by an equality
#: selecting exactly one time unit's partition.
UNCONSTRAINED_ALTERNATIVES = [
    (PartitionStrategy.RANGE, PartitionPruningFallback.SUPPLY_RANGE),
    (PartitionStrategy.RANGE_COLUMNS, PartitionPruningFallback.SUPPLY_RANGE),
    (PartitionStrategy.EXPRESSION, PartitionPruningFallback.SUPPLY_EQUALITY),
]


def test_protocol_is_satisfied(dialect):
    assert isinstance(dialect, PartitionPruningSuggestionSupport)


@pytest.mark.parametrize(
    "kind", [ConstraintKind.EQUALITY, ConstraintKind.RANGE], ids=["equality", "range"]
)
def test_a_pruning_predicate_on_the_key_column_is_used(dialect, kind):
    suggestion = dialect.suggest_partition_pruning(
        _request(
            strategy=PartitionStrategy.EXPRESSION,
            constrained=("created_day",),
            constraint_kinds={"created_day": kind},
        )
    )
    assert suggestion.verdict is PruningVerdict.USED
    assert suggestion.alternatives == ()
    assert suggestion.reason == ""


def test_the_constraint_kind_decides_not_the_strategy(dialect):
    """An equality prunes an integer-range partitioning just as a range does.

    BigQuery's two column-partitioning forms both prune on either shape over
    the column, so the declared strategy word selects the fallback kind a
    not-used answer names; it never re-reads a verdict the constraint shape
    already decided.
    """
    suggestion = dialect.suggest_partition_pruning(
        _request(
            strategy=PartitionStrategy.RANGE,
            constrained=("created_day",),
            constraint_kinds={"created_day": ConstraintKind.EQUALITY},
        )
    )
    assert suggestion.verdict is PruningVerdict.USED


def test_one_pruning_predicate_answers_for_the_whole_statement(dialect):
    """A second key column constrained with another shape changes nothing.

    The tree reads whether *a* partition key column is constrained with a
    pruning shape; the other column's shape is its own answer, not this
    verdict's.
    """
    suggestion = dialect.suggest_partition_pruning(
        _request(
            strategy=PartitionStrategy.EXPRESSION,
            constrained=("created_day", "shard"),
            constraint_kinds={
                "created_day": ConstraintKind.OTHER,
                "shard": ConstraintKind.RANGE,
            },
        )
    )
    assert suggestion.verdict is PruningVerdict.USED


@pytest.mark.parametrize("constrained", ["shard", "_PARTITIONTIME"])
def test_a_non_pruning_shape_names_the_declared_column(dialect, constrained):
    """A function of the partition column, or the pseudo-column, is not it.

    The verdict addresses the layout, so the route is the key column itself
    and the reason names the declared partition column the statement should
    have constrained.
    """
    suggestion = dialect.suggest_partition_pruning(
        _request(
            strategy=PartitionStrategy.EXPRESSION,
            constrained=(constrained,),
            constraint_kinds={constrained: ConstraintKind.OTHER},
        )
    )
    assert suggestion.verdict is PruningVerdict.NOT_USED
    assert suggestion.alternatives == (PartitionPruningFallback.SUPPLY_KEY_COLUMN,)
    assert "created_day" in suggestion.reason
    assert constrained in suggestion.reason


@pytest.mark.parametrize(
    "strategy,alternative", UNCONSTRAINED_ALTERNATIVES, ids=["range", "columns", "time-unit"]
)
def test_unconstrained_advises_the_shape_for_the_partition_type(dialect, strategy, alternative):
    suggestion = dialect.suggest_partition_pruning(
        _request(strategy=strategy, constrained=(), constraint_kinds={})
    )
    assert suggestion.verdict is PruningVerdict.NOT_USED
    assert suggestion.alternatives == (alternative,)
    assert "created_day" in suggestion.reason
    assert "every partition" in suggestion.reason


@pytest.mark.parametrize(
    "strategy,alternative", UNCONSTRAINED_ALTERNATIVES, ids=["range", "columns", "time-unit"]
)
def test_required_filter_is_reported_as_the_gate_it_is(dialect, strategy, alternative):
    """The table option is a fact the advice reports, never a refusal it makes.

    BigQuery refuses an unfiltered query against a table that declares
    ``require_partition_filter``, so the reason records that refusal beside
    the ordinary one -- and the verdict stays ``NOT_USED``, an answer the
    caller may warn about, not an exception the advice raises.
    """
    suggestion = dialect.suggest_partition_pruning(
        _request(strategy=strategy, constrained=(), constraint_kinds={}, required_filter=True)
    )
    assert suggestion.verdict is PruningVerdict.NOT_USED
    assert suggestion.alternatives == (alternative,)
    assert "require_partition_filter" in suggestion.reason
    assert "refuses an unfiltered query" in suggestion.reason


def test_without_the_gate_the_reason_stays_the_ordinary_one(dialect):
    """A table that declares no filter requirement gets no gate sentence."""
    suggestion = dialect.suggest_partition_pruning(
        _request(
            strategy=PartitionStrategy.EXPRESSION,
            constrained=(),
            constraint_kinds={},
            required_filter=False,
        )
    )
    assert suggestion.verdict is PruningVerdict.NOT_USED
    assert "require_partition_filter" not in suggestion.reason
    assert "every partition" in suggestion.reason


def test_no_strategy_word_is_unknown_not_used(dialect):
    """Which predicate would prune cannot be known without the declaration.

    ``UNKNOWN`` is the honest answer, and it carries no to-do list: the only
    alternative a caller could act on needs the strategy word that is
    missing.
    """
    suggestion = dialect.suggest_partition_pruning(
        _request(strategy=None, constrained=(), constraint_kinds={})
    )
    assert suggestion.verdict is PruningVerdict.UNKNOWN
    assert suggestion.alternatives == ()


@pytest.mark.parametrize(
    "kind,verdict",
    [
        (ConstraintKind.EQUALITY, PruningVerdict.USED),
        (ConstraintKind.OTHER, PruningVerdict.NOT_USED),
    ],
    ids=["equality", "other"],
)
def test_the_constrained_columns_answer_before_the_strategy_is_read(dialect, kind, verdict):
    """A statement that already constrains a key column decides its own verdict.

    The strategy word is read only to name the route when no key column is
    constrained; a request that lacks it still gets the verdict its
    constrained columns state.
    """
    suggestion = dialect.suggest_partition_pruning(
        _request(
            strategy=None, constrained=("created_day",), constraint_kinds={"created_day": kind}
        )
    )
    assert suggestion.verdict is verdict


def test_clustering_is_not_a_pruning_fact():
    """``CLUSTER BY`` is a separate layout axis and gets no verdict here.

    Clustering narrows the blocks a pruned query reads; it never makes an
    unfiltered query read less data. The request carries no clustering field,
    so no branch of the decision tree can depend on one.
    """
    fields = {field.name for field in PartitionPruningRequest.__dataclass_fields__.values()}
    assert not any("cluster" in name for name in fields)
