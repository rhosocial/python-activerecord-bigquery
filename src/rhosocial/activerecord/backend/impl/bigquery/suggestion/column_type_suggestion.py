# src/rhosocial/activerecord/backend/impl/bigquery/suggestion/column_type_suggestion.py
"""Which column class BigQuery suggests for each common Python type.

This is BigQuery's answer to the framework-committed closed list the
:class:`~rhosocial.activerecord.backend.suggestion.protocols.ColumnTypeSuggestionSupport`
protocol names: ``bool``, ``int``, ``float``, ``decimal.Decimal``, ``str``,
``bytes``, ``bytearray``, ``datetime.date``, ``datetime.time``,
``AwareDatetime``, ``datetime.datetime``, ``datetime.timedelta``,
``uuid.UUID``, ``dict``, ``list``, ``tuple``, ``set``, ``frozenset``,
``enum.Enum``. Everything here is
a **column** decision -- what operations a value carries -- and none of it is a
storage decision: whether ``ARRAY<T>`` or ``JSON`` spells the column is the DDL
layer's separate answer (see
:class:`~rhosocial.activerecord.backend.impl.bigquery.mixins.data_type.BigQueryTypeSupportMixin`),
and this table never reads it.

The table itself is data and stays in
``rhosocial.activerecord.backend.impl.bigquery.mixins.column_type``; this module
owns the protocol answer and reads the table lazily inside the method, so the
suggestion package never imports the mixin package at import time.

Evidence level: 文档（待云验）
----------------------------
**Every cell is documentation-only.** No BigQuery instance was reachable
while this was written -- the emulator at ``localhost:9050`` is not running and
no cloud credentials exist -- so nothing here was measured. Each answer cites
the official page it rests on, and each claim that documentation *cannot* settle
is named as such rather than asserted. A ``待云验`` marker in a docstring means
"a scenario server run must confirm this before a caller relies on it"; the
contract tests assert the *declaration*, never the server's agreement with it.

Pages cited (all fetched 2026-10-09):

* ``operators`` -- https://cloud.google.com/bigquery/docs/reference/standard-sql/operators
* ``data-types`` -- https://cloud.google.com/bigquery/docs/reference/standard-sql/data-types
* ``ddl`` -- https://cloud.google.com/bigquery/docs/reference/standard-sql/data-definition-language
* ``query-syntax`` -- https://cloud.google.com/bigquery/docs/reference/standard-sql/query-syntax
* ``string_functions`` / ``array_functions`` / ``json_functions`` -- the
  corresponding pages under ``.../reference/standard-sql/``

What is *not* answered ``None``, and why that is not a hole
-----------------------------------------------------------
No entry here answers ``None``, and that is a finding rather than an omission.
``None`` is the protocol's last resort -- "this backend genuinely has no column
class for this value family" -- and the two ends that must refuse are Firebird
(``dict`` and ``list`` -- no JSON functions, no arrays at all) and MySQL < 5.7 /
MariaDB < 10.2 (``dict`` -- no JSON functions). BigQuery has a native
``ARRAY<T>`` and a documented ``JSON`` type, so it has nothing to refuse. A
``None`` here would state a limit this backend does not have, which is as wrong
as a missing key.

Three things are deliberately recorded as **not decided here**, because
answering them would be a ruling nobody has made:

* **``dict``: ``STRUCT`` versus ``JSON`` (议题 A).** Whether a structured value
  belongs to a ``STRUCT`` column class -- and whether that class belongs in core
  at all, the same question ClickHouse's ``Tuple`` / ``Map`` raise -- is
  undecided. BigQuery makes it harder rather than easier: ``STRUCT<T>`` and
  ``JSON`` are two documented types, neither marked Preview on the data-types
  page, with overlapping purpose, and their operation surfaces differ (a
  ``STRUCT`` is projected with ``expression.fieldname`` and has no path syntax;
  a ``JSON`` value is read with ``JSON_QUERY`` / ``JSON_VALUE`` and indexed by
  path). The cell answers
  :class:`~rhosocial.activerecord.backend.expression.column_types.JSONColumn`
  because BigQuery's ``JSON`` type is the one whose operations
  :class:`~rhosocial.activerecord.backend.expression.column_types.JSONColumn`
  already describes (``json_path``, ``json_value``, key existence, array length,
  validity) --
  **but the answer is provisional and will move if 议题 A rules otherwise.** The
  alternative is named in the cell comment so a reader is not left to guess it:
  a ``STRUCTColumn`` does not exist in core, and inventing one is the core-level
  decision 议题 A exists to make.
* **``tuple`` as a carrier for a heterogeneous value.** ``ARRAY<T>`` declares
  one element type, so a heterogeneous Python tuple has no native carrier on
  this backend other than ``STRUCT`` -- which is 议题 A again. ``tuple``
  answers :class:`~rhosocial.activerecord.backend.expression.column_types.ArrayColumn`
  because that is the protocol's
  agreed BigQuery row and because the permissive fallback it used to reach no
  longer exists, not because ``ARRAY<T>`` can hold mixed types. A one-dimensional
  ``ARRAY`` also cannot nest directly ("an array can't directly contain another
  array"), which this backend's array formatter refuses explicitly.
* **``RANGE<DATE|DATETIME|TIMESTAMP>`` (fix item #8).** Documented as
  ``RANGE<DATE>`` / ``RANGE<DATETIME>`` / ``RANGE<TIMESTAMP>`` on the data-types
  page, but the backend's introspection type parser (see
  :mod:`~rhosocial.activerecord.backend.impl.bigquery.introspection.type_parser`)
  cannot carry the parameterised form and
  raises ``InvalidTypeNameError`` (bare ``RANGE`` works, as a word-carrying
  ``CustomType``). That gap is the DataType layer's and stays open here; it is
  named so a reader does not read this table as covering it.

**What the enum cell cannot promise.** BigQuery has no ``CHECK`` constraint:
the ``CREATE TABLE`` grammar's ``constraint_definition`` admits only
``primary_key`` and ``foreign_key``, and both are documented as **unenforced**
("BigQuery only supports unenforced primary keys"). So a value outside the
Python enum is stored rather than refused -- the enum guarantee the protocol's
``§7`` list assumes has no rejection mechanism here. That is recorded rather
than narrowed: it is a fact about what the schema enforces, not about which
operations the value column carries.

Two formatting facts recorded here and **not** acted on, because formatting is
Phase 2b's:

* ``LENGTH`` is one name for two things on this backend -- characters on
  ``STRING`` (``CHAR_LENGTH`` is the explicit spelling) and bytes on ``BYTES``
  (``BYTE_LENGTH``) -- so a length operation must say which it means.
* ``NUMERIC`` and ``FLOAT64`` do not implicitly mix in arithmetic; the docs
  require an explicit cast. That is a formatting obligation on the numeric
  formatters, not a missing capability, so no operation is narrowed for it.
"""
from rhosocial.activerecord.backend.suggestion.definitions.column_types import (
    ColumnTypeEntry,
    ColumnTypeRequest,
    ColumnTypeSuggestion,
)
from rhosocial.activerecord.backend.suggestion.definitions.type_suggestion import (
    TypeFallback,
    type_property_reports,
)
from .specific_column_type_suggestion import BigQuerySpecificColumnTypeSuggestionMixin

