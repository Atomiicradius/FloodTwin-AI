from __future__ import annotations

import logging

from floodtwin.common.logging_config import setup_logging


def test_setup_logging_idempotent():
    setup_logging("WARNING")
    setup_logging("INFO")
    assert logging.getLogger().level == logging.INFO
