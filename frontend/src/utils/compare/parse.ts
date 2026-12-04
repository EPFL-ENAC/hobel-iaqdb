/**
 * The reading of a reader's own CSV file in the browser, for "Compare my data"
 * (#234, backend/docs/234-compare-my-data.md). The file never leaves the
 * browser.
 *
 * The file has one fixed layout, the long layout of the data upload: one row
 * per reading, with the columns of FILE_COLUMNS. Other columns are ignored.
 * The value and time rules copy the data upload
 * (`backend/api/services/measurement.py`): the missing markers, the decimal
 * comma, the dropped UTC offset, the bin order and the conversion
 * `value * factor + offset`. The parity fixture of
 * `backend/tests/compare_parity/` keeps them equal (levels.spec.ts).
 *
 * No import of Vue or Quasar: the Web Worker and Vitest run this module.
 */

/** The columns of the file, in the order of the template. */
export const FILE_COLUMNS = ['timestamp', 'space_id', 'parameter', 'value', 'unit'] as const;
export type FileColumn = (typeof FILE_COLUMNS)[number];

/** The cells that count as missing, after trim and upper case (MISSING_VALUES). */
export const MISSING_VALUES = ['', 'NA', 'N/A', 'NAN', 'NULL', 'NONE'];
const DECIMAL_COMMA = /^-?\d+,\d+$/;
const TZ_SUFFIX = /(\d{2}:\d{2}(:\d{2}(\.\d+)?)?)(Z|[+-]\d{2}:?\d{2})$/;
// a number as DuckDB casts it to DOUBLE: no thousands mark, no unit
const NUMBER = /^[+-]?(\d+\.?\d*|\.\d+)([eE][+-]?\d+)?$/;
const ISO = /^(\d{4})-(\d{1,2})-(\d{1,2})(?:[T ](\d{1,2}):(\d{2})(?::(\d{2})(?:\.\d+)?)?)?$/;

export type Bin = 'loaded' | 'missing' | 'unparseable_value' | 'unparseable_timestamp';
export type Bins = Record<Bin, number>;
export type Hemisphere = 'north' | 'south';

/** A pollutant of the database with the units it accepts, as /stats/schema gives it. */
export interface ParameterUnits {
  slug: string;
  conversions: Record<string, { factor: number; offset: number }>;
}

/**
 * The pollutants as plain objects, for the message to the worker. The schema
 * in the store is reactive, and postMessage cannot copy a reactive proxy: it
 * throws a DataCloneError.
 */
export function parameterUnits(parameters: ParameterUnits[]): ParameterUnits[] {
  return parameters.map(({ slug, conversions }) => ({
    slug,
    conversions: Object.fromEntries(
      Object.entries(conversions).map(([unit, { factor, offset }]) => [unit, { factor, offset }]),
    ),
  }));
}

/** The hours of one series: hour start (ms, wall clock as UTC), sum, count. */
export type HourSums = [number, number, number][];

/** One space and one pollutant of the file. */
export interface SeriesData {
  /** unique in the file */
  key: string;
  space: string;
  parameter: string;
  hours: HourSums;
  bins: Bins;
}

/** Why the file does not read, with the row of the file where it is. */
export type FileProblem =
  | { code: 'columns'; missing: string[] }
  | { code: 'space'; row: number }
  | { code: 'parameter'; row: number; value: string }
  | { code: 'unit'; row: number; value: string; parameter: string; units: string[] }
  | { code: 'too_many'; max: number };

