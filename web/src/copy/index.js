/* Shared wording. One place, so a label never drifts between views. */

/* The five links traced from terrain that are not on the drain map. Never "proposed connectors" or "new links". */
export const INFERRED_LABEL = 'inferred connections'
export const inferredHelp = (n = 5) => `${n} possible missing links traced from terrain; not on the drain map`

/* One quiet line, never a badge. Shown on every Present screen. */
export const FOOTER_NOTE = 'Simulated storms · not yet checked against real floods'
