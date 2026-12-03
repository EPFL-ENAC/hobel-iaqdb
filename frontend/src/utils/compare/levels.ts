/**
 * The levels of a reader's own file, for "Compare my data" (#234,
 * backend/docs/234-compare-my-data.md). This is the one exception to "the
 * backend is the single source of truth": the backend never receives the
 * file. Each function names the SQL it copies. The parity fixture of
 * `backend/tests/compare_parity/` keeps the copies equal (levels.spec.ts and
 * backend/tests/test_compare_parity.py).
 *
 * No import of Vue or Quasar: Vitest runs this module.
 */

import type { HourSums, Hemisphere, SeriesData } from './parse';

/** A mean and the readings behind it. */
export interface Mean {
  /** the start of the hour or of the day, in ms, wall clock as UTC; null for a period */
  t: number | null;
  mean: number;
  n: number;
}

export type Grain = 'hour' | 'day' | 'space';

export interface Levels {
  n: number;
  n_records: number;
  mean: number;
  sd: number | null;
  min: number;
  p05: number;
  p25: number;
  p50: number;
  p75: number;
  p95: number;
  max: number;
}

export interface Above {
  n: number;
  n_above: number;
  share: number;
}

const DAY = 86_400_000;

/** `measurement_hour`: avg(value) by series and hour. */
export function hourMeans(hours: HourSums): Mean[] {
  return hours.map(([t, sum, n]) => ({ t, mean: sum / n, n }));
}

/** `measurement_day`: sum(mean * n) / sum(n) of the hours of the day. */
export function dayMeans(hours: HourSums): Mean[] {
  const days = new Map<number, [number, number]>();
  for (const { t, mean, n } of hourMeans(hours)) {
    const day = Math.floor(t! / DAY) * DAY;
    const sums = days.get(day) ?? [0, 0];
    sums[0] += mean * n;
    sums[1] += n;
    days.set(day, sums);
  }
  return [...days.entries()].sort(([a], [b]) => a - b).map(([t, [sum, n]]) => ({ t, mean: sum / n, n }));
}

/** `SpaceFact` in facts.py: sum(mean * n) / sum(n) of the days. */
export function spaceMean(hours: HourSums): Mean[] {
  const days = dayMeans(hours);
  if (days.length === 0) return [];
  const n = days.reduce((total, d) => total + d.n, 0);
  return [{ t: null, mean: days.reduce((total, d) => total + d.mean * d.n, 0) / n, n }];
}

export function meansAt(grain: Grain, hours: HourSums): Mean[] {
  if (grain === 'hour') return hourMeans(hours);
  if (grain === 'day') return dayMeans(hours);
  return spaceMean(hours);
}

/** `percentile_cont`: linear between the two ranks around share * (count - 1). */
export function percentile(sorted: number[], share: number): number {
  const position = share * (sorted.length - 1);
  const below = Math.floor(position);
  const low = sorted[below]!;
  return low + (sorted[Math.ceil(position)]! - low) * (position - below);
}

/** `_measures` in measurements.py with agg=stats, or null for no mean. */
export function levelsOf(means: Mean[]): Levels | null {
  if (means.length === 0) return null;
  const values = means.map((m) => m.mean).sort((a, b) => a - b);
  const records = means.reduce((total, m) => total + m.n, 0);
  const average = values.reduce((total, v) => total + v, 0) / values.length;
  const sd =
    values.length > 1
      ? Math.sqrt(values.reduce((total, v) => total + (v - average) ** 2, 0) / (values.length - 1))
      : null;
  return {
    n: values.length,
    n_records: records,
    // the weighted mean: the mean of the readings
    mean: means.reduce((total, m) => total + m.mean * m.n, 0) / records,
    sd,
    min: values[0]!,
    p05: percentile(values, 0.05),
    p25: percentile(values, 0.25),
    p50: percentile(values, 0.5),
    p75: percentile(values, 0.75),
    p95: percentile(values, 0.95),
    max: values[values.length - 1]!,
  };
}

