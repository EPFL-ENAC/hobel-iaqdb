import { describe, expect, it } from 'vitest';
import { dateOrderOf, parseClock, parseDateTime, parseSerial } from './dates';

const at = (iso: string) => Date.parse(`${iso}Z`);

describe('parseDateTime', () => {
  it.each([
    ['2024-03-04T08:00:00', 'dmy', '2024-03-04T08:00:00'],
    ['2024-03-04 08:00', 'dmy', '2024-03-04T08:00:00'],
    ['2024/03/04 08:00:30', 'mdy', '2024-03-04T08:00:30'],
    ['2024-03-04', 'dmy', '2024-03-04T00:00:00'],
    ['04.03.2024 08:00', 'mdy', '2024-03-04T08:00:00'],
    ['04.03.24 08:00:15', 'dmy', '2024-03-04T08:00:15'],
    ['04/03/2024 08:00', 'dmy', '2024-03-04T08:00:00'],
    ['04/03/2024 08:00', 'mdy', '2024-04-03T08:00:00'],
    ['3/4/2024 8:00 PM', 'mdy', '2024-03-04T20:00:00'],
    ['12/4/2024 12:00 AM', 'mdy', '2024-12-04T00:00:00'],
    ['03/04/2024 10:15:30.250', 'mdy', '2024-03-04T10:15:30'],
    ['03/04/2024 10:15:30,250', 'dmy', '2024-04-03T10:15:30'],
  ] as const)('reads %s (%s)', (cell, order, iso) => {
    expect(parseDateTime(cell, order)).toBe(at(iso));
  });

  it('drops a time zone and keeps the clock time', () => {
    expect(parseDateTime('2024-03-04T08:00:00+01:00', 'dmy')).toBe(at('2024-03-04T08:00:00'));
    expect(parseDateTime('2024-03-04 08:00 Z', 'dmy')).toBe(at('2024-03-04T08:00:00'));
  });

  it.each(['', 'abc', '480', '21.5', '29.02.2023 12:00', '2024-13-01', '25/03/2024 25:00'])('rejects %j', (cell) => {
    expect(parseDateTime(cell, 'dmy')).toBeNull();
  });

  it('rejects a day that is not in the month only in the order asked', () => {
    expect(parseDateTime('25/03/2024', 'mdy')).toBeNull();
    expect(parseDateTime('25/03/2024', 'dmy')).toBe(at('2024-03-25T00:00:00'));
  });
});

describe('parseSerial', () => {
  it('reads an Excel serial number', () => {
    expect(parseSerial('45355')).toBe(at('2024-03-04T00:00:00'));
    expect(parseSerial('45355.5')).toBe(at('2024-03-04T12:00:00'));
  });

  it('rejects numbers far from a date', () => {
    expect(parseSerial('480')).toBeNull();
    expect(parseSerial('101325')).toBeNull();
  });
});

describe('parseClock', () => {
  it('reads a time of day', () => {
    expect(parseClock('08:30')).toBe((8 * 60 + 30) * 60_000);
    expect(parseClock('8:30:15 PM')).toBe(((20 * 60 + 30) * 60 + 15) * 1000);
  });

  it('rejects a date or a number', () => {
    expect(parseClock('2024-03-04')).toBeNull();
    expect(parseClock('21.5')).toBeNull();
    expect(parseClock('24:00')).toBeNull();
  });
});

describe('dateOrderOf', () => {
  it('asks only when both orders read', () => {
    expect(dateOrderOf(['04/03/2024 08:00', '05/03/2024 08:00'])).toEqual({ order: 'dmy', ambiguous: true });
  });

  it('takes the order that reads every cell', () => {
    expect(dateOrderOf(['04/03/2024', '25/03/2024'])).toEqual({ order: 'dmy', ambiguous: false });
    expect(dateOrderOf(['03/04/2024', '03/25/2024'])).toEqual({ order: 'mdy', ambiguous: false });
    expect(dateOrderOf(['03/04/2024 08:00:00.5', '03/25/2024 08:00:00.5'])).toEqual({ order: 'mdy', ambiguous: false });
  });

  it('does not ask for dates that read one way', () => {
    expect(dateOrderOf(['2024-03-04', '04.03.2024'])).toEqual({ order: 'dmy', ambiguous: false });
  });
});
