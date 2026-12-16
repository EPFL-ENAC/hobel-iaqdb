/**
 * The template file of "Compare my data" (#234): two rooms, CO₂ and air
 * temperature, every hour of one morning. The dialog shows its first rows and
 * gives it as a download. It reads as it is: a reader who loads it sees the
 * comparison work.
 */
import { FILE_COLUMNS } from './parse';

export const TEMPLATE_NAME = 'compare-my-data-template.csv';

const CO2 = { 'Classroom A': [480, 760, 1050, 1240, 980], 'Office B': [430, 520, 610, 650, 600] };
const TEMPERATURE = { 'Classroom A': [20.4, 21.2, 22.1, 22.8, 22.5], 'Office B': [21.0, 21.3, 21.6, 21.9, 22.0] };

/** The rows of the template, in the order of FILE_COLUMNS. */
export const TEMPLATE_ROWS: string[][] = [0, 1, 2, 3, 4].flatMap((i) => {
  const time = `2024-03-04T${String(8 + i).padStart(2, '0')}:00:00`;
  return (['Classroom A', 'Office B'] as const).flatMap((space) => [
    [time, space, 'co2', String(CO2[space][i]), 'ppm'],
    [time, space, 'air_temperature', TEMPERATURE[space][i]!.toFixed(1), '°C'],
  ]);
});

/** The template as CSV text, with a header row. */
export function templateCsv(): string {
  return [[...FILE_COLUMNS], ...TEMPLATE_ROWS].map((row) => row.join(',')).join('\n') + '\n';
}
