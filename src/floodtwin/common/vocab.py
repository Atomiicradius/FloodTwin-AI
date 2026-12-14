"""Controlled vocabularies (data-and-contracts.md, "Provenance and evidence vocabulary").

No free-text variants are allowed. New values are added only through the Decision Log.
"""

from __future__ import annotations

PROVENANCE_VALUES: frozenset[str] = frozenset(
    {"MEASURED", "DOCUMENTED", "ESTIMATED", "ASSUMED", "INFERRED"}
)
EVIDENCE_STATUS_VALUES: frozenset[str] = frozenset(
    {"VERIFIED", "SUPPORTED", "DISPUTED", "UNVERIFIED"}
)
EXP_CLASS_VALUES: frozenset[str] = frozenset({"A_unit", "B_synthetic", "C_historical"})
IDENTIFIABILITY_VALUES: frozenset[str] = frozenset(
    {"STRONGLY_CONSTRAINED", "WEAKLY_CONSTRAINED", "NON_IDENTIFIABLE"}
)

# data-and-contracts.md 6.1, 6.4, 6.5
NODE_TYPE_VALUES: frozenset[str] = frozenset({"junction", "outfall", "storage"})
HIERARCHY_VALUES: frozenset[str] = frozenset({"primary", "secondary", "tertiary", "other"})
DIRECTION_PROVENANCE_VALUES: frozenset[str] = frozenset({"DOCUMENTED", "INFERRED"})
OBSERVATION_TYPE_VALUES: frozenset[str] = frozenset(
    {"complaint", "news", "photo", "gauge", "sar", "survey"}
)
CONFIDENCE_VALUES: frozenset[str] = frozenset({"low", "medium", "high"})
EVENT_ROLE_VALUES: frozenset[str] = frozenset({"calibration", "heldout", "synthetic"})
DISTRIBUTION_VALUES: frozenset[str] = frozenset({"uniform", "loguniform", "triangular", "normal"})


def check_member(value: object, allowed: frozenset[str], what: str) -> str:
    """Return ``value`` if it is in ``allowed``, else raise ``ValueError`` naming the allowed set.

    Args:
        value: The candidate value.
        allowed: The controlled vocabulary.
        what: Name of the field, used in the error message.

    Returns:
        The value, unchanged.

    Raises:
        ValueError: If the value is not in the vocabulary (case-sensitive; no free text).
    """
    if value not in allowed:
        raise ValueError(f"Invalid {what} {value!r}; must be one of {sorted(allowed)}")
    return str(value)
