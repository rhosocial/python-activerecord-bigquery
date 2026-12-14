# src/rhosocial/activerecord/backend/impl/bigquery/suggestion/generated_key_suggestion.py
"""BigQuery's generated-key answer.

BigQuery does not generate an ``INT64`` primary key by default. The key is
chiefly a clustering / streaming-ordering device and is supplied by the client,
so the default answer reports the client mechanism as ``emulated`` and keeps the
declared storage type -- the same ``embedded-in-type`` shape the older
generated-value suggestion reports. The documented Preview identity clause
(``GENERATED ... AS IDENTITY``) exists and is honoured when the caller asks for
``IDENTITY`` and the dialect's probes say it can express the clause; every other
named mechanism is refused by name with the mechanisms this dialect does offer,
never silently replaced.

``default_type`` is a fact to inspect, never to render: this module only stores
it on a valued answer and never calls ``to_sql()`` on it.
"""

from dataclasses import replace
from typing import Dict, Tuple

from rhosocial.activerecord.backend.suggestion.definitions.generated_key import (
    GeneratedKeyAction,
    GeneratedKeyOrigin,
    GeneratedKeyPreference,
    GeneratedKeyProperty,
    GeneratedKeyRequest,
    GeneratedKeySuggestion,
    GeneratedMechanism,
    accepted_option_values,
    option_reports,
)
from rhosocial.activerecord.backend.suggestion.definitions.property import (
    SuggestionPropertyReport,
    suggestion_property_reports,
)

from ....expression.statements import IdentityClause

__all__ = ["BigQueryGeneratedKeySuggestionMixin"]


class BigQueryGeneratedKeySuggestionMixin:
    """BigQuery's answer for a requested generated-key declaration."""

    def _identity_available(self) -> bool:
        """Whether this backend implements ``supports_identity_column()`` as true."""
        return self.supports_identity_column()

    @staticmethod
    def _probe(probe) -> bool:
        """Read one identity option probe as a bool."""
        return bool(probe())

    def _identity_accepted(self) -> Dict[str, bool]:
        """Probe each identity option the dialect's spelling can express."""
        return {
            "generation": self._probe(self.supports_identity_generation_always),
            "start": self._probe(self.supports_identity_start),
            "increment": self._probe(self.supports_identity_increment),
            "minvalue": self._probe(self.supports_identity_minvalue),
            "maxvalue": self._probe(self.supports_identity_maxvalue),
            "cycle": self._probe(self.supports_identity_cycle),
        }

    def _refuse(
        self,
        request: GeneratedKeyRequest,
        alternatives: Tuple[GeneratedMechanism, ...],
        reason: str,
    ) -> GeneratedKeySuggestion:
        """Answer an unhonourable preference without substituting another."""
        return GeneratedKeySuggestion.refused(
            alternatives=alternatives,
            reason=reason,
            options=option_reports(request.options, {}, request.preference.value),
        )

    @staticmethod
    def _property_reports(
        request: GeneratedKeyRequest, answer: GeneratedKeySuggestion
    ) -> Tuple[SuggestionPropertyReport, ...]:
        """One report per requested property; a miss always has a reason."""
        honoured = []
        reasons = {}
        for property_ in request.requested:
            if property_ is GeneratedKeyProperty.PREFERENCE:
                if (
                    request.preference is GeneratedKeyPreference.ANY
                    or answer.mechanism.value == request.preference.value
                ):
                    honoured.append(property_.value)
                else:
                    reasons[property_.value] = (
                        f"BigQuery cannot express {request.preference.value}; "
                        "the answer names the mechanisms it does offer"
                    )
            elif property_ is GeneratedKeyProperty.OPTIONS:
                honoured.append(property_.value)
            elif property_ is GeneratedKeyProperty.SEQUENCE:
                if answer.sequence is not None:
                    honoured.append(property_.value)
                else:
                    reasons[property_.value] = "BigQuery has no sequence-backed generated key"
            else:  # STORAGE_TYPE
                if answer.storage_type is not None:
                    honoured.append(property_.value)
                else:
                    reasons[property_.value] = "the answer appends no storage-type change"
        return suggestion_property_reports(
            [property_.value for property_ in request.requested], honoured, reasons
        )

    def suggest_generated_key(self, request: GeneratedKeyRequest) -> GeneratedKeySuggestion:
        """Answer with the client key or identity clause, or name alternatives."""
        preference = request.preference
        identity = self._identity_available()

        if preference is GeneratedKeyPreference.ANY:
            answer = GeneratedKeySuggestion.valued(
                GeneratedMechanism.CLIENT,
                GeneratedKeyOrigin.EMULATED,
                action=GeneratedKeyAction.EMBED_IN_TYPE,
                storage_type=request.default_type,
                options=option_reports(request.options, {}, "CLIENT"),
            )
        elif preference is GeneratedKeyPreference.IDENTITY:
            if not identity:
                answer = self._refuse(
                    request,
                    (GeneratedMechanism.CLIENT,),
                    "BigQuery cannot express GENERATED ... AS IDENTITY here; "
                    "the key is supplied by the client (CLIENT). The requested "
                    "mechanism is never substituted.",
                )
            else:
                accepted = self._identity_accepted()
                answer = GeneratedKeySuggestion.valued(
                    GeneratedMechanism.IDENTITY,
                    GeneratedKeyOrigin.NATIVE,
                    action=GeneratedKeyAction.GENERATE,
                    clause=IdentityClause(
                        self, **accepted_option_values(request.options, accepted)
                    ),
                    options=option_reports(request.options, accepted, "IDENTITY"),
                )
        else:
            alternatives = [GeneratedMechanism.CLIENT]
            if identity:
                alternatives.append(GeneratedMechanism.IDENTITY)
            answer = self._refuse(
                request,
                tuple(alternatives),
                f"BigQuery has no {preference.value} mechanism for a column; use a "
                "client-supplied key (CLIENT) or the documented identity clause "
                "(IDENTITY) where it is available. The requested mechanism is never "
                "substituted.",
            )
        return replace(answer, property_reports=self._property_reports(request, answer))
