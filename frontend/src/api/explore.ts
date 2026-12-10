/**
 * Explore charts API (`/stats/*`): one parameter contract, one envelope.
 * The filter sent to every route is built here, once, from the filters
 * store, so the map, the lists and the charts agree.
 */
import { api } from '@/boot/api';
import type { ExploreFilter, ExploreParams, ExploreResult, ExploreSchema } from '@/models';
import {
  DEFAULT_ALTITUDES,
  DEFAULT_CONSTRUCTION_YEARS,
  DEFAULT_MEASUREMENT_YEARS,
  cityName,
  rebound,
  useFiltersStore,
  type FilterFields,
} from '@/stores/filters';
import { withRange } from '@/utils/numbers';

export type ExploreRoute = 'metadata' | 'measurements' | 'relationships';

function nonEmpty(values: string[] | null | undefined): string[] | undefined {
  return values && values.length ? [...values].sort() : undefined;
}

/** A criterion as a list: one key, a list of them, or none. */
function valuesOf(value: unknown): string[] {
  if (typeof value === 'string') return value ? [value] : [];
  if (Array.isArray(value)) return value.filter((item): item is string => typeof item === 'string' && !!item);
  return [];
}

/**
 * The string-array criteria of `exploreFilter()`, by filter block: the key
 * they take there, then the field of the filters store they come from. Read
 * the other way round by `applyExploreParams()`, so the two cannot drift.
 * `country` is the only one `$building.region` and `$building.city` also
 * need, to name a region or a city the way the store keeps it; the ranges
 * have criteria of their own.
 */
const ARRAY_CRITERIA = {
  $building: {
    type: 'building_types',
    country: 'countries',
    socioeconomic_status: 'socioeconomic_status',
    age_group: 'age_groups',
    outdoor_env: 'outdoor_envs',
    climate_zone: 'climate_zones',
    ashrae_zone: 'ashrae_zones',
  },
  $space: {
    mechanical_ventilation_type: 'mechanical_ventilation_types',
    type: 'space_types',
    occupancy: 'occupancies',
    air_filtration: 'air_filtrations',
  },
  $instrument: {
    equipment_grade_rating: 'instrument_grades',
    placement: 'placements',
  },
} as const satisfies Record<string, Record<string, keyof FilterFields>>;

/** The fields of the filters store that hold string arrays, the only ones a criterion can name. */
type ListField = {
  [K in keyof FilterFields]-?: FilterFields[K] extends string[] ? K : never;
}[keyof FilterFields];

type CriteriaBlock = keyof typeof ARRAY_CRITERIA;

/** The criteria of one block, as a request sends them. */
function pickCriteria<B extends CriteriaBlock>(block: B, filters: FilterFields) {
  const out: Record<string, string[] | undefined> = {};
  for (const [key, field] of Object.entries(ARRAY_CRITERIA[block])) {
    out[key] = nonEmpty(filters[field as ListField]);
  }
  return out as { -readonly [K in keyof (typeof ARRAY_CRITERIA)[B]]: string[] | undefined };
}

function studyCriteria(filters: FilterFields) {
  return { identifier: nonEmpty(filters.study_ids) };
}

function buildingCriteria(filters: FilterFields) {
  const constructionYears = withRange(
    [filters.construction_years.min, filters.construction_years.max],
    [DEFAULT_CONSTRUCTION_YEARS.min, DEFAULT_CONSTRUCTION_YEARS.max],
  )
    ? [
        { construction_year: { $gte: filters.construction_years.min } },
        { construction_year: { $lte: filters.construction_years.max } },
      ]
    : [];
  const altitudes = withRange(
    [filters.altitudes.min, filters.altitudes.max],
    [DEFAULT_ALTITUDES.min, DEFAULT_ALTITUDES.max],
  )
    ? [{ altitude: { $gte: filters.altitudes.min } }, { altitude: { $lte: filters.altitudes.max } }]
    : [];
  const regions = (filters.regions || []).map(cityName);
  const cities = (filters.cities || []).map(cityName);
  return {
    $and: constructionYears.length || altitudes.length ? [...constructionYears, ...altitudes] : undefined,
    ...pickCriteria('$building', filters),
    region: nonEmpty(regions),
    city: nonEmpty(cities),
    mechanical_ventilation: filters.mechanical_ventilation || undefined,
  };
}

function spaceCriteria(filters: FilterFields) {
  return pickCriteria('$space', filters);
}

function instrumentCriteria(filters: FilterFields) {
  return pickCriteria('$instrument', filters);
}

/** The study-anchored filter every explore route takes: the applied filters, or a draft's. */
export function exploreFilter(filters: FilterFields = useFiltersStore()): ExploreFilter {
  return {
    ...studyCriteria(filters),
    $building: buildingCriteria(filters),
    $space: spaceCriteria(filters),
    $instrument: instrumentCriteria(filters),
  };
}

/**
 * The measurement time range, as `from` (inclusive) and `to` (exclusive)
 * dates: whole years, none at the default bounds. Only the measurement
 * routes filter rows by it.
 */
export function exploreRange(filters: FilterFields = useFiltersStore()): Pick<ExploreParams, 'from' | 'to'> {
  const { min, max } = filters.measurement_years;
  return {
    ...(min > DEFAULT_MEASUREMENT_YEARS.min ? { from: `${min}-01-01` } : {}),
    ...(max < DEFAULT_MEASUREMENT_YEARS.max ? { to: `${max + 1}-01-01` } : {}),
  };
}