__all__ = ["BigQueryColumnTypeSuggestionMixin"]

#: One immutable default: the request is frozen, so sharing it as a parameter
#: default is safe and the signature stays free of a call.
_DEFAULT_COLUMN_TYPE_REQUEST = ColumnTypeRequest()


class BigQueryColumnTypeSuggestionMixin(BigQuerySpecificColumnTypeSuggestionMixin):
    """BigQuery's answer to the column-type suggestion protocol.

    The rebuilt core declares no generic common-type table and no
    ``ColumnTypeMixin`` to sit behind this one, so this is a standalone mixin:
    :meth:`suggest_column_types` here is the answer the model layer reads for
    every framework-committed type, and the extra half is inherited from
    ``BigQuerySpecificColumnTypeSuggestionMixin`` -- empty, because this backend
    models no Python type of its own.

    Evidence level for the whole table is 文档（待云验） -- see the module
    docstring. Nothing there was measured against a server.
    """

    def suggest_column_types(
        self, request: ColumnTypeRequest = _DEFAULT_COLUMN_TYPE_REQUEST
    ) -> ColumnTypeSuggestion:
        """A fresh copy of :data:`BIGQUERY_COLUMN_TYPES`, one entry per key.

        Every entry of the protocol's framework-committed list is answered, and
        none is ``None``: BigQuery has a documented type for every value
        family, so the protocol's last resort never applies here. A key that a
        backend-owned table ever answers ``None`` becomes an explicit refusal
        instead of the old bare ``None``.
        """
        from ..mixins.column_type import BIGQUERY_COLUMN_TYPES

        entries = {}
        for python_type, column_class in BIGQUERY_COLUMN_TYPES.items():
            if column_class is None:
                entries[python_type] = ColumnTypeEntry.refused(
                    (TypeFallback.SUPPLY_DECLARATION, TypeFallback.TEXT_CARRIER),
                    "BigQuery has no column class for this annotation; supply "
                    "one with UseColumnType",
                )
            else:
                entries[python_type] = ColumnTypeEntry.valued(column_class)
        reports = type_property_reports(request.requested, request.requested)
        return ColumnTypeSuggestion.from_table(entries, request, reports)
