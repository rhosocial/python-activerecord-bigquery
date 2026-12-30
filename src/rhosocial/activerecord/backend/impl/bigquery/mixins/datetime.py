# src/rhosocial/activerecord/backend/impl/bigquery/mixins/datetime.py
"""BigQuery's datetime-expression domain.

Two formatters, because GoogleSQL's ``DATE_DIFF`` / ``TIMESTAMP_DIFF`` take the
arguments in the opposite order to the portable spelling and count a week as
seven days. They lived in ``dql.py`` until the dialect refactor: that module
named a query domain but held this domain's members, so they resolved to
``bigquery:dql`` and the datetime domain had no group of its own.
"""
from typing import Tuple, TYPE_CHECKING

from rhosocial.activerecord.backend.dialect.exceptions import UnsupportedFeatureError

if TYPE_CHECKING:  # pragma: no cover
    from rhosocial.activerecord.backend.expression.functions import (
        DatetimeDiffExpression,
        SecondsBetweenExpression,
    )


class BigQueryDateTimeMixin:
    """BigQuery's datetime-difference spellings."""

    #: A container: two formatters, no capability probe. The datetime domain's
    #: switches (extract, trunc, interval ...) belong to the shared group.
    __capability_kind__ = "container"

    def format_datetime_diff_expression(self, expr: "DatetimeDiffExpression") -> Tuple[str, tuple]:
        """Format ``DATE_DIFF(end, start, part)``.

        BigQuery takes its arguments in the opposite order to everyone else --
        the end date first -- so a generic ``date_diff(unit, start, end)`` has
        to be swapped here or every call would measure the wrong span.

        The parts are not one-to-one either: BigQuery has no WEEK part, so a
        week is seven days, and MONTH/YEAR/QUARTER are the calendar ones rather
        than fixed spans.

        Args:
            expr: The expression carrying ``unit``, ``start`` and ``end``.

        Returns:
            A ``(sql, params)`` tuple.

        Raises:
            UnsupportedFeatureError: For a part BigQuery has no spelling for.
        """
        # The units the framework's IntervalUnit defines. BigQuery's DATE_DIFF
        # has more parts -- WEEKDAY, ISOWEEK, QUARTER -- but a caller cannot
        # name them here, so listing them would be a promise nobody can keep.
        parts = {
            "day": "DAY", "hour": "HOUR", "minute": "MINUTE",
            "second": "SECOND", "month": "MONTH", "year": "YEAR",
            # BigQuery has no week part; a week is exactly seven days.
            "week": None,
        }
        unit = expr.unit.value.lower()
        if unit not in parts:
            raise UnsupportedFeatureError(
                self.name,
                f"date_diff({unit})",
                "BigQuery DATE_DIFF supports year, month, week, day, hour, "
                "minute and second.",
            )
        part = parts[unit] or "DAY"
        start_sql, start_params = expr.start.to_sql()
        end_sql, end_params = expr.end.to_sql()
        if parts[unit] is None:
            sql = f"DATE_DIFF({end_sql}, {start_sql}, DAY) / 7"
        else:
            sql = (
                f"DATE_DIFF({end_sql}, {start_sql}, "
                f"{self.escape_sql_string(part)})"
            )
        return self.apply_alias(sql, end_params + start_params, expr)

    def format_seconds_between_expression(self, expr: "SecondsBetweenExpression") -> Tuple[str, tuple]:
        """Format signed seconds between two instants as ``TIMESTAMP_DIFF``.

        The node asks for ``end - start`` in seconds, signed and fractional.
        BigQuery's ``TIMESTAMP_DIFF`` answers a whole number of named units and
        keeps the direction in its sign, so the span is counted in
        milliseconds -- the unit this node counts in -- and divided by
        ``1000.0`` to turn the count into seconds. The decimal denominator
        keeps the division in floating point, which is what preserves the
        fraction: ``TIMESTAMP_DIFF(..., SECOND)`` alone would be a whole
        number, and a whole-second answer is wrong wherever a sub-second is
        present.

        ``TIMESTAMP_DIFF`` takes the **end** instant first, so the arguments
        are swapped relative to the generic ``start, end`` signature. That
        swap is also where the sign comes from: ``end`` before ``start``
        subtracts to a negative count, which the division carries through.

        Resolution is one millisecond. ``TIMESTAMP_DIFF`` counts whole
        milliseconds, so a span whose microseconds do not complete a
        millisecond loses that remainder; a caller needing the exact
        microsecond must ask the server for it directly rather than round-trip
        through this node.

        The operands must be ``TIMESTAMP`` values. GoogleSQL also has
        ``DATETIME_DIFF`` for its zoneless ``DATETIME`` type, but this node
        expresses an elapsed span between two instants, so ``TIMESTAMP_DIFF``
        is the one spelling; passing a ``DATETIME`` operand without a cast is
        a type error the server will report.

        Args:
            expr: The expression carrying ``start`` and ``end``.

        Returns:
            A ``(sql, params)`` tuple, with the end operand's parameters first
            because the end operand is written first.
        """
        start_sql, start_params = expr.start.to_sql()
        end_sql, end_params = expr.end.to_sql()
        sql = (
            f"TIMESTAMP_DIFF({end_sql}, {start_sql}, "
            f"{self.escape_sql_string('MILLISECOND')}) / 1000.0"
        )
        return self.apply_alias(sql, end_params + start_params, expr)


__all__ = ["BigQueryDateTimeMixin"]
