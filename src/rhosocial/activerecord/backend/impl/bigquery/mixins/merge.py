# src/rhosocial/activerecord/backend/impl/bigquery/mixins/merge.py
"""BigQuery's MERGE domain.

``MERGE`` is a statement in GoogleSQL; this mixin declares it and formats the
GoogleSQL branch shapes, which differ from the portable SQL:2008 form in two
places:

* ``WHEN NOT MATCHED`` is spelled ``WHEN NOT MATCHED BY TARGET``;
* an INSERT branch with no column list is ``THEN INSERT ROW``.

GoogleSQL also has a ``WHEN NOT MATCHED BY SOURCE`` branch and no
``DO NOTHING`` action.
"""
from typing import List, Tuple, TYPE_CHECKING

from rhosocial.activerecord.backend.expression.objects import Table
from rhosocial.activerecord.backend.expression.statements import MergeActionType

if TYPE_CHECKING:  # pragma: no cover
    from rhosocial.activerecord.backend.expression.statements import MergeStatement


class BigQueryMergeMixin:
    """BigQuery's MERGE answers and GoogleSQL formatting."""

    #: No group-level gate of its own: the MERGE formatter and its gate
    #: validator live in the shared ``merge_statement`` group. This class keeps
    #: the backend's legacy total answer.
    __capability_gate__ = False

    def supports_merge(self) -> bool:
        return True

    def supports_merge_statement(self) -> bool:
        """GoogleSQL has MERGE."""
        return True

    def supports_merge_do_nothing(self) -> bool:
        """False: GoogleSQL's WHEN branches act; there is no DO NOTHING."""
        return False

    def supports_merge_when_not_matched_by_source(self) -> bool:
        """GoogleSQL has the WHEN NOT MATCHED BY SOURCE branch."""
        return True

    def format_merge_statement(self, expr: "MergeStatement") -> Tuple[str, tuple]:
        """Format MERGE using GoogleSQL's branch spellings.

        Raises:
            TypeError: ``expr.target_table`` is not a Table.
            UnsupportedFeatureError: MERGE is unavailable, DO NOTHING was
                requested, or an action is illegal in its branch.
            ValueError: no WHEN clause was supplied.
        """
        if not isinstance(expr.target_table, Table):
            raise TypeError(
                f"MergeStatement.target_table must be a Table, "
                f"got {type(expr.target_table).__name__}"
            )
        self.validate_merge_statement_gate(expr)
        if (
            not expr.when_matched
            and not expr.when_not_matched
            and not expr.when_not_matched_by_source
        ):
            raise ValueError("MERGE requires at least one WHEN clause.")

        all_params: List[object] = []
        target_sql, target_params = expr.target_table.to_sql()
        all_params.extend(target_params)
        source_sql, source_params = expr.source.to_sql()
        all_params.extend(source_params)
        on_sql, on_params = expr.on_condition.to_sql()
        all_params.extend(on_params)

        parts = [f"MERGE INTO {target_sql}", f"USING {source_sql}", f"ON {on_sql}"]

        branches = (
            (expr.when_matched, "WHEN MATCHED"),
            (expr.when_not_matched, "WHEN NOT MATCHED BY TARGET"),
            (expr.when_not_matched_by_source, "WHEN NOT MATCHED BY SOURCE"),
        )
        for actions, head in branches:
            for action in actions:
                self.validate_merge_action_branch(action)
                self.validate_merge_action_assignments(action)
                if action.action_type is MergeActionType.DO_NOTHING:
                    self.validate_merge_do_nothing(action)

                branch = head
                if action.condition is not None:
                    cond_sql, cond_params = action.condition.to_sql()
                    branch += f" AND {cond_sql}"
                    all_params.extend(cond_params)

                if action.action_type is MergeActionType.UPDATE:
                    assignments = []
                    for col, value_expr in action.assignments.items():
                        value_sql, value_params = value_expr.to_sql()
                        assignments.append(
                            f"{self.format_identifier(col)} = {value_sql}"
                        )
                        all_params.extend(value_params)
                    branch += f" THEN UPDATE SET {', '.join(assignments)}"
                elif action.action_type is MergeActionType.DELETE:
                    branch += " THEN DELETE"
                elif action.action_type is MergeActionType.INSERT:
                    if not action.assignments:
                        branch += " THEN INSERT ROW"
                    else:
                        insert_cols, insert_vals = [], []
                        for col, value_expr in action.assignments.items():
                            insert_cols.append(self.format_identifier(col))
                            value_sql, value_params = value_expr.to_sql()
                            insert_vals.append(value_sql)
                            all_params.extend(value_params)
                        branch += (
                            f" THEN INSERT ({', '.join(insert_cols)}) "
                            f"VALUES ({', '.join(insert_vals)})"
                        )
                parts.append(branch)

        return " ".join(parts), tuple(all_params)


__all__ = ["BigQueryMergeMixin"]
