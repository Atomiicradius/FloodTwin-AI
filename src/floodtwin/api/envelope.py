"""Response envelope: every API response carries ``exp_class`` and ``provenance`` (AGENTS.md P2, P11)."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

# Wording is fixed here so the language rules (code-standards.md) are enforced in one place.
CAVEAT_EVIDENCE = (
    "evidence_status is an evidence category from terrain/imagery/records, not a probability that a "
    "drain exists or works (P4). A DEM mismatch means terrain-scale inconsistency, never proof that "
    "a drain is missing or blocked (P3)."
)
CAVEAT_SYNTHETIC = (
    "Synthetic experiment (class B): a design storm run through the model; not validation and not "
    "evidence of predictive performance (P11)."
)
CAVEAT_NODE_FLOODING = (
    "Node flooding volumes are SWMM outputs, not a flood map; extent and depth come from the "
    "explicit surface-spreading step (P5), a quasi-static approximation on a 30 m DSM."
)
CAVEAT_ENVELOPE = (
    "Intervals are scenario envelopes over the sampled scenarios, not guaranteed bounds (P13)."
)
CAVEAT_PROPOSED = "Catchment choice is proposed (D-002), not approved; Gate 1 is not met."


class Provenance(BaseModel):
    """Where a response came from and what it must not be read as."""

    source: str = Field(description="Repo-relative path(s) or 'registry' the data were read from")
    sha256: str | None = Field(
        default=None,
        description="Raw SHA-256 of the main source file. A file hash only: it varies by machine for regenerated files and is NOT the network identity (use network_version)",
    )
    producer: str = Field(description="Role or module that produced the data")
    run_ids: list[str] = Field(default_factory=list)
    network_version: str | None = Field(
        default=None,
        description="Semantic network identity (content hash of the network tables), not a file hash",
    )
    catchment_id: str | None = None
    catchment_status: str | None = Field(default=None, description="e.g. PROPOSED")
    git_commit: str | None = None
    git_dirty: bool | None = None
    caveats: list[str] = Field(default_factory=list)


class Envelope(BaseModel):
    """``{exp_class, provenance, data}``. ``exp_class`` is ``null`` only for service metadata and
    ``"mixed"`` when a list spans several classes (see ``provenance.caveats``)."""

    exp_class: str | None
    provenance: Provenance
    data: Any


def wrap(data: Any, exp_class: str | None, provenance: Provenance) -> dict[str, Any]:
    """Build the envelope dict for ``data``."""
    return Envelope(exp_class=exp_class, provenance=provenance, data=data).model_dump()