/** agg=exceedance: count(*) filter (where mean > threshold), strictly above. */
export function aboveOf(means: Mean[], threshold: number): Above | null {
  if (means.length === 0) return null;
  const above = means.filter((m) => m.mean > threshold).length;
  return { n: means.length, n_above: above, share: above / means.length };
}

/** The means of the series of one parameter at a grain, pooled. */
export function pooledMeans(series: SeriesData[], parameter: string, grain: Grain): Mean[] {
  return series.filter((s) => s.parameter === parameter).flatMap((s) => meansAt(grain, s.hours));
}

// ---- the time dimensions, as `key_text` in envelope.py gives them ----------

export type PatternKey = 'month' | 'day' | 'month_of_year' | 'season' | 'season_year' | 'year';

const NORTH_SEASONS = [
  'winter',
  'winter',
  'spring',
  'spring',
  'spring',
  'summer',
  'summer',
  'summer',
  'autumn',
  'autumn',
  'autumn',
  'winter',
] as const;
const SOUTH_OF_NORTH: Record<string, string> = {
  winter: 'summer',
  spring: 'autumn',
  summer: 'winter',
  autumn: 'spring',
};

/** `season_of` in seasons.py: the meteorological season of a month (1 to 12). */
export function seasonOf(month: number, hemisphere: Hemisphere): string {
  const north = NORTH_SEASONS[month - 1]!;
  return hemisphere === 'north' ? north : SOUTH_OF_NORTH[north]!;
}

function isoDate(t: number): string {
  return new Date(t).toISOString().slice(0, 10);
}

/** The key of a day in a time dimension, as the backend writes it. */
export function timeKey(by: PatternKey, t: number, hemisphere: Hemisphere): string {
  const date = new Date(t);
  const year = date.getUTCFullYear();
  const month = date.getUTCMonth() + 1;
  if (by === 'day') return isoDate(t);
  if (by === 'month') return isoDate(Date.UTC(year, month - 1, 1));
  if (by === 'month_of_year') return String(month);
  if (by === 'year') return String(year);
  if (by === 'season') return seasonOf(month, hemisphere);
  // `season_year_of`: a December is in the seasons of the next year
  return String(year + (month === 12 ? 1 : 0));
}

/** Days from `from` to `to`, excluded, in ms, wall clock as UTC: the `from` and `to` of a request. */
export interface Window {
  from: number;
  to: number;
}

/**
 * The levels of the daily means grouped by a time dimension: agg=stats at
 * grain=day. With a window, only the days inside it.
 */
export function patternLevels(
  series: SeriesData[],
  parameter: string,
  by: PatternKey,
  hemisphere: Hemisphere,
  window?: Window,
): Map<string, Levels> {
  const groups = new Map<string, Mean[]>();
  for (const day of pooledMeans(series, parameter, 'day')) {
    if (window && (day.t! < window.from || day.t! >= window.to)) continue;
    const key = timeKey(by, day.t!, hemisphere);
    const group = groups.get(key);
    if (group) group.push(day);
    else groups.set(key, [day]);
  }
  return new Map([...groups.entries()].map(([key, means]) => [key, levelsOf(means)!]));
}

/**
 * The share of database spaces whose mean is below `value`, from the 101
 * quantiles of agg=quantiles: on a straight line between the two quantiles
 * around the value. 0 below the lowest, 1 above the highest.
 */
export function rankOf(value: number, quantiles: number[]): number {
  const last = quantiles.length - 1;
  if (value <= quantiles[0]!) return 0;
  if (value >= quantiles[last]!) return 1;
  // the last quantile at or below the value
  let i = 0;
  while (quantiles[i + 1]! <= value) i += 1;
  const low = quantiles[i]!;
  const high = quantiles[i + 1]!;
  return (i + (value - low) / (high - low)) / last;
}
