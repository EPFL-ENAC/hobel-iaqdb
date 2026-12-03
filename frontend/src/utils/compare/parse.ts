/**
 * The reading of a reader's own CSV file in the browser, for "Compare my data"
 * (#234, backend/docs/234-compare-my-data.md). The file never leaves the
 * browser.
 *
 * The rules copy the data upload (`backend/api/services/measurement.py`): the
 * missing markers, the decimal comma, the dropped UTC offset, the bin order
 * and the conversion `value * factor + offset`. The parity fixture of
 * `backend/tests/compare_parity/` keeps them equal (levels.spec.ts).
 *
 * No import of Vue or Quasar: the Web Worker and Vitest run this module.
 */

/** The cells that count as missing, after trim and upper case (MISSING_VALUES). */
export const MISSING_VALUES = ['', 'NA', 'N/A', 'NAN', 'NULL', 'NONE'];
const DECIMAL_COMMA = /^-?\d+,\d+$/;
const TZ_SUFFIX = /(\d{2}:\d{2}(:\d{2}(\.\d+)?)?)(Z|[+-]\d{2}:?\d{2})$/;
// a number as DuckDB casts it to DOUBLE: no thousands mark, no unit
const NUMBER = /^[+-]?(\d+\.?\d*|\.\d+)([eE][+-]?\d+)?$/;

export type TimestampFormat = 'iso' | 'dmy_dot' | 'dmy_slash' | 'mdy_slash' | 'unix';
export const TIMESTAMP_FORMATS: TimestampFormat[] = ['iso', 'dmy_dot', 'dmy_slash', 'mdy_slash', 'unix'];

export type Bin = 'loaded' | 'missing' | 'unparseable_value' | 'unparseable_timestamp';
export type Bins = Record<Bin, number>;
export type Hemisphere = 'north' | 'south';

/** One column of the file that the reader maps to a pollutant. */
export interface SeriesMapping {
  column: string;
  parameter: string;
  unit: string;
  /** the name of the space in the charts, by default the column name */
  space: string;
  factor: number;
  offset: number;
}

export interface FileMapping {
  timestamp: { column: string; format: TimestampFormat };
  series: SeriesMapping[];
}

/** The hours of one series: hour start (ms, wall clock as UTC), sum, count. */
export type HourSums = [number, number, number][];

export interface SeriesData extends SeriesMapping {
  hours: HourSums;
  bins: Bins;
}

export type ValueCell = { kind: 'missing' } | { kind: 'unparseable' } | { kind: 'value'; value: number };

/** A value cell as the data upload reads it. */
export function parseValue(text: string): ValueCell {
  const trimmed = text.trim();
  if (MISSING_VALUES.includes(trimmed.toUpperCase())) return { kind: 'missing' };
  const dotted = DECIMAL_COMMA.test(trimmed) ? trimmed.replace(',', '.') : trimmed;
  if (!NUMBER.test(dotted)) return { kind: 'unparseable' };
  const value = Number(dotted);
  return Number.isFinite(value) ? { kind: 'value', value } : { kind: 'unparseable' };
}

const PATTERNS: Record<Exclude<TimestampFormat, 'unix'>, { re: RegExp; order: [number, number, number] }> = {
  // year, month, day: the indexes of the groups
  iso: { re: /^(\d{4})-(\d{1,2})-(\d{1,2})(?:[T ](\d{1,2}):(\d{2})(?::(\d{2})(?:\.\d+)?)?)?$/, order: [1, 2, 3] },
  dmy_dot: { re: /^(\d{1,2})\.(\d{1,2})\.(\d{4})(?: (\d{1,2}):(\d{2})(?::(\d{2})(?:\.\d+)?)?)?$/, order: [3, 2, 1] },
  dmy_slash: { re: /^(\d{1,2})\/(\d{1,2})\/(\d{4})(?: (\d{1,2}):(\d{2})(?::(\d{2})(?:\.\d+)?)?)?$/, order: [3, 2, 1] },
  mdy_slash: { re: /^(\d{1,2})\/(\d{1,2})\/(\d{4})(?: (\d{1,2}):(\d{2})(?::(\d{2})(?:\.\d+)?)?)?$/, order: [3, 1, 2] },
};

/**
 * The wall-clock time of a cell, in ms with the clock read as UTC, or null.
 * A trailing offset or Z is dropped and the clock kept, as the data upload
 * does. Unix seconds give the UTC clock. Fractions of a second are dropped:
 * they never change the hour.
 */
