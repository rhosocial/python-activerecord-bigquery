"""BigQuery SQL dialect implementation."""
from typing import Any, Dict, Optional, Tuple

from rhosocial.activerecord.backend.dialect.base import SQLDialectBase
from rhosocial.activerecord.backend.dialect.mixins import (
    CTEMixin, WindowFunctionMixin, JSONMixin,
    ArrayMixin, ExplainMixin, MergeMixin,
    UpsertMixin, LateralJoinMixin, JoinMixin,
    ViewMixin, SchemaMixin, IndexMixin, TableMixin, ConstraintMixin,
    IntrospectionMixin, TruncateMixin,
    # Core generic mixins (backend-agnostic implementations)
    PredicateMixin, ExpressionMixin, DQLMixin, DMLMixin,
    SetOperationMixin, DateTimeMixin,
    DDLColumnMixin, ColumnAttributeMixin, DataTypeMixin, UserDefinedTypeMixin,
    DomainMixin, TransactionControlMixin, CollationMixin,
    # The two auto-increment mechanisms: BigQuery declares the parameterised
    # identity clause through BigQueryIdentityColumnMixin, and inherits
    # AutoIncrementColumnMixin so the parameterless AUTO_INCREMENT marker refuses
    # through its probe (False) rather than through a missing formatter.
    IdentityColumnMixin, AutoIncrementColumnMixin,
    RelationSourceMixin,
    # One format_<kind>_object per catalogue kind, all of them core's spelling,
    # and NamespaceMixin for the levels behind them. BigQuery overrides none.
    TableObjectMixin, ViewObjectMixin, MaterializedViewObjectMixin,
    ForeignTableObjectMixin, IndexObjectMixin, SequenceObjectMixin,
    TriggerObjectMixin, RoutineObjectMixin,
    TypeObjectMixin, SynonymObjectMixin,
    SchemaNameMixin, DatabaseNameMixin, PropertyGraphNameMixin,
    NamespaceMixin,
    # ``LPAD``/``RPAD``/``REPEAT`` are nodes with default formatters, and
    # BigQuery spells all three natively (string_functions: ``LPAD`` /
    # ``RPAD`` truncate at ``return_length`` and refuse a negative one or an
    # empty ``pattern``; ``REPEAT(original, repetitions)`` refuses a negative
    # count), so the shared defaults are the answer for those three and no
    # override is needed. ``TRIM`` differs and is overridden by
    # BigQueryTrimMixin (below) for the reason documented there.
    LpadMixin, RepeatMixin, RpadMixin,
)
from .mixins import (
    BigQueryStructMixin, BigQueryArrayMixin,
    BigQueryJSONMixin, BigQueryGeographyMixin,
    # New mixins from dialect.py split
    BigQueryTypeSupportMixin,
    # One module per capability domain. The module leaf is the group name the
    # capability resolver reads, so these replace BigQueryCapabilityMixin --
    # one class that carried a member from each of a dozen domains and therefore
    # resolved to a catch-all group named capabilities.
    BigQueryAdvancedGroupingMixin,
    BigQueryAutoIncrementMixin,
    BigQueryCTEMixin,
    BigQueryDateTimeMixin,
    BigQueryExplainMixin,
    BigQueryGeneratedColumnMixin,
    BigQueryJSONOperationsMixin,
    BigQueryMergeMixin,
    BigQueryPredicateMixin,
    BigQueryQualifyClauseMixin,
    BigQuerySetOperationMixin,
    BigQueryTableMixin,
    BigQueryTruncateMixin,
    BigQueryUpsertMixin,
    BigQueryViewMixin,
    BigQueryWindowMixin,
    # Suggestion hooks (no capability members, so they form no group).
    BigQueryFunctionSuggestionMixin,
    # Suggested data types: the DDL half of the same answer, ahead of
    # BigQueryTypeSupportMixin and the core DataTypeMixin it composes --
    # a table placed after the class that withholds it never wins.
    BigQueryDataTypeSuggestionsMixin,
    BigQueryCreateTableLayoutSuggestionMixin,
    BigQueryColumnReorderSuggestionMixin,
    BigQueryTableConstraintChangeSuggestionMixin,
    BigQueryTableIndexChangeSuggestionMixin,
    BigQueryPartitionSchemeChangeSuggestionMixin,
    BigQueryPartitionBuildSuggestionMixin,
    BigQueryPartitionAddSuggestionMixin,
    BigQueryPartitionDropSuggestionMixin,
    BigQueryPartitionRetentionSuggestionMixin,
    BigQueryPartitionTableDropSuggestionMixin,
    BigQueryPartitionRemovePartitioningSuggestionMixin,
    BigQueryPartitionSplitSuggestionMixin,
    BigQueryPartitionMergeSuggestionMixin,
    BigQueryCreateTableSuggestionMixin,
    BigQueryDropTableSuggestionMixin,
    BigQueryAlterTableSuggestionMixin,
    BigQueryTableReshapeSuggestionMixin,
    BigQueryDQLMixin,
    BigQuerySchemaMixin,
    BigQueryNamespaceMixin,
    BigQueryPartitionMixin,
    BigQueryDDLColumnMixin,
    # Constraint support switches, all declared locally and all read off the
    # official ``column_schema`` / ``constraint_definition`` / ``ALTER TABLE``
    # grammar (grammar-only: no BigQuery instance is reachable and the CI
    # emulator implements neither ALTER constraint statement).  Before this
    # mixin the backend declared none of them and inherited core's, whose
    # defaults say ``True`` for CHECK, UNIQUE, MATCH, DEFERRABLE and both
    # referential actions -- all of which BigQuery's grammar rejects.  Ahead of
    # core's ConstraintMixin and DDLColumnMixin so those defaults cannot answer.
    BigQueryConstraintMixin,
    BigQueryColumnTypeMixin,
    BigQueryIdentityColumnMixin,
    BigQueryIdentifierMixin,
    BigQueryIndexMixin,  # Before SQLDialectBase: overrides core's plain-index answers
    BigQueryMaterializedViewMixin,
    BigQueryRowAccessPolicyMixin,
    BigQuerySearchIndexMixin,
    BigQuerySnapshotTableMixin,
    BigQueryTableOptionsMixin,
    # Introspection: the capability probes and the format_* entries that
    # format the BigQuery introspection statements. It subclasses core's
    # IntrospectionMixin, so C3 requires it ahead of it in the base list.
    BigQueryIntrospectionMixin,
    # Transaction formatting owns the refusals for the lock-wait pair
    # (WAIT / NO WAIT) that BigQuery's grammar does not have; core's generic
    # formatter would drop them silently. Before TransactionControlMixin.
    BigQueryTransactionMixin,
    # TRIM is the one of the four string nodes BigQuery spells differently:
    # the direction lives in the function name, so BigQueryTrimMixin must
    # outrank core's TrimMixin in the MRO. LPAD, RPAD and REPEAT are the
    # shared spellings verbatim here, and BigQueryLiteralValueMixin follows
    # the same pattern (see its position below).
    BigQueryTrimMixin,
    BigQueryLiteralValueMixin,
)
from .suggestion import (
    BigQueryBatchLimitsSuggestionMixin,
    BigQueryDMLReturningSuggestionMixin,
    BigQueryGeneratedKeySuggestionMixin,
    BigQueryIndexSuggestionMixin,
    BigQueryUpsertSuggestionMixin,
)