/**
 * Write a selection back into the stores, the inverse of `exploreFilter()`
 * and `exploreRange()`: what a chart's refined params, or a list's studies,
 * stand for, so the map, the lists and the charts then agree on it (#238).
 * What the params do not name is left as the user set it.
 */
export function applyExploreParams(params: Pick<ExploreParams, 'filter' | 'parameters' | 'from' | 'to'>): void {
  const filters = useFiltersStore();
  const explore = useExploreStore();
  const filter = params.filter;

  if (filter) {
    const studies = valuesOf(filter['identifier']);
    if (studies.length) filters.study_ids = [...new Set(studies)];

    for (const block of Object.keys(ARRAY_CRITERIA) as CriteriaBlock[]) {
      const criteria = filter[block];
      for (const [key, field] of Object.entries(ARRAY_CRITERIA[block])) {
        const values = valuesOf(criteria?.[key]);
        if (values.length) Object.assign(filters, { [field]: [...new Set(values)] });
      }
    }

    const building = filter.$building ?? {};
    const ventilation = valuesOf(building['mechanical_ventilation'])[0];
    if (ventilation) filters.mechanical_ventilation = ventilation;

    // the store keeps "Name, CC": a region or city criterion is the bare name, the country its cc
    const country = valuesOf(building['country'])[0];
    const withCountry = (name: string) => (name.includes(', ') || !country ? name : `${name}, ${country}`);
    const regions = valuesOf(building['region']).map(withCountry);
    if (regions.length) filters.regions = [...new Set(regions)];
    const cities = valuesOf(building['city']).map(withCountry);
    if (cities.length) filters.cities = [...new Set(cities)];
  }

  if (params.parameters) explore.parameters = [...new Set(params.parameters)];

  // the years exploreRange() keeps out, read back: `to` is exclusive, at 1 January of the next year
  if (params.from || params.to) {
    const min = params.from ? Number(params.from.slice(0, 4)) : null;
    const max = params.to ? Number(params.to.slice(0, 4)) - (params.to.endsWith('-01-01') ? 1 : 0) : null;
    const current = filters.measurement_years;
    filters.measurement_years = rebound(
      { min: min ?? current.min, max: max ?? current.max },
      DEFAULT_MEASUREMENT_YEARS,
      DEFAULT_MEASUREMENT_YEARS,
    );
  }

  filters.notifyUpdate();
}

/**
 * Whether the records totals must count the measured days. `agg=coverage`
 * sums the lifetime totals of whole series, whatever instrument logged each
 * reading, so it is exact only without a year range and without an
 * instrument filter.
 */
export function needsDayCount(filters: FilterFields = useFiltersStore()): boolean {
  const range = exploreRange(filters);
  const instrument = Object.values(instrumentCriteria(filters)).some((value) => value !== undefined);
  return 'from' in range || 'to' in range || instrument;
}

function sortedJson(value: unknown): string {
  if (Array.isArray(value)) return `[${value.map(sortedJson).join(',')}]`;
  if (value && typeof value === 'object') {
    const entries = Object.entries(value as Record<string, unknown>)
      .filter(([, v]) => v !== undefined)
      .sort(([a], [b]) => (a < b ? -1 : a > b ? 1 : 0));
    return `{${entries.map(([k, v]) => `${JSON.stringify(k)}:${sortedJson(v)}`).join(',')}}`;
  }
  return JSON.stringify(value);
}

/** Query string values, canonical: sorted keys, no undefined, sorted lists. */
export function canonicalParams(params: ExploreParams): Record<string, string> {
  const out: Record<string, string> = {};
  const entries = Object.entries(params).sort(([a], [b]) => (a < b ? -1 : a > b ? 1 : 0));
  for (const [key, value] of entries) {
    if (value === undefined || value === null) continue;
    if (key === 'filter') {
      out.filter = sortedJson(value);
    } else if (Array.isArray(value)) {
      // `by` keeps its order (it is the order of bucket keys)
      const items = key === 'by' ? value : [...value].sort();
      if (items.length) out[key] = items.join(',');
    } else {
      out[key] = String(value);
    }
  }
  return out;
}

export function canonicalKey(route: ExploreRoute | 'schema', params: ExploreParams): string {
  return `${route}?${new URLSearchParams(canonicalParams(params)).toString()}`;
}

function config(params?: Record<string, string>, signal?: AbortSignal) {
  return { ...(params ? { params } : {}), ...(signal ? { signal } : {}) };
}

export async function schema(signal?: AbortSignal): Promise<ExploreSchema> {
  return api.get('/stats/schema', config(undefined, signal)).then((response) => response.data as ExploreSchema);
}

export async function query(
  route: ExploreRoute,
  params: ExploreParams,
  signal?: AbortSignal,
): Promise<ExploreResult> {
  return api
    .get(`/stats/${route}`, config(canonicalParams(params), signal))
    .then((response) => response.data as ExploreResult);
}

export const metadata = (params: ExploreParams, signal?: AbortSignal) => query('metadata', params, signal);
export const measurements = (params: ExploreParams, signal?: AbortSignal) =>
  query('measurements', params, signal);
export const relationships = (params: ExploreParams, signal?: AbortSignal) =>
  query('relationships', params, signal);
