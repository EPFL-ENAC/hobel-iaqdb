/**
 * The dates and times of a reader's own file, for "Compare my data" (#234),
 * when its columns are matched by hand: ISO 8601, `DD.MM.YYYY`, `DD/MM/YYYY`
 * or `MM/DD/YYYY`, `YYYY/MM/DD`, with or without a time, and Excel serial
 * numbers. A file in the template layout reads its timestamps with the
 * stricter `parseTime` of parse.ts, as the data upload does.
 *
 * Each time is the wall clock read as UTC, in ms: a trailing offset or Z is
 * dropped and the clock kept, as the data upload does. Fractions of a second
 * are dropped: they never change the hour.
 *
 * No import of Vue or Quasar: the Web Worker and Vitest run this module.
 */

/** Which of the first two numbers of `04/03/2024` is the day. */
export type DateOrder = 'dmy' | 'mdy';

/** A trailing UTC offset or Z after a clock time. */
export const TZ_SUFFIX = /(\d{2}:\d{2}(:\d{2}(\.\d+)?)?)\s*(Z|[+-]\d{2}:?\d{2})$/;
const CLOCK = String.raw`(\d{1,2}):(\d{2})(?::(\d{2})(?:[.,]\d+)?)?(?:\s*([AaPp])\.?[Mm]\.?)?`;
const YEAR_FIRST = new RegExp(String.raw`^(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})(?:(?:T|\s+|,\s*)${CLOCK})?$`);
/** a dot between the parts: the day comes first, in every country that writes it */
const DOTTED = new RegExp(String.raw`^(\d{1,2})\.(\d{1,2})\.(\d{4}|\d{2})(?:(?:\s+|,\s*)${CLOCK})?$`);
/** a slash or a dash: the order depends on the country */
const SLASHED = new RegExp(String.raw`^(\d{1,2})[/-](\d{1,2})[/-](\d{4}|\d{2})(?:(?:T|\s+|,\s*)${CLOCK})?$`);
const CLOCK_ONLY = new RegExp(`^${CLOCK}$`);
const SERIAL = /^\d{5}(\.\d+)?$/;
/** day 0 of the Excel serial numbers, 30 December 1899 */
const EXCEL_EPOCH = Date.UTC(1899, 11, 30);
/** the serial numbers of 1 January 1970 and 1 January 2100: a pressure of 101325 Pa is no date */
const SERIAL_RANGE = [25_569, 73_051] as const;

/** The parts of one date and time, before the check that they exist. */
interface Parts {
  year: number;
  month: number;
  day: number;
  hour: number;
  minute: number;
  second: number;
}

function timeOf({ year, month, day, hour, minute, second }: Parts): number | null {
  if (month < 1 || month > 12 || day < 1 || hour > 23 || minute > 59 || second > 59) return null;
  const time = Date.UTC(year, month - 1, day, hour, minute, second);
  // refuse a day the month does not have, such as 31 April
  return new Date(time).getUTCDate() === day ? time : null;
}

/** `24` is 2024: a file of readings holds no year before 2000. */
function fullYear(text: string): number {
  const year = Number(text);
  return text.length === 2 ? 2000 + year : year;
}

/** hour, minute and second of the clock groups of a match, from `first` on; AM and PM to 24 hours */
function clockOf(match: RegExpExecArray, first: number): [number, number, number] | null {
  const [hour, minute, second] = [first, first + 1, first + 2].map((i) => Number(match[i] ?? 0)) as [
    number,
    number,
    number,
  ];
  const half = match[first + 3]?.toLowerCase();
  if (!half) return [hour, minute, second];
  if (hour < 1 || hour > 12) return null;
  return [(hour % 12) + (half === 'p' ? 12 : 0), minute, second];
}

function clean(text: string): string {
  return text.trim().replace(TZ_SUFFIX, '$1');
}

/** The date and time of a cell, in ms with the clock read as UTC, or null. */
export function parseDateTime(text: string, order: DateOrder): number | null {
  const cell = clean(text);
  if (!cell) return null;
  let match = YEAR_FIRST.exec(cell);
  if (match) {
    const clock = clockOf(match, 4);
    if (!clock) return null;
    const [year, month, day] = [1, 2, 3].map((i) => Number(match![i])) as [number, number, number];
    return timeOf({ year, month, day, hour: clock[0], minute: clock[1], second: clock[2] });
  }
  const dotted = DOTTED.exec(cell);
  match = dotted ?? SLASHED.exec(cell);
  if (match) {
    const clock = clockOf(match, 4);
    if (!clock) return null;
    // the separator of the date decides, not a dot in the fraction of a second
    const dayFirst = !!dotted || order === 'dmy';
    const [a, b] = [Number(match[1]), Number(match[2])];
    return timeOf({
      year: fullYear(match[3]!),
      month: dayFirst ? b : a,
      day: dayFirst ? a : b,
      hour: clock[0],
      minute: clock[1],
      second: clock[2],
    });
  }
  return null;
}

/** An Excel serial number, such as 45355.5 for 4 March 2024 12:00, or null. */
export function parseSerial(text: string): number | null {
  const cell = text.trim();
  if (!SERIAL.test(cell)) return null;
  const serial = Number(cell);
  if (serial < SERIAL_RANGE[0] || serial >= SERIAL_RANGE[1]) return null;
  // to the second: a serial number holds the time as a fraction of a day
  return EXCEL_EPOCH + Math.round(serial * 86_400) * 1000;
}

/** A clock time alone, such as `08:00` or `8:00 PM`, in ms after midnight, or null. */
export function parseClock(text: string): number | null {
  const match = CLOCK_ONLY.exec(clean(text));
  if (!match) return null;
  const clock = clockOf(match, 1);
  if (!clock || clock[0] > 23 || clock[1] > 59 || clock[2] > 59) return null;
  return ((clock[0] * 60 + clock[1]) * 60 + clock[2]) * 1000;
}

/** Whether a cell has a clock time, so that it is a date and a time, not a date alone. */
export function hasClock(text: string): boolean {
  return /\d:\d{2}/.test(text);
}

/**
 * The day order of a column of dates: the one that reads every cell. A cell
 * such as `25/03/2024` reads only day first; `04/03/2024` reads both ways,
 * and then `ambiguous` is true and the reader chooses.
 */
export function dateOrderOf(cells: string[]): { order: DateOrder; ambiguous: boolean } {
  const dates = cells.filter((c) => SLASHED.test(clean(c)));
  const reads = (order: DateOrder) => dates.every((c) => parseDateTime(c, order) !== null);
  const [dmy, mdy] = [reads('dmy'), reads('mdy')];
  if (dmy && !mdy) return { order: 'dmy', ambiguous: false };
  if (mdy && !dmy) return { order: 'mdy', ambiguous: false };
  // both or neither: day first, the order of most of the world, and a question when both read
  return { order: 'dmy', ambiguous: dmy && dates.length > 0 };
}
