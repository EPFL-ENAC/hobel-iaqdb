import { describe, expect, it } from 'vitest';
import { reactive } from 'vue';
import {
  FileError,
  HourSummer,
  missingColumns,
  parameterUnits,
  parseTime,
  parseValue,
  unitName,
  type FileProblem,
} from './parse';
import { TEMPLATE_ROWS, templateCsv } from './template';

const PARAMETERS = [
  {
    slug: 'co2',
    label: 'Carbon dioxide',
    unit: 'ppm',
    conversions: { ppm: { factor: 1, offset: 0 }, ppb: { factor: 0.001, offset: 0 } },
  },
  { slug: 'pm2_5', label: 'PM2.5', unit: 'µg/m³', conversions: { 'µg/m³': { factor: 1, offset: 0 } } },
  { slug: 'air_temperature', label: 'Air temperature', unit: '°C', conversions: { '°C': { factor: 1, offset: 0 } } },
];

function row(timestamp: string, space: string, parameter: string, value: string, unit: string) {
  return { timestamp, space_id: space, parameter, value, unit };
}

function problemOf(add: () => void): FileProblem {
  try {
    add();
  } catch (error) {
    if (error instanceof FileError) return error.problem;
    throw error;
  }
  throw new Error('no problem');
}

describe('parseTime', () => {
  const at = Date.UTC(2024, 1, 29, 13, 5, 0);

  it('reads ISO 8601 with a T or a space', () => {
    expect(parseTime('2024-02-29 13:05')).toBe(at);
    expect(parseTime('2024-02-29T13:05:00')).toBe(at);
  });

  it('drops a trailing offset and keeps the wall clock', () => {
    expect(parseTime('2024-02-29T13:05:00Z')).toBe(at);
    expect(parseTime('2024-02-29T13:05:00+02:00')).toBe(at);
    expect(parseTime('2024-02-29 13:05:00.250-0500')).toBe(at);
  });

  it('refuses a time that does not exist or another layout', () => {
    expect(parseTime('2023-02-29 13:05')).toBeNull();
    expect(parseTime('2024-02-29 24:00')).toBeNull();
    expect(parseTime('29.02.2024 13:05')).toBeNull();
    expect(parseTime('')).toBeNull();
  });
});

describe('parseValue', () => {
  it('reads the missing markers, the decimal comma and refuses text', () => {
    expect(parseValue(' na ')).toEqual({ kind: 'missing' });
    expect(parseValue('')).toEqual({ kind: 'missing' });
    expect(parseValue('21,5')).toEqual({ kind: 'value', value: 21.5 });
    expect(parseValue('-1e3')).toEqual({ kind: 'value', value: -1000 });
    expect(parseValue('1,000,5')).toEqual({ kind: 'unparseable' });
    expect(parseValue('1.5 K')).toEqual({ kind: 'unparseable' });
    expect(parseValue('inf')).toEqual({ kind: 'unparseable' });
  });
});

describe('the header', () => {
  it('names the missing columns, whatever the case and the spaces', () => {
    expect(missingColumns(['Timestamp', ' SPACE_ID', 'parameter', 'value', 'unit', 'comment'])).toEqual([]);
    expect(missingColumns(['Timestamp', 'CO2 [ppm]'])).toEqual(['space_id', 'parameter', 'value', 'unit']);
  });
});

describe('HourSummer', () => {
  it('sums one series per space and pollutant, in the canonical unit', () => {
    const summer = new HourSummer(PARAMETERS, 10);
    summer.add(row('2024-03-04T08:00', 'Room 1', 'co2', '400000', 'ppb'), 2);
    summer.add(row('2024-03-04T08:30', 'Room 1', 'CO2', '500', 'PPM'), 3);
    summer.add(row('2024-03-04T08:30', 'Room 2', 'co2', 'NA', 'ppm'), 4);
    summer.add(row('', '', '', '', ''), 5);
    summer.add(row('2024-03-04T09:00', 'Room 1', 'PM2.5', '12', 'ug/m3'), 6);
    const [room1, room2, pm] = summer.result();
    expect(room1).toMatchObject({ space: 'Room 1', parameter: 'co2', hours: [[Date.UTC(2024, 2, 4, 8), 900, 2]] });
    expect(room2!.bins).toEqual({ loaded: 0, missing: 1, unparseable_value: 0, unparseable_timestamp: 0 });
    expect(pm).toMatchObject({ parameter: 'pm2_5', hours: [[Date.UTC(2024, 2, 4, 9), 12, 1]] });
  });

  it('stops on a row it cannot place, with its row', () => {
    const summer = new HourSummer(PARAMETERS, 10);
    expect(problemOf(() => summer.add(row('2024-03-04T08:00', '', 'co2', '1', 'ppm'), 7))).toEqual({
      code: 'space',
      row: 7,
    });
    expect(problemOf(() => summer.add(row('2024-03-04T08:00', 'A', 'Carbon', '1', 'ppm'), 8))).toEqual({
      code: 'parameter',
      row: 8,
      value: 'Carbon',
    });
    expect(problemOf(() => summer.add(row('2024-03-04T08:00', 'A', 'co2', '1', '%'), 9))).toEqual({
      code: 'unit',
      row: 9,
      value: '%',
      parameter: 'co2',
      units: ['ppm', 'ppb'],
    });
  });

  it('refuses more pollutants than the limit', () => {
    const summer = new HourSummer(PARAMETERS, 2);
    summer.add(row('2024-03-04T08:00', 'A', 'co2', '1', 'ppm'), 2);
    summer.add(row('2024-03-04T08:00', 'B', 'pm2_5', '1', 'µg/m³'), 3);
    summer.add(row('2024-03-04T08:00', 'C', 'co2', '1', 'ppm'), 4);
    expect(problemOf(() => summer.add(row('2024-03-04T08:00', 'A', 'air_temperature', '1', '°C'), 5))).toEqual({
      code: 'too_many',
      max: 2,
    });
  });

  it('reads every row of the template', () => {
    const summer = new HourSummer(PARAMETERS, 10);
    TEMPLATE_ROWS.forEach(([timestamp, space, parameter, value, unit], i) =>
      summer.add(row(timestamp!, space!, parameter!, value!, unit!), i + 2),
    );
    const series = summer.result();
    expect(series).toHaveLength(4);
    expect(series.every((s) => s.bins.loaded === 5)).toBe(true);
    expect(templateCsv().split('\n')[0]).toBe('timestamp,space_id,parameter,value,unit');
  });
});

describe('unitName', () => {
  it('reads the units without the special signs', () => {
    expect(unitName('µg/m³')).toBe(unitName('ug/m3'));
    expect(unitName('°C')).toBe(unitName('c'));
  });
});

describe('parameterUnits', () => {
  it('gives the worker plain objects, which a reactive schema is not', () => {
    // the dialog reads the pollutants from the store, where they are reactive
    const schema = reactive({
      parameters: [
        { slug: 'co2', label: 'Carbon dioxide', unit: 'ppm', conversions: { ppm: { factor: 1, offset: 0 } } },
      ],
    });
    expect(() => structuredClone(schema.parameters)).toThrow();
    const units = parameterUnits(schema.parameters);
    expect(structuredClone(units)).toEqual([
      { slug: 'co2', label: 'Carbon dioxide', unit: 'ppm', conversions: { ppm: { factor: 1, offset: 0 } } },
    ]);
  });
});
