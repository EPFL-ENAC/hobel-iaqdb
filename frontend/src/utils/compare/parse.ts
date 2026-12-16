/**
 * The reading of a reader's own CSV file in the browser, for "Compare my data"
 * (#234, backend/docs/234-compare-my-data.md). The file never leaves the
 * browser.
 *
 * A file in the template layout, the long layout of the data upload (one row
 * per reading, with the columns of FILE_COLUMNS), reads as it is. Any other
 * file reads through a Mapping: what each column holds, as the reader matched
 * it in the dialog (guess.ts makes the first guess). The value and time rules
 * of the template layout copy the data upload
 * (`backend/api/services/measurement.py`): the missing markers, the decimal
 * comma, the dropped UTC offset, the bin order and the conversion
 * `value * factor + offset`. The parity fixture of
 * `backend/tests/compare_parity/` keeps them equal (levels.spec.ts).
 *
 * No import of Vue or Quasar: the Web Worker and Vitest run this module.
 */
import { parseClock, parseDateTime, parseSerial, type DateOrder } from './dates';
import { matchParameter, matchUnit, type ParameterUnits } from './names';

export { unitName, type ParameterUnits } from './names';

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

/**
 * The pollutants as plain objects, for the message to the worker. The schema
 * in the store is reactive, and postMessage cannot copy a reactive proxy: it
 * throws a DataCloneError.
 */