export function parseTime(text: string, format: TimestampFormat): number | null {
  const trimmed = text.trim().replace(TZ_SUFFIX, '$1');
  if (format === 'unix') {
    if (!/^\d+(\.\d+)?$/.test(trimmed)) return null;
    return Math.floor(Number(trimmed)) * 1000;
  }
  const { re, order } = PATTERNS[format];
  const match = re.exec(trimmed);
  if (!match) return null;
  const [year, month, day] = order.map((i) => Number(match[i])) as [number, number, number];
  const [hour, minute, second] = [4, 5, 6].map((i) => Number(match[i] ?? 0)) as [number, number, number];
  if (month < 1 || month > 12 || hour > 23 || minute > 59 || second > 59) return null;
  const time = Date.UTC(year, month - 1, day, hour, minute, second);
  // refuse a day the month does not have, such as 31 April
  return new Date(time).getUTCDate() === day ? time : null;
}

/** The first format that reads every non-empty sample, or null. */
export function guessFormat(samples: string[]): TimestampFormat | null {
  const filled = samples.filter((s) => s.trim() !== '');
  if (filled.length === 0) return null;
  return TIMESTAMP_FORMATS.find((f) => filled.every((s) => parseTime(s, f) !== null)) ?? null;
}

/** The unit in a column name, in brackets or parentheses at its end: `CO2 [ppb]`. */
export function unitInName(name: string): string | null {
  const match = /[[(]\s*([^\])]+?)\s*[\])]\s*$/.exec(name);
  return match ? match[1]! : null;
}

function words(text: string): string {
  return text
    .toLowerCase()
    .replace(/[[(].*?[\])]/g, ' ')
    .replace(/[^a-z0-9.]+/g, ' ')
    .replace(/\./g, '_')
    .trim();
}

interface ParameterChoice {
  slug: string;
  label: string;
  unit: string;
  conversions: Record<string, { factor: number; offset: number }>;
}

/** The parameter whose slug or label opens the column name, longest first. */
export function guessParameter<P extends ParameterChoice>(name: string, parameters: P[]): P | null {
  const text = words(name);
  const names = parameters.flatMap((p) => [
    { p, name: p.slug.replace(/_/g, ' ') },
    { p, name: words(p.label) },
    { p, name: p.slug },
  ]);
  const found = names
    .filter(({ name: n }) => n && (text === n || text.startsWith(`${n} `)))
    .sort((a, b) => b.name.length - a.name.length)[0];
  return found?.p ?? null;
}

/** The unit in the column name if the parameter accepts it, else its canonical unit. */
export function guessUnit(name: string, parameter: ParameterChoice): string {
  const unit = unitInName(name);
  if (unit) {
    const accepted = Object.keys(parameter.conversions).find((u) => u.toLowerCase() === unit.toLowerCase());
    if (accepted) return accepted;
  }
  return parameter.unit;
}

const HOUR = 3_600_000;

/**
 * Sums the readings of a file into hours, row by row, and bins every cell of
 * a mapped column, in the order of the data upload: missing, then the value,
 * then the time.
 */
export class HourSummer {
  private readonly hours: Map<number, [number, number]>[];
  private readonly bins: Bins[];

  constructor(private readonly mapping: FileMapping) {
    this.hours = mapping.series.map(() => new Map());
    this.bins = mapping.series.map(() => ({ loaded: 0, missing: 0, unparseable_value: 0, unparseable_timestamp: 0 }));
  }

  add(row: Record<string, string | undefined>): void {
    const time = parseTime(row[this.mapping.timestamp.column] ?? '', this.mapping.timestamp.format);
    this.mapping.series.forEach((series, i) => {
      const cell = parseValue(row[series.column] ?? '');
      const bins = this.bins[i]!;
      if (cell.kind === 'missing') bins.missing += 1;
      else if (cell.kind === 'unparseable') bins.unparseable_value += 1;
      else if (time === null) bins.unparseable_timestamp += 1;
      else {
        bins.loaded += 1;
        const hour = Math.floor(time / HOUR) * HOUR;
        const sums = this.hours[i]!;
        const sum = sums.get(hour);
        const value = cell.value * series.factor + series.offset;
        if (sum) {
          sum[0] += value;
          sum[1] += 1;
        } else sums.set(hour, [value, 1]);
      }
    });
  }

  result(): SeriesData[] {
    return this.mapping.series.map((series, i) => ({
      ...series,
      hours: [...this.hours[i]!.entries()].sort(([a], [b]) => a - b).map(([t, [sum, n]]) => [t, sum, n]),
      bins: { ...this.bins[i]! },
    }));
  }
}
