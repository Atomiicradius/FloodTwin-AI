"""Toy network fixture (8 nodes, 7 links): the smallest handoff that satisfies data-and-contracts.md 6.1.

Layout: a Y-shaped tree draining to one outfall ``N8``::

    N1 - N2 \
              N5 - N6 - N7 - N8(outfall)
    N3 - N4 /

Built with ``sqlite3`` only (no geospatial stack), so it works in the fast CI job. Geometry columns
are left NULL: the validators and the run registry never read them. ``tests/swmm`` and friends can
build real geometry on top of the same ids.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

NODES = [  # node_id, elev_m, node_type
    ("N1", 912.0, "junction"),
    ("N2", 911.0, "junction"),
    ("N3", 912.5, "junction"),
    ("N4", 911.2, "junction"),
    ("N5", 909.8, "junction"),
    ("N6", 908.9, "junction"),
    ("N7", 908.0, "junction"),
    ("N8", 907.0, "outfall"),
]
LINKS = [  # link_id, from_node, to_node, hierarchy, length_m, evidence_status
    ("L1", "N1", "N2", "secondary", 120.0, "SUPPORTED"),
    ("L2", "N2", "N5", "secondary", 150.0, "UNVERIFIED"),
    ("L3", "N3", "N4", "secondary", 110.0, "DISPUTED"),
    ("L4", "N4", "N5", "secondary", 140.0, "SUPPORTED"),
    ("L5", "N5", "N6", "primary", 200.0, "SUPPORTED"),
    ("L6", "N6", "N7", "primary", 180.0, "UNVERIFIED"),
    ("L7", "N7", "N8", "primary", 160.0, "SUPPORTED"),
]


def write_toy_network(path: Path, epsg: int = 32643) -> Path:
    """Write the toy network GeoPackage to ``path`` and return it."""
    con = sqlite3.connect(path)
    con.executescript(
        """
        CREATE TABLE gpkg_contents (table_name TEXT PRIMARY KEY, data_type TEXT);
        CREATE TABLE gpkg_geometry_columns (table_name TEXT, column_name TEXT, srs_id INTEGER);
        CREATE TABLE nodes (fid INTEGER PRIMARY KEY, geom BLOB, node_id TEXT, elev_m REAL,
                            node_type TEXT, provenance_elev TEXT);
        CREATE TABLE links (fid INTEGER PRIMARY KEY, geom BLOB, link_id TEXT, from_node TEXT,
                            to_node TEXT, hierarchy TEXT, length_m REAL, evidence_score REAL,
                            evidence_status TEXT, direction_provenance TEXT, evidence_notes TEXT);
        CREATE TABLE rejected (fid INTEGER PRIMARY KEY, geom BLOB, link_id TEXT, reason_code TEXT);
        CREATE TABLE catchment (fid INTEGER PRIMARY KEY, geom BLOB, catchment_id TEXT);
        """
    )
    for t in ("nodes", "links", "rejected", "catchment"):
        con.execute("INSERT INTO gpkg_contents VALUES (?, 'features')", (t,))
        con.execute("INSERT INTO gpkg_geometry_columns VALUES (?, 'geom', ?)", (t, epsg))
    con.executemany(
        "INSERT INTO nodes (node_id, elev_m, node_type, provenance_elev) VALUES (?,?,?,'ESTIMATED')",
        NODES,
    )
    con.executemany(
        "INSERT INTO links (link_id, from_node, to_node, hierarchy, length_m, evidence_score,"
        " evidence_status, direction_provenance, evidence_notes) VALUES (?,?,?,?,?,0.5,?,'INFERRED','toy')",
        LINKS,
    )
    con.execute("INSERT INTO catchment (catchment_id) VALUES ('toy_catchment')")
    con.commit()
    con.close()
    return path
