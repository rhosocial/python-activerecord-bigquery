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
"""

from typing import Dict

from rhosocial.activerecord.backend.suggestion.definitions import (
    GeneratedKeyAction,
    GeneratedKeyOrigin,
    GeneratedKeyPreference,
    GeneratedKeyRequest,
    GeneratedKeySuggestion,
    GeneratedMechanism,
    accepted_option_values,
    option_reports,
)

from ....expression.statements import IdentityClause

__all__ = ["BigQueryGeneratedKeySuggestionMixin"]


class BigQueryGeneratedKeySuggestionMixin:
    """BigQuery's answer for a requested generated-key declaration."""

    def _identity_available(self) -> bool:
        """Whether this backend implements ``supports_identity_column()`` as true."""
        probe = getattr(self, "supports_identity_column", None)
        return bool(probe()) if callable(probe) else False

    def _probe(self, name: str) -> bool:
        """Read one identity option probe, treating an absent probe as False."""
        probe = getattr(self, name, None)
        return bool(probe()) if callable(probe) else False

    def _identity_accepted(self) -> Dict[str, bool]:
        """Probe each identity option the dialect's spelling can express."""
        return {
            "generation": self._probe("supports_identity_generation_always"),
            "start": self._probe("supports_identity_start"),
            "increment": self._probe("supports_identity_increment"),
            "minvalue": self._probe("supports_identity_minvalue"),
            "maxvalue": self._probe("supports_identity_maxvalue"),
            "cycle": self._probe("supports_identity_cycle"),
        }

    def _refuse(
        self,
        request: GeneratedKeyRequest,
        alternatives: tuple,
        reason: str,
    ) -> GeneratedKeySuggestion:
        """Answer an unhonourable preference without substituting another."""
        return GeneratedKeySuggestion(
            mechanism=GeneratedMechanism.NONE,
            origin=GeneratedKeyOrigin.ABSENT,
            action=GeneratedKeyAction.UNSUPPORTED,
            options=option_reports(request.options, {}, request.preference.value),
            alternatives=alternatives,
            reason=reason,
        )

    def suggest_generated_key(
        self, request: GeneratedKeyRequest
    ) -> GeneratedKeySuggestion:
        """Answer with the client key or identity clause, or name alternatives."""
        preference = request.preference

        if preference is GeneratedKeyPreference.ANY:
            return GeneratedKeySuggestion(
                mechanism=GeneratedMechanism.CLIENT,
                origin=GeneratedKeyOrigin.EMULATED,
                action=GeneratedKeyAction.EMBED_IN_TYPE,
                storage_type=request.default_type,
                options=option_reports(request.options, {}, "CLIENT"),
            )

        if preference is GeneratedKeyPreference.IDENTITY:
            if not self._identity_available():
                return self._refuse(
                    request,
                    (GeneratedMechanism.CLIENT,),
                    "BigQuery cannot express GENERATED ... AS IDENTITY here; "
                    "the key is supplied by the client (CLIENT). The requested "
                    "mechanism is never substituted.",
                )
            accepted = self._identity_accepted()
            return GeneratedKeySuggestion(
                mechanism=GeneratedMechanism.IDENTITY,
                origin=GeneratedKeyOrigin.NATIVE,
                action=GeneratedKeyAction.GENERATE,
                storage_type=request.default_type,
                clause=IdentityClause(
                    self, **accepted_option_values(request.options, accepted)
                ),
                options=option_reports(request.options, accepted, "IDENTITY"),
            )

        alternatives = [GeneratedMechanism.CLIENT]
        if self._identity_available():
            alternatives.append(GeneratedMechanism.IDENTITY)
        return self._refuse(
            request,
            tuple(alternatives),
            f"BigQuery has no {preference.value} mechanism for a column; use a "
            "client-supplied key (CLIENT) or the documented identity clause "
            "(IDENTITY) where it is available. The requested mechanism is never "
            "substituted.",
        )