class BigQueryDialect(
    # The bases below come in bundles: a backend mixin, then the core bundle
    # it stands in for. The backend's answer has to come first -- a mixin
    # placed after the class it overrides never wins -- so a new mixin goes
    # immediately before the core mixin it overrides, and the pairing is read
    # off the list. Two positions sit outside that pairing and are called out
    # where they occur: a mixin that overrides a method ``SQLDialectBase``
    # defines has to precede the base, and a mixin that subclasses a core
    # mixin has to precede it too (C3: a subclass precedes its base).
    # New BigQuery-specific mixins (BEFORE SQLDialectBase and generic mixins they override)
    # CREATE TABLE layout answer: assembled from the capability probes below
    # (supports_inline_index / supports_table_comment), both of which are
    # available on the fully constructed dialect regardless of ordering.
    BigQueryCreateTableLayoutSuggestionMixin,
    # Generated key: the client-supplied default (any) and the documented
    # identity clause for an explicit IDENTITY request. A plain class, so it
    # intercepts no __init__; AUTO_INCREMENT / SERIAL / SEQUENCE are refused
    # with the mechanisms this dialect does offer, never substituted.
    BigQueryGeneratedKeySuggestionMixin,
    # The INSERT-conflict policy: GoogleSQL has no ON CONFLICT clause, so the
    # upsert intent is refused and routed to a separate MERGE statement.
    BigQueryUpsertSuggestionMixin,
    # Partition lifecycle: BigQuery has no partition-level DDL, so only create
    # and table_drop carry a real mechanism; the rest answer explicit False.
    BigQueryPartitionBuildSuggestionMixin,
    BigQueryPartitionAddSuggestionMixin,
    BigQueryPartitionDropSuggestionMixin,
    BigQueryPartitionRetentionSuggestionMixin,
    BigQueryPartitionTableDropSuggestionMixin,
    BigQueryPartitionRemovePartitioningSuggestionMixin,
    BigQueryPartitionSplitSuggestionMixin,
    BigQueryPartitionMergeSuggestionMixin,
    BigQueryCreateTableSuggestionMixin,
    BigQueryDropTableSuggestionMixin,
    BigQueryAlterTableSuggestionMixin,
    # Table reshape: shadow create, batched INSERT ... SELECT copy and the
    # ALTER TABLE ... RENAME TO chain (one atomic rename for a new name, a
    # reported sequential window for a replace). A plain class, so it has no
    # __init__ to intercept and only reads the probes above.
    BigQueryTableReshapeSuggestionMixin,
    # Migration change points (the four minimal suggestion protocols). Plain
    # classes, so they intercept no __init__; the two actionable ones reuse
    # existing core statements and this backend's partition nodes, and the two
    # unsupported ones answer explicit False with the reason recorded in
    # suggestion/change_suggestions.py.
    BigQueryColumnReorderSuggestionMixin,
    BigQueryTableConstraintChangeSuggestionMixin,
    BigQueryTableIndexChangeSuggestionMixin,
    BigQueryPartitionSchemeChangeSuggestionMixin,
    # The capability answers, one module per domain. The module leaf is the
    # group name the capability resolver reads; the single
    # BigQueryCapabilityMixin that used to stand here carried a member from
    # each domain and so resolved to a catch-all group named capabilities.
    # All of these sit ahead of SQLDialectBase and of the core mixins whose
    # answers they replace; a member defined after the class it overrides never
    # wins the lookup. The table and view entries are the CREATE/DROP/ALTER
    # answers plus their formatters, the JSON entry is document access (the
    # native JSON *type* is in data_type.py), and explain.py is the whole
    # refusal family.
    BigQueryAdvancedGroupingMixin,
    BigQueryAutoIncrementMixin,
    BigQueryCTEMixin,
    BigQueryDateTimeMixin,
    BigQueryExplainMixin,
    BigQueryGeneratedColumnMixin,
    BigQueryJSONOperationsMixin,
    BigQueryMergeMixin,
    BigQueryPredicateMixin,
    BigQueryQualifyClauseMixin,
    BigQuerySetOperationMixin,
    BigQueryTableMixin,
    BigQueryTruncateMixin,
    BigQueryUpsertMixin,
    BigQueryViewMixin,
    BigQueryWindowMixin,
    # Suggestion hooks; a plain class, so it intercepts no __init__.
    BigQueryFunctionSuggestionMixin,
    # Batch dimensions: GoogleSQL's documented 10,000-parameter ceiling is a
    # hard count, so a multi-row INSERT is capped by the parameters one row
    # contributes. Before SQLDialectBase; overrides no core-declared member.
    BigQueryBatchLimitsSuggestionMixin,
    # Index families: SEARCH and VECTOR are the index kinds this dialect's
    # DDL reference documents, while its plain-index probes all answer False.
    # A suggestion hook; it overrides no core-declared member.
    BigQueryIndexSuggestionMixin,
    # Suggested data types: the DDL half of the type answer, ahead of
    # BigQueryTypeSupportMixin (whose core DataTypeMixin otherwise withholds
    # the table) so BigQuery's answers win the lookup.
    BigQueryDataTypeSuggestionsMixin,
    BigQueryTypeSupportMixin,
    UserDefinedTypeMixin,
    DomainMixin,
    BigQueryDQLMixin,
    BigQuerySchemaMixin,
    BigQueryDDLColumnMixin,
    # Constraint support switches. Ahead of core's ConstraintMixin and
    # DDLColumnMixin below: every constraint answer BigQuery gives is declared
    # in this package with the official grammar it rests on, so a moved core
    # default cannot silently become BigQuery's contract.  Several values
    # differ from those defaults -- CHECK, UNIQUE, MATCH, DEFERRABLE, ON DELETE,
    # ON UPDATE are all False here and True there.
    BigQueryConstraintMixin,
    # Identity is a parameterised column clause, so its spelling lives with the
    # column DDL mixin and ahead of core's IdentityColumnMixin. BigQuery's
    # grammar makes the option parentheses literal; the probes come from the
    # documented Preview feature.
    BigQueryIdentityColumnMixin,
    BigQueryIdentifierMixin,
    # Plain index DDL: BigQuery has none.  Every index probe answers False and
    # both statement formatters refuse by name; the SEARCH INDEX / AI INDEX
    # families are a different grammar and are not modelled.  Before
    # SQLDialectBase so core's IndexMixin answers cannot win.
    BigQueryIndexMixin,
    BigQueryMaterializedViewMixin,  # Before ViewMixin to override materialized view DDL
    # SEARCH INDEX / ROW ACCESS POLICY / SNAPSHOT TABLE: BQ-specific DDL
    # families with dedicated statement shapes and formatters.
    BigQuerySearchIndexMixin,
    BigQueryRowAccessPolicyMixin,
    BigQuerySnapshotTableMixin,
    # Table options: ALTER TABLE SET OPTIONS / UNSET OPTIONS. The mixin owns
    # the option catalogue and every value/capability refusal; it declares no
    # formatter name core also declares, so it only has to precede the base.
    BigQueryTableOptionsMixin,
    # Proprietary table-level PARTITION BY / CLUSTER BY.  It also inherits
    # core's PartitionMixin, so the PartitionSupport probes and the generic
    # partition-clause refusals travel with it.  Ahead of core's TableMixin so
    # the CREATE TABLE extension reaches core's formatter through super() and
    # can append the formatted clause.
    BigQueryPartitionMixin,
    # Transaction formatting: core's TransactionControlMixin drops the
    # lock-wait pair silently, so the refusals live here, ahead of it.
    BigQueryTransactionMixin,
    # TRIM is the one of the four string nodes BigQuery spells differently:
    # the direction lives in the function name, so this must outrank core's
    # TrimMixin, which appears in the generic block below. LPAD, RPAD and
    # REPEAT are the shared spellings verbatim here, so the generic mixins
    # answer for those three unchanged.
    BigQueryTrimMixin,
    # Value literals: BigQuery's spellings ahead of SQLDialectBase, whose
    # portable forms this dialect keeps for the kinds this grammar agrees
    # with. A mixin that overrides format_literal and is placed after the
    # class that defines it never wins the lookup, so this position is
    # structural rather than stylistic.
    BigQueryLiteralValueMixin,
    # The backend's one naming-side mixin: both levels formatted, and
    # validate_catalog_name narrowed, because a BigQuery path is
    # project.dataset.object and a project with no dataset is not a name.
    # Before core's NamespaceMixin: C3 linearisation gives the first name
    # priority, and moving this after NamespaceMixin would format every
    # BigQuery name unqualified and still produce well-formed SQL.
    BigQueryNamespaceMixin,
    SQLDialectBase,
    # Insert-return policy: BigQuery offers no RETURNING clause and no native
    # auto-increment; it can fill a single integer key itself and report that
    # immediately as a scalar, otherwise the answer is a follow-up read by a
    # known unique key inside the same multi-statement transaction, or an
    # explicit "none". This is the one suggestion hook that
    # subclasses a core protocol, and a protocol carries an __init__; placing
    # it after SQLDialectBase keeps the base constructor (and strict_validation)
    # authoritative. It overrides no member core declares, so no lookup
    # ordering is at stake beyond that.
    BigQueryDMLReturningSuggestionMixin,
    # Generic mixins
    CTEMixin, WindowFunctionMixin, JSONMixin,
    ArrayMixin, ExplainMixin, MergeMixin,
    UpsertMixin, LateralJoinMixin, JoinMixin,
    ViewMixin, SchemaMixin, IndexMixin, TableMixin, ConstraintMixin,
    # BigQuery's introspection answers ahead of the core mixin whose
    # format_* entries (and whose probes) they replace: a mixin placed after
    # the class it overrides never wins the lookup.
    BigQueryIntrospectionMixin,
    IntrospectionMixin, TruncateMixin,
    PredicateMixin, ExpressionMixin, DQLMixin, DMLMixin,
    SetOperationMixin, DateTimeMixin,
    # ColumnAttributeMixin owns core's singular format_column_attribute after
    # the DDL-column refactor. BigQuery's BigQueryDDLColumnMixin overrides it
    # and calls super() for the non-collation case, so the base implementation
    # must sit after it in the MRO. AR-layer attributes are translated by the
    # deriver (base.derivation) before reaching the dialect; the deprecated
    # translate_ar_attribute is no longer part of this path.
    DDLColumnMixin, ColumnAttributeMixin, DataTypeMixin,
    TransactionControlMixin, CollationMixin,
    # LPAD/RPAD/REPEAT are the three of the four string nodes BigQuery spells
    # natively, so the shared defaults are the answer for them unchanged;
    # TRIM is the one with a local override above.
    LpadMixin, RepeatMixin, RpadMixin,
    # The two auto-increment mechanisms. BigQueryIdentityColumnMixin (above)
    # owns the identity spelling and its probes; core's IdentityColumnMixin
    # keeps the protocol in the MRO, and AutoIncrementColumnMixin supplies the
    # parameterless AUTO_INCREMENT formatter, whose probe answers False here.
    IdentityColumnMixin, AutoIncrementColumnMixin,
    # The FROM side of a named object. BigQuery has no time-travel clause, so
    # the branch of format_named_relation that would need a temporal formatter
    # is never taken and TemporalTableMixin stays off the dialect.
    RelationSourceMixin,
    # Column types. BigQueryColumnTypeMixin (from .mixins, above) states the
    # whole eighteen-entry table: the rebuilt core declares no generic
    # common-type table to compose behind it, so this is the answer the model
    # layer reads and it may move as a unit without disturbing the order
    # around it.
    BigQueryColumnTypeMixin,
    # One format_<kind>_object per catalogue kind, all of them core's spelling,
    # and NamespaceMixin for the levels behind them. BigQuery overrides none.
    TableObjectMixin, ViewObjectMixin, MaterializedViewObjectMixin,
    ForeignTableObjectMixin, IndexObjectMixin, SequenceObjectMixin,
    TriggerObjectMixin, RoutineObjectMixin,
    TypeObjectMixin, SynonymObjectMixin,
    SchemaNameMixin, DatabaseNameMixin, PropertyGraphNameMixin,
    NamespaceMixin,
    BigQueryStructMixin, BigQueryArrayMixin,
    BigQueryJSONMixin, BigQueryGeographyMixin,
):
    def __init__(
        self,
        version: Tuple[int, ...] = (3, 0, 0),
        default_dataset: Optional[str] = None,
        **kwargs,
    ):
        super().__init__(**kwargs)
        self.version = version
        # A backend created for one dataset hands that dataset here so relations
        # named without a schema format qualified; see
        # ``BigQueryNamespaceMixin.format_qualified_name``.
        self.default_dataset = default_dataset

    def get_parameter_placeholder(self, position: int = 0) -> str:
        """BigQuery Standard SQL uses ``?`` positional bind markers."""
        return "?"

    def escape_sql_string(self, value: str) -> str:
        """GoogleSQL's string escaping: backslashes, not quote doubling.

        The base helper doubles single quotes, which is the SQL-standard
        convention. GoogleSQL documents the backslash escape ``\\'`` for a
        single quote -- and, because backslashes introduce escape sequences
        there at all, a literal backslash must itself become ``\\\\`` --
        while quote doubling appears nowhere in its escape table (lexical
        structure and syntax: "Escape sequences for string and bytes
        literals"; not server-verified, read 2026-10-17). The backslash is
        escaped first, then the quote, so neither can eat the other's
        escape. This is the dialect-wide policy: every inline string this
        dialect formats goes through it.
        """
        return value.replace("\\", "\\\\").replace("'", "\\'")

    def get_type_mappings(self) -> Dict[str, Any]:
        return {
            "INTEGER": "INT64",
            "TEXT": "STRING",
            "REAL": "FLOAT64",
            "BOOLEAN": "BOOL",
            "TIMESTAMP": "TIMESTAMP",
            "DATE": "DATE",
            "DECIMAL": "BIGNUMERIC",
        }

    # -- CREATE TABLE diff (the ALTER TABLE probes core consults) -------------
    #
    # The four probes are not declared here. A member declared on this class
    # resolves to ``bigquery:dialect`` -- the composition skeleton, which names
    # no capability domain -- so they live in ``mixins/ddl_table.py`` with the
    # rest of the table-DDL answers. The composed dialect reads them exactly as
    # before; only the provider (and therefore the group) moved.

