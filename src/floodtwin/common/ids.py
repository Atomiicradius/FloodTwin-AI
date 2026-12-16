"""Identifier rules (data-and-contracts.md 6.6)."""

from __future__ import annotations

import re

CATCHMENT_ID_RE = re.compile(r"^[a-z][a-z0-9_]*$")
# 6.6 says YYYYMMDD_<catchment>; roles A and B also use suffixes such as ``_domlur_syn_mod``.
EVENT_ID_RE = re.compile(r"^\d{8}_[a-z0-9][a-z0-9_]*$")
RUN_ID_RE = re.compile(r"^\d{8}T\d{6}Z_[0-9a-f]{6,16}$")


def is_catchment_id(value: str) -> bool:
    """True for a lowercase slug such as ``koramangala_v``."""
    return bool(CATCHMENT_ID_RE.match(value))


def is_event_id(value: str) -> bool:
    """True for ``YYYYMMDD_<slug>`` (the date part is not calendar-checked)."""
    return bool(EVENT_ID_RE.match(value))


def is_run_id(value: str) -> bool:
    """True for the timestamp-plus-hash run id produced by ``make_run_id``."""
    return bool(RUN_ID_RE.match(value))
