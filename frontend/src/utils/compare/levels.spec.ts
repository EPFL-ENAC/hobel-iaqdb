/**
 * The parity test of "Compare my data" (#234): the browser reads the shared
 * fixture of `backend/tests/compare_parity/` and must give the values of
 * `expected.json`, as backend/tests/test_compare_parity.py checks for the SQL.
 */
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import Papa from 'papaparse';
import { describe, expect, it } from 'vitest';
import { aboveOf, levelsOf, patternLevels, pooledMeans, rankOf, type Grain, type Levels } from './levels';
import { HourSummer, headerName, type Hemisphere } from './parse';

const FIXTURE = new URL('../../../../backend/tests/compare_parity/', import.meta.url);
const read = (name: string) => readFileSync(fileURLToPath(new URL(name, FIXTURE)), 'utf-8');

interface Settings {
  thresholds: Record<string, number>;
  hemisphere: Hemisphere;
}
type Expected = Levels & { sd: number | null };
interface ExpectedFile {
  bins: ({ space_id: string; parameter: string } & Record<string, number | string>)[];
  levels: Record<string, Record<Grain, { stats: Expected; exceedance: { n: number; n_above: number; share: number } }>>;
  pattern: Record<string, Record<'month_of_year' | 'month' | 'season', Record<string, Expected>>>;
}

// the units of each pollutant, as /stats/schema gives them from parameters.csv
const PARAMETERS = Papa.parse<{ slug: string; conversions: string }>(
  readFileSync(fileURLToPath(new URL('../../api/data/parameters.csv', FIXTURE)), 'utf-8'),
  { header: true, skipEmptyLines: true },
).data.map(({ slug, conversions }) => ({
  slug,
  conversions: Object.fromEntries(
    Object.entries(JSON.parse(conversions) as Record<string, { factor: number; offset?: number }>).map(
      ([unit, { factor, offset }]) => [unit, { factor, offset: offset ?? 0 }],
    ),
  ),
}));

const settings = JSON.parse(read('settings.json')) as Settings;
const expected = JSON.parse(read('expected.json')) as ExpectedFile;
const rows = Papa.parse<Record<string, string>>(read('readings.csv'), {
  header: true,
  transformHeader: headerName,
  skipEmptyLines: true,
}).data;
const reader = new HourSummer(PARAMETERS, 10);
rows.forEach((row, i) => reader.add(row, i + 2));
const series = reader.result();

function expectClose(actual: Levels | null, wanted: Expected, where: string) {
  expect(actual, where).not.toBeNull();
  expect(actual!.n, where).toBe(wanted.n);
  expect(actual!.n_records, where).toBe(wanted.n_records);
  for (const name of ['mean', 'sd', 'min', 'p05', 'p25', 'p50', 'p75', 'p95', 'max'] as const) {
    const value = wanted[name];
    if (value === null) expect(actual![name], `${where} ${name}`).toBeNull();
    else expect(Math.abs(actual![name]! - value), `${where} ${name}`).toBeLessThanOrEqual(1e-9 * Math.abs(value));
  }
}

describe('compare parity with the SQL', () => {
  it('bins every cell as the data upload does', () => {
    expect(series.map(({ space, parameter, bins }) => ({ space_id: space, parameter, ...bins }))).toEqual(
      expected.bins,
    );
  });

  it('gives the stats and the exceedance at each grain', () => {
    for (const [slug, grains] of Object.entries(expected.levels)) {
      for (const [grain, wanted] of Object.entries(grains) as [Grain, (typeof grains)[Grain]][]) {
        const means = pooledMeans(series, slug, grain);
        expectClose(levelsOf(means), wanted.stats, `${slug} ${grain}`);
        const above = aboveOf(means, settings.thresholds[slug]!)!;
        expect(above.n).toBe(wanted.exceedance.n);
        expect(above.n_above).toBe(wanted.exceedance.n_above);
        expect(above.share).toBeCloseTo(wanted.exceedance.share, 12);
      }
    }
  });

  it('gives the stats of the daily means by month and by season', () => {
    for (const [slug, views] of Object.entries(expected.pattern)) {
      for (const [by, groups] of Object.entries(views) as [keyof typeof views, Record<string, Expected>][]) {
        const levels = patternLevels(series, slug, by, settings.hemisphere);
        expect([...levels.keys()].sort()).toEqual(Object.keys(groups).sort());
        for (const [key, wanted] of Object.entries(groups))
          expectClose(levels.get(key)!, wanted, `${slug} ${by} ${key}`);
      }
    }
  });
});

describe('rankOf', () => {
  const quantiles = Array.from({ length: 101 }, (_, i) => 400 + 4 * i);

  it('reads the share between two quantiles', () => {
    expect(rankOf(402, quantiles)).toBeCloseTo(0.005, 12);
    expect(rankOf(600, quantiles)).toBeCloseTo(0.5, 12);
  });

  it('gives 0 and 1 outside the quantiles', () => {
    expect(rankOf(100, quantiles)).toBe(0);
    expect(rankOf(900, quantiles)).toBe(1);
  });

  it('steps over equal quantiles', () => {
    expect(rankOf(5, [1, 5, 5, 5, 9])).toBeCloseTo(0.75, 12);
  });
});
