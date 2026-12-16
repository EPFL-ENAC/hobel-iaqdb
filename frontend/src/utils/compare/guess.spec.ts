import Papa from 'papaparse';
import { describe, expect, it } from 'vitest';
import { guessMapping, previewRow, roomOfFile } from './guess';
import { levelsOf, pooledMeans } from './levels';
import { splitHeader } from './names';
import { HourSummer, MappedReader, mappingGap, type ColumnRole, type Mapping } from './parse';
import { templateCsv } from './template';
import { PARAMETERS } from './testParameters';

/** The header and rows of a CSV text, as the dialog's preview reads them. */
function table(text: string): { header: string[]; rows: string[][] } {
  const [header = [], ...rows] = Papa.parse<string[]>(text.trim(), { skipEmptyLines: 'greedy' }).data;
  return { header, rows };
}

function guess(text: string, fileName = 'office.csv') {
  const { header, rows } = table(text);
  return guessMapping(header, rows, PARAMETERS, fileName);
}

/** Read a whole CSV text under a mapping, as the worker does. */
function read(text: string, mapping: Mapping) {
  const { rows } = table(text);
  const summer = new HourSummer(PARAMETERS, 10);
  const reader = new MappedReader(summer, mapping);
  rows.forEach((cells, i) => reader.add(cells, i + 2));
  return summer.result();
}

const reading = (parameter: string, unit: string): ColumnRole => ({ kind: 'reading', parameter, unit });

describe('splitHeader', () => {
  it.each([
    ['CO2 (ppm)', 'co2', 'ppm'],
    ['co2_ppm', 'co2', 'ppm'],
    ['CO₂ [ppm]', 'co2', 'ppm'],
    ['CO2 ppb', 'co2', 'ppb'],
    ['Temp (°C)', 'air_temperature', '°C'],
    ['Temperature °F', 'air_temperature', '°F'],
    ['T', 'air_temperature', null],
    ['RH%', 'relative_humidity', '%'],
    ['Humidity', 'relative_humidity', null],
    ['PM2.5', 'pm2_5', null],
    ['pm25 (µg/m³)', 'pm2_5', 'µg/m³'],
  ])('reads %s', (header, slug, unit) => {
    const split = splitHeader(header, PARAMETERS);
    expect(split?.parameter.slug).toBe(slug);
    expect(split?.unit).toBe(unit);
  });

  it('gives null for a column that is no pollutant', () => {
    expect(splitHeader('Battery', PARAMETERS)).toBeNull();
  });
});

describe('guessMapping', () => {
  it('reads the template with no question', () => {
    const result = guess(templateCsv());
    expect(result.template).toBe(true);
    expect(mappingGap(result.mapping)).toBeNull();
  });

  it('guesses a wide logger export', () => {
    const result = guess(`
Date;CO2 (ppm);Temp (°C);RH (%);Battery
04.03.2024 08:00;480;21,5;40;OK
04.03.2024 09:00;520;21,7;41;OK
`);
    expect(result.template).toBe(false);
    expect(result.ambiguousDates).toBe(false);
    expect(result.mapping.roles).toEqual([
      { kind: 'time' },
      reading('co2', 'ppm'),
      reading('air_temperature', '°C'),
      reading('relative_humidity', '%'),
      { kind: 'ignore' },
    ]);
    expect(result.mapping.space).toBe('office');
    expect(mappingGap(result.mapping)).toBeNull();
  });

  it('gives a pollutant with no unit in its header its usual unit', () => {
    const result = guess('timestamp,co2\n2024-03-04 08:00,480');
    expect(result.mapping.roles[1]).toEqual(reading('co2', 'ppm'));
  });

  it('joins a date column and a time column', () => {
    const result = guess(`
Date,Time,Room,CO2
2024-03-04,08:00,A,480
2024-03-04,09:00,A,520
`);
    expect(result.mapping.roles.slice(0, 3)).toEqual([{ kind: 'date' }, { kind: 'clock' }, { kind: 'space' }]);
    expect(previewRow(table('a\n2024-03-04,09:00,A,520').rows[0]!, result.mapping, PARAMETERS)).toEqual({
      time: Date.parse('2024-03-04T09:00:00Z'),
      space: 'A',
      readings: [{ parameter: 'co2', value: '520', unit: 'ppm' }],
    });
  });

  it('asks the day order only when both orders read', () => {
    expect(guess('Date,CO2\n04/03/2024 08:00,480\n05/03/2024 08:00,500').ambiguousDates).toBe(true);
    expect(guess('Date,CO2\n04/03/2024 08:00,480\n25/03/2024 08:00,500').ambiguousDates).toBe(false);
  });

  it('reads Excel serial numbers only under a time header', () => {
    expect(guess('Time,CO2\n45355.25,480').mapping.roles[0]).toEqual({ kind: 'time' });
    expect(guess('Pressure,CO2\n45355,480').mapping.roles[0]).toEqual(reading('air_pressure', 'hPa'));
    expect(guess('Counter,CO2\n45355,480').mapping.roles[0]).toEqual({ kind: 'ignore' });
  });

  it('guesses a long file with other column names', () => {
    const result = guess(`
Datetime,Sensor,Variable,Reading,Units
2024-03-04 08:00,A,CO2,480,ppm
`);
    expect(result.template).toBe(false);
    expect(result.mapping.roles.map((r) => r.kind)).toEqual(['time', 'space', 'parameter', 'value', 'unit']);
  });

  it('names the room after the file', () => {
    expect(roomOfFile('Classroom 3.csv')).toBe('Classroom 3');
    expect(roomOfFile('.csv')).toBe('My room');
  });
});

describe('MappedReader', () => {
  it('gives the same levels for a wide file and the long file of the same readings', () => {
    const wide = `
Date;CO2 (ppm);Temp (°F)
04.03.2024 08:00;480;70,5
04.03.2024 08:30;500;71
05.03.2024 09:00;NA;72
`;
    const long = `
timestamp,space_id,parameter,value,unit
2024-03-04T08:00:00,office,co2,480,ppm
2024-03-04T08:00:00,office,air_temperature,"70,5",°F
2024-03-04T08:30:00,office,co2,500,ppm
2024-03-04T08:30:00,office,air_temperature,71,°F
2024-03-05T09:00:00,office,co2,NA,ppm
2024-03-05T09:00:00,office,air_temperature,72,°F
`;
    const wideSeries = read(wide, guess(wide).mapping);
    const longSeries = read(long, guess(long).mapping);
    for (const parameter of ['co2', 'air_temperature'])
      for (const grain of ['hour', 'day', 'space'] as const)
        expect(levelsOf(pooledMeans(wideSeries, parameter, grain))).toEqual(
          levelsOf(pooledMeans(longSeries, parameter, grain)),
        );
    expect(wideSeries.find((s) => s.parameter === 'co2')?.bins).toMatchObject({ loaded: 2, missing: 1 });
  });

  it('puts the whole file in the room given when no column holds one', () => {
    const series = read('Date,CO2\n2024-03-04 08:00,480', {
      roles: [{ kind: 'time' }, reading('co2', 'ppm')],
      dates: 'dmy',
      space: 'Kitchen',
    });
    expect(series.map((s) => s.space)).toEqual(['Kitchen']);
  });

  it('counts a time that does not read', () => {
    const series = read('Date,CO2\nyesterday,480', {
      roles: [{ kind: 'time' }, reading('co2', 'ppm')],
      dates: 'dmy',
      space: 'Kitchen',
    });
    expect(series[0]?.bins).toMatchObject({ loaded: 0, unparseable_timestamp: 1 });
  });
});
