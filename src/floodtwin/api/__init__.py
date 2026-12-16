"""Read-only HTTP API (Role D). Imports only ``floodtwin.common``; nothing imports from here.

Run: ``make api`` (or ``uvicorn floodtwin.api.app:app``). Set ``FLOODTWIN_ROOT`` to serve another
checkout. Every response is an envelope ``{exp_class, provenance, data}``.
"""
