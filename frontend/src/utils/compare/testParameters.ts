/**
 * The pollutants and their units as /stats/schema gives them, read from
 * backend/api/data/parameters.csv: for the Vitest specs of "Compare my data".
 */
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import Papa from 'papaparse';
import type { ParameterUnits } from './names';

const CSV = new URL('../../../../backend/api/data/parameters.csv', import.meta.url);

export const PARAMETERS: ParameterUnits[] = Papa.parse<{
  slug: string;
  label: string;
  unit: string;
  conversions: string;
}>(readFileSync(fileURLToPath(CSV), 'utf-8'), { header: true, skipEmptyLines: true }).data.map(
  ({ slug, label, unit, conversions }) => ({
    slug,
    label,
    unit,
    conversions: Object.fromEntries(
      Object.entries(JSON.parse(conversions) as Record<string, { factor: number; offset?: number }>).map(
        ([unit, { factor, offset }]) => [unit, { factor, offset: offset ?? 0 }],
      ),
    ),
  }),
);
