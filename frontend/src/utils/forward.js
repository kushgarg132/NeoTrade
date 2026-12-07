export const MIN_N = 100;

/** Shown on every output with no forward record that proves it (reliability audit 2026-12-07): Picks,
    suggestions, holdings verdicts, news reads, the rotation. Never hidden. */
export const EXPERIMENTAL = 'Experimental, no track record yet';
export const isExperimental = (status) => status !== 'proven';

/** The proven/unproven label for one (source, name) in the scorecard rows; null when it has no scored records yet. */
export const badgeFor = (rows, source, name) => {
  const row = (rows || []).find((r) => r.source === source && r.name === name);
  if (!row) return null;
  if (row.label === 'proven') return { text: 'Proven', tone: 'success' };
  return { text: `Unproven ${Math.min(row.n, MIN_N)}/${MIN_N}`, tone: 'neutral' };
};

export const pct = (v, digits = 2) => (v == null ? '–' : `${(v * 100).toFixed(digits)}%`);
