"""Role B — Surface spreading module (SWMM node flood volume -> inundation depth/extent).

Implements ``context/reference/technical-specs.md`` §5.4 (Principle P5):
SWMM node flooding is never called a flood map without an explicit surface-spreading step.
"""

from floodtwin.surface.spread import (
    SpreadResult,
    priority_flood_fill,
    spread_node_flooding,
    spread_volumes_on_grid,
)

__all__ = [
    "SpreadResult",
    "priority_flood_fill",
    "spread_node_flooding",
    "spread_volumes_on_grid",
]