export class FileError extends Error {
  constructor(readonly problem: FileProblem) {
    super(problem.code);
  }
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

/**
 * The wall-clock time of an ISO 8601 cell, in ms with the clock read as UTC,
 * or null. A trailing offset or Z is dropped and the clock kept, as the data
 * upload does. Fractions of a second are dropped: they never change the hour.
 */
export function parseTime(text: string): number | null {
  const match = ISO.exec(text.trim().replace(TZ_SUFFIX, '$1'));
  if (!match) return null;
  const [year, month, day, hour, minute, second] = [1, 2, 3, 4, 5, 6].map((i) => Number(match[i] ?? 0)) as [
    number,
    number,
    number,
    number,
    number,
    number,
  ];
  if (month < 1 || month > 12 || hour > 23 || minute > 59 || second > 59) return null;
  const time = Date.UTC(year, month - 1, day, hour, minute, second);
  // refuse a day the month does not have, such as 31 April
  return new Date(time).getUTCDate() === day ? time : null;
}

/** A header cell as the reader reads it: `Space_ID ` is `space_id`. */
export function headerName(name: string): string {
  return name.trim().toLowerCase();
}

/** The columns of FILE_COLUMNS that the header does not have. */
export function missingColumns(fields: string[]): FileColumn[] {
  const names = new Set(fields.map(headerName));
  return FILE_COLUMNS.filter((c) => !names.has(c));
}

/** `PM2.5` and `pm2_5` name one pollutant. */
function parameterName(text: string): string {
  return text
    .trim()
    .toLowerCase()
    .replace(/[\s.-]+/g, '_');
}

/** `ug/m3`, `µg/m³` and `UG/M3` name one unit; `C` is `°C`. */
export function unitName(text: string): string {
  return text.trim().toLowerCase().replace(/[µμ]/g, 'u').replace(/³/g, '3').replace(/²/g, '2').replace(/[°\s]/g, '');
}

const HOUR = 3_600_000;

interface Series extends SeriesData {
  sums: Map<number, [number, number]>;
}

/**
 * Sums the readings of a file into hours, row by row: one series for each
 * space and pollutant. Each value is binned in the order of the data upload:
 * missing, then the value, then the time. A row that names no space, an
 * unknown pollutant or a unit the pollutant does not accept throws a
 * FileError: the reader fixes the file.
 */
export class HourSummer {
  private readonly parameters: Map<string, ParameterUnits>;
  private readonly series = new Map<string, Series>();

  constructor(
    parameters: ParameterUnits[],
    private readonly maxParameters: number,
  ) {
    this.parameters = new Map(parameters.map((p) => [parameterName(p.slug), p]));
  }

  /** One row of the file; `row` is its row in a spreadsheet, the header being row 1. */
  add(cells: Record<string, string | undefined>, row: number): void {
    const cell = (name: FileColumn) => (cells[name] ?? '').trim();
    if (FILE_COLUMNS.every((name) => cell(name) === '')) return;
    const space = cell('space_id');
    if (!space) throw new FileError({ code: 'space', row });
    const parameter = this.parameters.get(parameterName(cell('parameter')));
    if (!parameter) throw new FileError({ code: 'parameter', row, value: cell('parameter') });
    const units = Object.keys(parameter.conversions);
    const unit = units.find((u) => unitName(u) === unitName(cell('unit')));
    if (!unit) throw new FileError({ code: 'unit', row, value: cell('unit'), parameter: parameter.slug, units });

    const series = this.seriesOf(space, parameter.slug);
    const value = parseValue(cell('value'));
    const time = parseTime(cell('timestamp'));
    if (value.kind === 'missing') series.bins.missing += 1;
    else if (value.kind === 'unparseable') series.bins.unparseable_value += 1;
    else if (time === null) series.bins.unparseable_timestamp += 1;
    else {
      series.bins.loaded += 1;
      const hour = Math.floor(time / HOUR) * HOUR;
      const { factor, offset } = parameter.conversions[unit]!;
      const converted = value.value * factor + offset;
      const sum = series.sums.get(hour);
      if (sum) {
        sum[0] += converted;
        sum[1] += 1;
      } else series.sums.set(hour, [converted, 1]);
    }
  }

  private seriesOf(space: string, parameter: string): Series {
    const key = JSON.stringify([space, parameter]);
    let series = this.series.get(key);
    if (!series) {
      const known = new Set([...this.series.values()].map((s) => s.parameter));
      if (!known.has(parameter) && known.size >= this.maxParameters)
        throw new FileError({ code: 'too_many', max: this.maxParameters });
      series = {
        key,
        space,
        parameter,
        hours: [],
        bins: { loaded: 0, missing: 0, unparseable_value: 0, unparseable_timestamp: 0 },
        sums: new Map(),
      };
      this.series.set(key, series);
    }
    return series;
  }

  /** The series in the order of their first row. */
  result(): SeriesData[] {
    return [...this.series.values()].map(({ key, space, parameter, sums, bins }) => ({
      key,
      space,
      parameter,
      hours: [...sums.entries()].sort(([a], [b]) => a - b).map(([t, [sum, n]]) => [t, sum, n]),
      bins: { ...bins },
    }));
  }
}
