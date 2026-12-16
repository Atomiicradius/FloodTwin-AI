from __future__ import annotations

from datetime import datetime, timezone

import pytest

from floodtwin.common import units
from floodtwin.common.crs import CRSError, assert_crs, epsg_of
from floodtwin.common.timeutil import ensure_utc, iso_utc, parse_utc, to_ist


def test_naive_timestamps_rejected():
    with pytest.raises(ValueError, match="naive"):
        ensure_utc(datetime(2026, 1, 1))


def test_utc_ist_roundtrip():
    ts = parse_utc("2026-10-05T12:00:00Z")
    assert iso_utc(ts) == "2026-10-05T12:00:00Z"
    ist = to_ist(ts)
    assert (ist.hour, ist.minute) == (17, 30)
    assert parse_utc("2026-10-05T17:30:00+05:30") == ts


def test_units():
    assert units.mm_to_m(1500) == 1.5 and units.m_to_mm(0.5) == 500
    assert units.mm_per_hr_to_m_per_s(3600) == pytest.approx(1e-3 / 1.0)
    assert units.mm_per_interval_to_mm_per_hr(2.5, 15) == pytest.approx(10.0)
    assert units.depth_to_volume_m3(0.2, 100) == pytest.approx(20)
    with pytest.raises(ValueError):
        units.mm_per_interval_to_mm_per_hr(1, 0)


class _FakeCRS:
    def __init__(self, code):
        self._code = code

    def to_epsg(self):
        return self._code


class _FakeFrame:
    def __init__(self, code):
        self.crs = _FakeCRS(code) if code is not None else None


def test_epsg_of_variants():
    assert epsg_of(32643) == 32643 and epsg_of("EPSG:32643") == 32643
    assert epsg_of("proj4 junk") is None and epsg_of(None) is None
    assert epsg_of(_FakeFrame(32643)) == 32643 and epsg_of(_FakeFrame(None)) is None


def test_assert_crs():
    assert_crs(_FakeFrame(32643))
    with pytest.raises(CRSError, match="4326"):
        assert_crs(_FakeFrame(4326), what="links")
    with pytest.raises(CRSError):
        assert_crs(_FakeFrame(None))


def test_utc_tz_attached():
    assert ensure_utc(datetime(2026, 1, 1, tzinfo=timezone.utc)).tzinfo is not None