export function parameterUnits(parameters: ParameterUnits[]): ParameterUnits[] {
  return parameters.map(({ slug, label, unit, conversions }) => ({
    slug,
    label,
    unit,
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

const HOUR = 3_600_000;

interface Series extends SeriesData {
  sums: Map<number, [number, number]>;
}

/**
 * Sums the readings of a file into hours: one series for each space and
 * pollutant. Each value is binned in the order of the data upload: missing,
 * then the value, then the time. A reading of an unknown pollutant or in a
 * unit the pollutant does not accept throws a FileError: the reader fixes
 * the file, or the matching of its columns.
 */
export class HourSummer {
  private readonly series = new Map<string, Series>();

  constructor(
    readonly parameters: ParameterUnits[],
    private readonly maxParameters: number,
  ) {}

  /** One row of a file in the template layout; `row` is its row in a spreadsheet, the header being row 1. */
  add(cells: Record<string, string | undefined>, row: number): void {
    const cell = (name: FileColumn) => (cells[name] ?? '').trim();
    if (FILE_COLUMNS.every((name) => cell(name) === '')) return;
    const space = cell('space_id');
    if (!space) throw new FileError({ code: 'space', row });
    const parameter = this.parameterOf(cell('parameter'), row);
    this.reading(
      space,
      parameter,
      this.unitOf(parameter, cell('unit'), row),
      cell('value'),
      parseTime(cell('timestamp')),
    );
  }

  /** The pollutant a cell names, or a FileError. */
  parameterOf(text: string, row: number): ParameterUnits {
    const parameter = matchParameter(text, this.parameters);
    if (!parameter) throw new FileError({ code: 'parameter', row, value: text.trim() });
    return parameter;
  }

  /** The unit a cell names for a pollutant, or a FileError. */
  unitOf(parameter: ParameterUnits, text: string, row: number): string {
    const unit = matchUnit(text, parameter);
    if (unit) return unit;
    const units = Object.keys(parameter.conversions);
    throw new FileError({ code: 'unit', row, value: text.trim(), parameter: parameter.slug, units });
  }

  /** One reading: its value cell as it is in the file, its time or null if it does not read. */
  reading(space: string, parameter: ParameterUnits, unit: string, text: string, time: number | null): void {
    const series = this.seriesOf(space, parameter.slug);
    const value = parseValue(text);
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

/** What one column of a file holds, as the reader matched it. */
export type ColumnRole =
  | { kind: 'ignore' }
  /** the date and the time in one cell */
  | { kind: 'time' }
  /** the date alone; with a clock column, the two are joined */
  | { kind: 'date' }
  /** the time of day alone, next to a date column */
  | { kind: 'clock' }
  | { kind: 'space' }
  /** long files: the name of the pollutant of the row */
  | { kind: 'parameter' }
  /** long files: the reading of the row */
  | { kind: 'value' }
  /** long files: the unit of the row */
  | { kind: 'unit' }
  /** wide files: the readings of one pollutant, in one unit */
  | { kind: 'reading'; parameter: string; unit: string };

export type RoleKind = ColumnRole['kind'];

/** How a file reads: what each column holds, by its place in the header. */
export interface Mapping {
  roles: ColumnRole[];
  /** the day order of dates such as 04/03/2024; `iso` reads ISO 8601 alone, as the data upload */
  dates: DateOrder | 'iso';
  /** the room of every row, when no column holds the room */
  space: string;
}

/** What a mapping lacks before the file can read; null when it reads. */
export type MappingGap = 'time' | 'pollutant' | 'value' | 'mixed' | 'twice';

export function mappingGap(mapping: Mapping): MappingGap | null {
  const kinds = mapping.roles.map((r) => r.kind);
  const count = (kind: RoleKind) => kinds.filter((k) => k === kind).length;
  if (!count('time') && !count('date')) return 'time';
  const readings = mapping.roles.flatMap((r) => (r.kind === 'reading' ? [r.parameter] : []));
  const long = count('parameter') + count('value') + count('unit') > 0;
  if (long && readings.length) return 'mixed';
  if (!long && !readings.length) return 'pollutant';
  if (long && !count('parameter')) return 'pollutant';
  if (long && !count('value')) return 'value';
  if (new Set(readings).size < readings.length) return 'twice';
  return null;
}

/** The mapping of a header in the template layout, or null if the header lacks a column. */
export function templateMapping(header: string[]): Mapping | null {
  if (missingColumns(header).length) return null;
  const KINDS: Record<FileColumn, RoleKind> = {
    timestamp: 'time',
    space_id: 'space',
    parameter: 'parameter',
    value: 'value',
    unit: 'unit',
  };
  const seen = new Set<string>();
  const roles = header.map((name): ColumnRole => {
    const column = headerName(name) as FileColumn;
    // the first column of a name counts, as a header with keys does
    if (!(column in KINDS) || seen.has(column)) return { kind: 'ignore' };
    seen.add(column);
    return { kind: KINDS[column] } as ColumnRole;
  });
  return { roles, dates: 'iso', space: '' };
}

/** The time of a row under a mapping, or null if it does not read. */
export function timeOfRow(cells: string[], mapping: Mapping): number | null {
  const cellOf = (kind: RoleKind) => {
    const i = mapping.roles.findIndex((r) => r.kind === kind);
    return i < 0 ? null : (cells[i] ?? '');
  };
  const time = cellOf('time');
  if (time !== null) return readTime(time, mapping.dates);
  const date = cellOf('date');
  if (date === null) return null;
  const day = mapping.dates === 'iso' ? parseTime(date) : (parseDateTime(date, mapping.dates) ?? parseSerial(date));
  const clock = cellOf('clock');
  if (day === null || clock === null) return day;
  const since = parseClock(clock);
  return since === null ? null : day + since;
}

function readTime(text: string, dates: Mapping['dates']): number | null {
  if (dates === 'iso') return parseTime(text);
  return parseDateTime(text, dates) ?? parseSerial(text);
}

/**
 * Reads the rows of a file under a mapping into a HourSummer: one reading per
 * row in a long file, one per pollutant column in a wide one.
 */
export class MappedReader {
  private readonly index: Partial<Record<RoleKind, number>> = {};
  private readonly readings: { column: number; parameter: ParameterUnits; unit: string }[];

  constructor(
    readonly summer: HourSummer,
    private readonly mapping: Mapping,
  ) {
    mapping.roles.forEach((role, i) => {
      if (role.kind !== 'reading' && this.index[role.kind] === undefined) this.index[role.kind] = i;
    });
    this.readings = mapping.roles.flatMap((role, column) => {
      if (role.kind !== 'reading') return [];
      const parameter = summer.parameters.find((p) => p.slug === role.parameter);
      return parameter && parameter.conversions[role.unit] ? [{ column, parameter, unit: role.unit }] : [];
    });
  }

  /** One row of the file, as an array of cells; `row` is its row in a spreadsheet, the header being row 1. */
  add(cells: string[], row: number): void {
    const used = this.mapping.roles.map((role, i) => (role.kind === 'ignore' ? '' : (cells[i] ?? '').trim()));
    if (used.every((c) => c === '')) return;
    const cell = (kind: RoleKind) => {
      const i = this.index[kind];
      return i === undefined ? null : (cells[i] ?? '').trim();
    };
    const spaceCell = cell('space');
    const space = spaceCell ?? this.mapping.space.trim();
    if (!space) throw new FileError({ code: 'space', row });
    const time = timeOfRow(cells, this.mapping);
    const name = cell('parameter');
    if (name !== null) {
      const parameter = this.summer.parameterOf(name, row);
      const unitCell = cell('unit');
      const unit = unitCell === null ? parameter.unit : this.summer.unitOf(parameter, unitCell, row);
      this.summer.reading(space, parameter, unit, cell('value') ?? '', time);
      return;
    }
    for (const { column, parameter, unit } of this.readings)
      this.summer.reading(space, parameter, unit, cells[column] ?? '', time);
  }
}
