from __future__ import annotations

import numpy as np
import pytest

from floodtwin.common.ids import is_catchment_id, is_event_id, is_run_id
from floodtwin.common.seeds import make_rng, spawn_seeds
from floodtwin.common.vocab import EXP_CLASS_VALUES, PROVENANCE_VALUES, check_member


def test_vocab_matches_contract():
    assert PROVENANCE_VALUES == {"MEASURED", "DOCUMENTED", "ESTIMATED", "ASSUMED", "INFERRED"}
    assert EXP_CLASS_VALUES == {"A_unit", "B_synthetic", "C_historical"}


def test_check_member_rejects_free_text():
    assert check_member("ASSUMED", PROVENANCE_VALUES, "provenance") == "ASSUMED"
    with pytest.raises(ValueError, match="provenance"):
        check_member("assumed", PROVENANCE_VALUES, "provenance")


def test_id_rules():
    assert is_catchment_id("domlur_a25_b13") and not is_catchment_id("Domlur")
    assert is_event_id("20261005_bengaluru") and not is_event_id("bengaluru_20261005")
    assert is_run_id("20261211T051540Z_604660") and not is_run_id("run1")


def test_rng_is_reproducible_and_isolated():
    a, b = make_rng(7).random(5), make_rng(7).random(5)
    assert np.array_equal(a, b)
    with pytest.raises(ValueError):
        make_rng(-1)


def test_spawn_seeds_deterministic_and_prefix_stable():
    s5, s3 = spawn_seeds(4242, 5), spawn_seeds(4242, 3)
    assert s5[:3] == s3 and len(set(s5)) == 5
    assert spawn_seeds(1, 0) == []
    with pytest.raises(ValueError):
        spawn_seeds(1, -1)
