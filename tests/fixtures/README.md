# `tests/fixtures/` — Toy Network Fixture (`exp_class = A_unit`)

- `toy_network.inp`: 6-node (5 junctions `J1–J5` + 1 free outfall `O1`), 5-conduit, 5-subcatchment SWMM 5 model for `make toy` and CI smoke tests (`code-standards.md` §7.3).
- Runs in `< 1 s` under `pyswmm` with `|continuity error| < 0.1%`.
- Synthetic geometry and rainfall only (`A_unit`) — never used for Bengaluru validation claims (P11).
