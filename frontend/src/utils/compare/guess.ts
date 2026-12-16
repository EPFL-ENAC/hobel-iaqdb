/**
 * The first guess of what each column of a reader's file holds, for "Compare
 * my data" (#234). The dialog shows the guess in its "Match your columns"
 * step; for most logger exports the reader only clicks Compare.
 *
 * No import of Vue or Quasar: Vitest runs this module.
 */
import { dateOrderOf, hasClock, parseClock, parseDateTime, parseSerial } from './dates';
import { matchParameter, nameKey, splitHeader, type ParameterUnits } from './names';
import { parseValue, templateMapping, timeOfRow, type ColumnRole, type Mapping } from './parse';

/** Header names, as nameKey writes them, of the columns that are not readings. */
const NAMES: Partial<Record<ColumnRole['kind'], string[]>> = {
  time: ['timestamp', 'time', 'datetime', 'date', 'zeit', 'datum', 'heure', 'dateheure', 'zeitstempel', 'localtime'],
  space: [
    'spaceid',
    'space',
    'room',
    'roomname',
    'location',
    'sensor',
    'sensorid',
    'device',
    'deviceid',
    'raum',
    'salle',
  ],
  parameter: ['parameter', 'pollutant', 'variable', 'measurand', 'quantity', 'metric', 'type'],
  value: ['value', 'reading', 'measurement', 'wert', 'valeur', 'concentration'],
  unit: ['unit', 'units', 'realunit', 'einheit', 'unite'],
};

export interface Guess {
  mapping: Mapping;
  /** the dates read both day first and month first: the reader chooses */
  ambiguousDates: boolean;
  /** the file is in the template layout: it reads as it is, with no question */
  template: boolean;
}

/** The non-empty cells of a column in the first rows. */
function cellsOf(rows: string[][], column: number): string[] {
  return rows.map((r) => (r[column] ?? '').trim()).filter((c) => c !== '');
}

/** What the cells of a column read as: a date and a time, a date, a time of day, or none. */
function timeKind(cells: string[], timeName: boolean): 'time' | 'date' | 'clock' | null {
  if (!cells.length) return null;
  if (cells.every((c) => parseDateTime(c, 'dmy') !== null || parseDateTime(c, 'mdy') !== null))
    return cells.some(hasClock) ? 'time' : 'date';
  if (cells.every((c) => parseClock(c) !== null)) return 'clock';
  // Excel serial numbers only under a header of time: a column of 45000 Pa is no date
  if (timeName && cells.every((c) => parseSerial(c) !== null)) return 'time';
  return null;
}

/** Whether the cells of a column are readings: numbers or missing markers. */
function numeric(cells: string[]): boolean {
  return cells.length > 0 && cells.every((c) => parseValue(c).kind !== 'unparseable');
}

/** The room of a file without a room column: its name without `.csv`. */
export function roomOfFile(fileName: string): string {
  return fileName.replace(/\.(csv|txt|tsv)$/i, '').trim() || 'My room';
}

/**
 * Guess the mapping of a file from its header and its first rows. Each role
 * that is not a reading goes to one column at most, the first that fits.
 */
export function guessMapping(
  header: string[],
  rows: string[][],
  parameters: ParameterUnits[],
  fileName: string,
): Guess {
  const template = templateMapping(header);
  const timeCells = template
    ? cellsOf(
        rows,
        header.findIndex((h) => h.trim().toLowerCase() === 'timestamp'),
      )
    : [];
  // the template layout with ISO timestamps reads as it is; with other dates it goes through the matching
  if (template && timeKind(timeCells, true) && timeCells.every((c) => /^\d{4}-\d{1,2}-\d{1,2}/.test(c)))
    return { mapping: template, ambiguousDates: false, template: true };

  const taken = new Set<ColumnRole['kind']>();
  const roles = header.map((name, column): ColumnRole => {
    const key = nameKey(name);
    const cells = cellsOf(rows, column);
    const named = (kind: ColumnRole['kind']) => !taken.has(kind) && !!NAMES[kind]?.includes(key);
    const take = (role: ColumnRole): ColumnRole => {
      taken.add(role.kind);
      return role;
    };
    const time = timeKind(cells, !!NAMES.time?.includes(key));
    if (time && !taken.has(time) && !(time !== 'time' && taken.has('time'))) return take({ kind: time });
    for (const kind of ['space', 'parameter', 'unit'] as const) if (named(kind)) return take({ kind });
    if (named('value') && numeric(cells)) return take({ kind: 'value' });
    const split = splitHeader(name, parameters);
    if (split && (numeric(cells) || !cells.length))
      return { kind: 'reading', parameter: split.parameter.slug, unit: split.unit ?? split.parameter.unit };
    return { kind: 'ignore' };
  });

  // a long file: the readings guessed from headers such as `co2` are not columns of readings
  const long = taken.has('parameter') || taken.has('value');
  const mapping: Mapping = {
    roles: long ? roles.map((r) => (r.kind === 'reading' ? { kind: 'ignore' } : r)) : roles,
    dates: 'dmy',
    space: roomOfFile(fileName),
  };
  const dateColumn = mapping.roles.findIndex((r) => r.kind === 'time' || r.kind === 'date');
  const { order, ambiguous } = dateOrderOf(dateColumn < 0 ? [] : cellsOf(rows, dateColumn));
  mapping.dates = order;
  return { mapping, ambiguousDates: ambiguous, template: false };
}

/** One reading of the preview line: a pollutant, its value as the file has it and its unit. */
export interface PreviewReading {
  parameter: string;
  value: string;
  unit: string;
}

/** What one row reads as under a mapping, for the preview line of the dialog. */
export interface PreviewRow {
  time: number | null;
  space: string;
  readings: PreviewReading[];
}

/** One row of the file as the mapping reads it, with no error: the dialog shows it. */
export function previewRow(cells: string[], mapping: Mapping, parameters: ParameterUnits[]): PreviewRow {
  const cellOf = (kind: ColumnRole['kind']) => {
    const i = mapping.roles.findIndex((r) => r.kind === kind);
    return i < 0 ? null : (cells[i] ?? '').trim();
  };
  const readings: PreviewReading[] = [];
  const name = cellOf('parameter');
  if (name !== null) {
    const parameter = matchParameter(name, parameters);
    readings.push({
      parameter: parameter?.slug ?? name,
      value: cellOf('value') ?? '',
      unit: cellOf('unit') ?? parameter?.unit ?? '',
    });
  }
  mapping.roles.forEach((role, i) => {
    if (role.kind === 'reading')
      readings.push({ parameter: role.parameter, value: (cells[i] ?? '').trim(), unit: role.unit });
  });
  return { time: timeOfRow(cells, mapping), space: cellOf('space') ?? mapping.space, readings };
}
