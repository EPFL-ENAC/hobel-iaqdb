import { describe, expect, it } from 'vitest';
import { guessFormat, guessParameter, guessUnit, parseTime, parseValue, unitInName } from './parse';

const CO2 = {
  slug: 'co2',
  label: 'Carbon dioxide',
  unit: 'ppm',
  conversions: { ppm: { factor: 1, offset: 0 }, ppb: { factor: 0.001, offset: 0 } },
};
const PM25 = { slug: 'pm2_5', label: 'PM2.5', unit: 'µg/m³', conversions: { 'µg/m³': { factor: 1, offset: 0 } } };
const PM10 = { slug: 'pm10', label: 'PM10', unit: 'µg/m³', conversions: { 'µg/m³': { factor: 1, offset: 0 } } };
const TEMPERATURE = {
  slug: 'air_temperature',
  label: 'Air temperature',
  unit: '°C',
  conversions: { '°C': { factor: 1, offset: 0 } },
};

describe('parseTime', () => {
  const at = Date.UTC(2024, 1, 29, 13, 5, 0);

  it('reads each format', () => {
    expect(parseTime('2024-02-29 13:05', 'iso')).toBe(at);
    expect(parseTime('2024-02-29T13:05:00', 'iso')).toBe(at);
    expect(parseTime('29.02.2024 13:05', 'dmy_dot')).toBe(at);
    expect(parseTime('29/02/2024 13:05', 'dmy_slash')).toBe(at);
    expect(parseTime('02/29/2024 13:05', 'mdy_slash')).toBe(at);
    expect(parseTime(String(at / 1000), 'unix')).toBe(at);
  });

  it('drops a trailing offset and keeps the wall clock', () => {
    expect(parseTime('2024-02-29T13:05:00Z', 'iso')).toBe(at);
    expect(parseTime('2024-02-29T13:05:00+02:00', 'iso')).toBe(at);
    expect(parseTime('2024-02-29 13:05:00.250-0500', 'iso')).toBe(at);
  });

  it('refuses a time that does not exist or another format', () => {
    expect(parseTime('2023-02-29 13:05', 'iso')).toBeNull();
    expect(parseTime('2024-02-29 24:00', 'iso')).toBeNull();
    expect(parseTime('29.02.2024 13:05', 'iso')).toBeNull();
    expect(parseTime('', 'iso')).toBeNull();
  });
});

describe('guessFormat', () => {
  it('takes the first format that reads every sample', () => {
    expect(guessFormat(['2024-02-29 13:05', ''])).toBe('iso');
    expect(guessFormat(['01/02/2024 13:05', '13/02/2024 13:05'])).toBe('dmy_slash');
    expect(guessFormat(['02/13/2024 13:05'])).toBe('mdy_slash');
    expect(guessFormat(['soon'])).toBeNull();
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

describe('the column names', () => {
  it('give the unit in brackets', () => {
    expect(unitInName('CO2 [ppb]')).toBe('ppb');
    expect(unitInName('Temperature (°C)')).toBe('°C');
    expect(unitInName('CO2')).toBeNull();
  });

  it('give the parameter whose slug or label opens the name', () => {
    const parameters = [CO2, PM25, PM10, TEMPERATURE];
    expect(guessParameter('CO2 room 1 [ppb]', parameters)).toBe(CO2);
    expect(guessParameter('PM2.5 (µg/m³)', parameters)).toBe(PM25);
    expect(guessParameter('pm10', parameters)).toBe(PM10);
    expect(guessParameter('Air temperature', parameters)).toBe(TEMPERATURE);
    expect(guessParameter('Battery', parameters)).toBeNull();
  });

  it('give an accepted unit, else the canonical unit', () => {
    expect(guessUnit('CO2 [PPB]', CO2)).toBe('ppb');
    expect(guessUnit('CO2 [kg]', CO2)).toBe('ppm');
  });
});
