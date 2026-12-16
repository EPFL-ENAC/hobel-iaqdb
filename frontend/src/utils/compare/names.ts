/**
 * The names of pollutants and units as files write them, for "Compare my
 * data" (#234): `CO2`, `CO₂` and `co2` name one pollutant, `ug/m3` and
 * `µg/m³` one unit. The slugs and units come from /stats/schema; the aliases
 * below add the short names of logger exports.
 *
 * No import of Vue or Quasar: the Web Worker and Vitest run this module.
 */

/** A pollutant of the database with the units it accepts, as /stats/schema gives it. */
export interface ParameterUnits {
  slug: string;
  /** the name of the pollutant, such as "Carbon dioxide" */
  label: string;
  /** the canonical unit, the one a file without a unit is in */
  unit: string;
  conversions: Record<string, { factor: number; offset: number }>;
}

/** The short names of logger exports, by slug, as nameKey writes them. */
const ALIASES: Record<string, string[]> = {
  co2: ['carbondioxide', 'kohlendioxid'],
  air_temperature: ['temperature', 'temp', 't', 'airtemp', 'temperatur', 'temperaturec', 'tair'],
  relative_humidity: ['rh', 'humidity', 'hum', 'relhumidity', 'rhumidity', 'feuchte', 'luftfeuchte', 'humidite'],
  air_pressure: ['pressure', 'airpressure', 'baro', 'barometricpressure', 'druck'],
  pm2_5: ['pm25'],
  formaldehyde: ['hcho', 'ch2o'],
  radon: ['rn', 'rn222'],
  illuminance: ['lux', 'light', 'lightlevel'],
  sound_level: ['noise', 'sound', 'soundlevel', 'spl', 'laeq'],
  tvoc: ['tvoc'],
};

/** Other spellings of a unit, as unitName writes them. */
const UNIT_ALIASES: Record<string, string> = {
  degc: 'c',
  celsius: 'c',
  degf: 'f',
  fahrenheit: 'f',
  percent: '%',
  pct: '%',
  '%rh': '%',
  rh: '%',
};

/** `PM2.5`, `pm2_5` and `PM 2.5` give one key: lower case, letters and digits only. */
export function nameKey(text: string): string {
  return text
    .trim()
    .toLowerCase()
    .replace(/[₀-₉]/g, (d) => String(d.charCodeAt(0) - 0x2080))
    .replace(/[^a-z0-9]/g, '');
}

/** `ug/m3`, `µg/m³` and `UG/M3` name one unit; `C`, `degC` and `°C` too. */
export function unitName(text: string): string {
  const name = text
    .trim()
    .toLowerCase()
    .replace(/[µμ]/g, 'u')
    .replace(/³/g, '3')
    .replace(/²/g, '2')
    .replace(/[°\s]/g, '');
  return UNIT_ALIASES[name] ?? name;
}

/** The pollutant a name gives, by its slug, an alias or its label; undefined if none. */
export function matchParameter(text: string, parameters: ParameterUnits[]): ParameterUnits | undefined {
  const key = nameKey(text);
  if (!key) return undefined;
  return (
    parameters.find((p) => nameKey(p.slug) === key) ??
    parameters.find((p) => ALIASES[p.slug]?.includes(key)) ??
    parameters.find((p) => nameKey(p.label) === key)
  );
}

/** The unit of a pollutant a text names, as the schema writes it; undefined if the pollutant does not accept it. */
export function matchUnit(text: string, parameter: ParameterUnits): string | undefined {
  const name = unitName(text);
  return Object.keys(parameter.conversions).find((u) => unitName(u) === name);
}

/** A bracketed unit: `CO2 (ppm)`, `CO₂ [ppm]`, `Temp {°C}`. */
const BRACKETED = /^(.*?)\s*[([{]\s*([^)\]}]*?)\s*[)\]}]\s*$/;

/**
 * The pollutant and the unit of a column header of a wide file, such as
 * `CO2 (ppm)`, `co2_ppm` or `Temperature °C`. The unit is null when the
 * header gives none, or one the pollutant does not accept.
 */
export function splitHeader(
  header: string,
  parameters: ParameterUnits[],
): { parameter: ParameterUnits; unit: string | null } | null {
  const bracketed = BRACKETED.exec(header);
  if (bracketed) {
    const parameter = matchParameter(bracketed[1]!, parameters);
    if (parameter) return { parameter, unit: matchUnit(bracketed[2]!, parameter) ?? null };
  }
  // the unit as the last word or two: `co2_ppm`, `Temperature °C`, `PM2.5 ug m3`
  const words = header.trim().split(/[\s_]+/);
  for (const take of [1, 2]) {
    if (words.length <= take) continue;
    const parameter = matchParameter(words.slice(0, -take).join(' '), parameters);
    const unit = parameter && matchUnit(words.slice(-take).join(''), parameter);
    if (parameter && unit) return { parameter, unit };
  }
  // the unit glued to the name: `Temp°C`, `RH%`
  const glued = /^(.*?[a-z0-9])\s*(°[CF]|%)$/i.exec(header.trim());
  if (glued) {
    const parameter = matchParameter(glued[1]!, parameters);
    const unit = parameter && matchUnit(glued[2]!, parameter);
    if (parameter && unit) return { parameter, unit };
  }
  const parameter = matchParameter(header, parameters);
  return parameter ? { parameter, unit: null } : null;
}
