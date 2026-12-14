# src/rhosocial/activerecord/backend/impl/bigquery/suggestion/data_adapter_suggestion.py
"""BigQuery's adapter-suggestion answer: portable defaults plus driver pairs.

The reusable portable table (``PORTABLE_TYPE_MAPPINGS``) is the base; the pairs
below are this backend's own answers and replace the portable entry for the
same Python type. The neutral families are carried as text here (``STRING``),
because the BigQuery client binds a ``str`` scalar natively and the emulator's
column set has no array/dict transport for them beyond the explicit adapters.

The answer lives in the fixed suggestion namespace; both backend classes inherit
it, so the sync and async backends answer from the same code.
"""
from rhosocial.activerecord.backend.suggestion.definitions.data_adapters import (
    DataAdapterEntry,
    DataAdapterRequest,
    DataAdapterSuggestion,
    data_adapter_answer,
)
from rhosocial.activerecord.backend.suggestion.definitions.type_suggestion import (
    TypeFallback,
    type_property_reports,
)

__all__ = ["BigQueryDataAdapterSuggestionMixin"]

#: One immutable default: the request is frozen, so sharing it as a parameter
#: default is safe and the signature stays free of a call.
_DEFAULT_DATA_ADAPTER_REQUEST = DataAdapterRequest()


class BigQueryDataAdapterSuggestionMixin:
    """BigQuery's data-adapter suggestion: defaults plus its own driver pairs."""

    def suggest_data_adapters(
        self, request: DataAdapterRequest = _DEFAULT_DATA_ADAPTER_REQUEST
    ) -> DataAdapterSuggestion:
        """Portable defaults, completed by the pairs this backend's driver accepts.

        ``AsyncBigQueryBackend`` is a separate hierarchy that inherits this
        mixin too, so nothing here depends on a zero-argument ``super()``.
        """
        from datetime import datetime
        from decimal import Decimal

        from rhosocial.activerecord.backend.adapters.bitstring import BitString
        from rhosocial.activerecord.backend.adapters.geometry import Geometry
        from rhosocial.activerecord.backend.adapters.network import IPAddress, MacAddress
        from rhosocial.activerecord.backend.adapters.portable import PORTABLE_TYPE_MAPPINGS
        from rhosocial.activerecord.backend.adapters.range import Multirange, Range
        from rhosocial.activerecord.backend.adapters.vector import Vector
        from rhosocial.activerecord.backend.base.type_adaption import merge_adapter_suggestions

        base = merge_adapter_suggestions({}, PORTABLE_TYPE_MAPPINGS, self.adapter_registry)

        # (python type, preferred driver-side type)
        # list prefers the native ARRAY transport: the client binds a Python list
        # for ``ARRAY<T>`` columns and returns one, which is the carrier the
        # shared suite declares where the dialect renders ARRAY.  dict prefers
        # the JSON string transport, because JSON columns are STRING/JSON and
        # the emulator-backed testbed does not exercise native STRUCT bindings.
        type_mappings = [
            (list, list),
            (dict, str),
            (Decimal, Decimal),  # BIGNUMERIC
            (datetime, str),     # TIMESTAMP
            # Neutral families: carried as canonical text in STRING columns.
            (Geometry, str),
            (Vector, str),
            (BitString, str),
            (Range, str),
            (Multirange, str),
            (MacAddress, str),
            (IPAddress, str),
        ]

        suggestions = merge_adapter_suggestions(base, type_mappings, self.adapter_registry)
        entries = {}
        for python_type, pair in suggestions.items():
            if pair is None or pair[0] is None:
                entries[python_type] = DataAdapterEntry.refused(
                    (TypeFallback.SUPPLY_DECLARATION, TypeFallback.NATIVE_PASSTHROUGH),
                    "no adapter is registered for this type; declare one with "
                    "UseAdapter or let the driver bind it natively",
                )
            else:
                entries[python_type] = DataAdapterEntry.valued(*pair)
        reports = type_property_reports(request.requested, request.requested)
        return data_adapter_answer(entries, request, DataAdapterSuggestion, reports)
