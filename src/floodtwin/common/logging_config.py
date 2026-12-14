"""One place for log level and format. Library code uses ``logging``, never ``print``."""

from __future__ import annotations

import logging

DEFAULT_FORMAT = "%(asctime)s %(levelname)s %(name)s: %(message)s"


def setup_logging(level: str | int = "INFO", fmt: str = DEFAULT_FORMAT) -> None:
    """Configure the root logger once (idempotent); entry points call this, libraries do not."""
    root = logging.getLogger()
    if getattr(root, "_floodtwin_configured", False):
        root.setLevel(level)
        return
    logging.basicConfig(level=level, format=fmt)
    root._floodtwin_configured = True  # type: ignore[attr-defined]
