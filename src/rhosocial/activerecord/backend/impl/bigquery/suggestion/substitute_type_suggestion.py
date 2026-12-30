# src/rhosocial/activerecord/backend/impl/bigquery/suggestion/substitute_type_suggestion.py
"""BigQuery's substitute-type table: core concepts this backend stores otherwise."""

from rhosocial.activerecord.backend.suggestion.definitions.data_types import (
    SubstituteTypeEntry,
    SubstituteTypeRequest,
    SubstituteTypeSuggestion,
    substitute_type_answer,
)

__all__ = ["BigQuerySubstituteTypeSuggestionMixin"]

#: One immutable default: the request is frozen, so sharing it as a parameter
#: default is safe and the signature stays free of a call.
_DEFAULT_SUBSTITUTE_TYPE_REQUEST = SubstituteTypeRequest()


class BigQuerySubstituteTypeSuggestionMixin:
    """The mapping half of BigQuery's type-substitution answer."""

    def suggest_substitute_types(
        self, request: SubstituteTypeRequest = _DEFAULT_SUBSTITUTE_TYPE_REQUEST
    ) -> SubstituteTypeSuggestion:
        """Core types BigQuery stores some other way.

        BigQuery's type list is closed, documented and short, so most core
        concepts map onto one BigQuery type by name and are formatted by
        ``mixins/data_type.py``. These are the ones it does not have at all,
        named here so that a caller who declares one learns what this backend
        stores instead of being told only that the type is unsupported.

        ``binary`` / ``varbinary``
            BigQuery has exactly one byte-string type, ``BYTES``:
            variable-length, up to 8 MB. It has no fixed-length byte string at
            all, and the length it can declare is a *maximum* rather than a
            width — a ``BYTES(16)`` column holds at most 16 bytes and is
            neither blank-padded nor required to fill them. So a
            fixed-width column's padding behaviour does not exist here, which is
            why the fixed-length concept cannot be formatted at all, and why a
            declared length is not carried into either suggestion: an upper
            bound on a variable-length column is a property of the column, not
            of the type it was declared with. Both resolve to the unbounded
            byte string BigQuery does have.

        ``enum``
            BigQuery has no enum type, so a model declaring one would be told
            the type is unsupported with no route forward. The value is stored
            as ``STRING`` and constrained outside the type, so that is what the
            meaning becomes here.

        ``interval``
            BigQuery has no duration type. ``INTERVAL`` appears in its grammar
            only as the operand of date arithmetic — ``DATE_ADD(d, INTERVAL n
            DAY)`` — where ``n`` is an ``INT64`` count of one unit, and the
            functions that produce or consume a duration read and return that
            count. The unit belongs to the function rather than to the value,
            so no column type holds "a span"; what BigQuery stores is the count.

        ``uuid``
            BigQuery has no UUID type. A UUID is a 36-character canonical string
            in a ``STRING`` column and nothing at the type level checks the
            format, so the suggestion names the character type the identifier
            is held in.

        ``xml``
            BigQuery has no XML type. An XML document is stored as ``STRING``,
            with no schema validation and no XPath support beyond functions that
            parse the text on demand — which is exactly what unbounded text
            describes, so this is an accurate account of the storage rather than
            a compromise. BigQuery's ``JSON`` *is* a real type and is formatted
            by the data-type module, not suggested; XML stays a separate
            concept from it because the operations and the standard behind
            them differ.

        Types formatted there are deliberately absent: they already have a
        formatting path here, so there is nothing to suggest (suggested and
        supported keys are disjoint by contract).
        """
        # Imported lazily: the type classes live in core's expression layer and
        # ``mixins/data_type.py`` imports them too; keeping this module free of
        # a mixin import leaves the suggestion package acyclic.
        from rhosocial.activerecord.backend.expression.types import (
            BlobType,
            IntegerType,
            TextType,
            VarCharType,
        )

        classes = {
            "binary": BlobType,
            "varbinary": BlobType,
            "enum": VarCharType,
            "interval": IntegerType,
            "uuid": VarCharType,
            "xml": TextType,
        }
        mapping = {
            concept: SubstituteTypeEntry.for_concept(concept, substitute)
            for concept, substitute in classes.items()
        }
        return substitute_type_answer(mapping, request)
