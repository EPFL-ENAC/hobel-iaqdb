import type { SetOptionOpts } from 'echarts';
import type { Router } from 'vue-router';
import type {
  ExploreBucket,
  ExploreDimension,
  ExploreParams,
  ExploreResult,
} from '@/models';
import { useExploreStore } from '@/stores/explore';
import { cityName, useFiltersStore } from '@/stores/filters';
import { applyExploreParams } from '@/api/explore';
import {
  ageGroupOptions,
  buildingCategoryOptions,
  buildingTypeOptions,
  ashraeGroupOptions,
  ashraeOptions,
  climateGroupOptions,
  climateOptions,
  countryOptions,
  equipmentGradeOptions,
  mechanicalVentilationTypeOptions,
  occupancyOptions,
  outdoorEnvOptions,
  socioeconomicStatusOptions,
  spaceTypeOptions,
  yesNoOptions,
  type OptionItem,
} from '@/utils/options';

export const initOptions: InitOptions = {
  renderer: 'svg',
};
export const updateOptions: SetOptionOpts = {
  notMerge: true,
};

/** Shared chart greys: axis text, split lines. */
export const MUTED = '#757575';
export const GRID = '#e0e0e0';

/** Explore figure colours, as `$figure-*` in quasar.variables.scss */
export const FIGURE_ACCENT = '#4aa39a';
/** the rest, behind the accent */
export const FIGURE_REST = '#d9d9d9';
/** to check before relying on it */
export const FIGURE_CHECK = '#2e6b75';
/** too sparse to rely on */
export const FIGURE_GAP = '#e5392b';
/** the reader's own data, "Compare my data" (#234) */
export const FIGURE_MINE = '#6b4bb8';
/**
 * Lines of several groups, in this order (#232): a group keeps its colour
 * whatever the others shown. Checked for colour-blind separation on white.
 */
export const SERIES_COLORS = ['#257de0', '#f47230', '#00b894', '#f2a600', '#ee7fac'];
/** the line of an unknown group */
export const SERIES_UNKNOWN = '#9e9e9e';

/**
 * A plot's grid: the axes, their labels and their titles inside the margins.
 * `containLabel` would leave the titles out.
 */
export function plotGrid(margins: { left: number; right: number; top: number; bottom: number }) {
  return { ...margins, outerBoundsMode: 'same' as const, outerBoundsContain: 'all' as const };
}

/**
 * An axis title in the figures' style: the y title above the axis, read from
 * its left end; the x title under the labels, at the axis' right end.
 */
export function axisTitle(axis: 'x' | 'y', name: string) {
  const style = { color: MUTED, fontSize: 11 };
  if (axis === 'x')
    return {
      name,
      nameLocation: 'end' as const,
      nameGap: 0,
      nameTextStyle: { ...style, align: 'right' as const, verticalAlign: 'top' as const, padding: [24, 0, 0, 0] },
    };
  return { name, nameLocation: 'end' as const, nameGap: 12, nameTextStyle: { ...style, align: 'left' as const } };
}

/** A quantity with its unit, as an axis says it: "Daily mean (ppm)". */
export function withUnitName(name: string, unit: string | null | undefined): string {
  return unit ? `${name} (${unit})` : name;
}

/**
 * https://echarts.apache.org/en/api.html#echarts.init
 */
interface InitOptions {
  renderer: 'canvas' | 'svg';
}

export interface SeriesPoint {
  key: string | null;
  value: number;
  bucket: ExploreBucket;
}

export interface Series {
  key: string | null;
  data: SeriesPoint[];
}

/**
 * Buckets to ECharts-ready series. With one dimension there is one series;
 * with two, one series per value of `seriesDimension` and points keyed by
 * the other dimension. `value` picks the number a chart plots (default n).
 */
export function toSeries(
  result: ExploreResult,
  seriesDimension = 1,
  value: (bucket: ExploreBucket) => number = (bucket) => bucket.n,
): Series[] {
  if (result.meta.dimensions.length < 2) {
    return [
      {
        key: null,
        data: result.buckets.map((bucket) => ({ key: bucket.key[0] ?? null, value: value(bucket), bucket })),
      },
    ];
  }
  const pointDimension = seriesDimension === 0 ? 1 : 0;
  const series = new Map<string | null, Series>();
  for (const bucket of result.buckets) {
    const seriesKey = bucket.key[seriesDimension] ?? null;
    let entry = series.get(seriesKey);
    if (!entry) {
      entry = { key: seriesKey, data: [] };
      series.set(seriesKey, entry);
    }
    entry.data.push({ key: bucket.key[pointDimension] ?? null, value: value(bucket), bucket });
  }
  return [...series.values()];
}

/**
 * About `count` ticks at a round step (1, 2 or 5 times a power of ten)
 * covering [min, max]: the first and last are the axis bounds.
 */
export function niceTicks(min: number, max: number, count = 6): number[] {
  const span = max - min || Math.abs(max) || 1;
  const raw = span / count;
  const power = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 5, 10].map((m) => m * power).find((s) => s >= raw) ?? 10 * power;
  const first = Math.floor(min / step);
  const last = Math.ceil(max / step);
  // whole multiples of the step: no float drift (0.1 + 0.2)
  return Array.from({ length: last - first + 1 }, (_, i) => Number(((first + i) * step).toPrecision(12)));
}

/** short names for compact labels (axes, chips); other pollutants use their label */
const SHORT_PARAMETERS: Record<string, string> = {
  co2: 'CO₂',
  co: 'CO',
  no: 'NO',
  no2: 'NO₂',
  nox: 'NOₓ',
  o3: 'O₃',
  so2: 'SO₂',
  pm1: 'PM1',
  pm2_5: 'PM2.5',
  pm4: 'PM4',
  pm10: 'PM10',
  tvoc: 'TVOC',
  relative_humidity: 'RH',
  air_temperature: 'Temp.',
};

/** "CO₂" for co2, the schema label when there is no short name */
export function shortParameterName(slug: string): string {
  return SHORT_PARAMETERS[slug] ?? useExploreStore().parameterLabel(slug);
}

/**
 * Keys that name no category: missing, or coded as unknown (any case).
 * 'na' (not applicable) is a category of its own, e.g. a naturally ventilated
 * space has ventilation_type 'na'; 'NA' is also Namibia's country code.
 */
export function isUnknownKey(key: string | null | undefined): boolean {
  return key === null || key === undefined || key.toLowerCase() === 'unknown';
}

/**
 * The contexts a statistics chart can compare, in menu order. The climate
 * ones are slots: they take the keys of the reader's climate scheme
 * (`inScheme`, #235).
 */
export const STATS_CONTEXTS = [
  'country',
  'city',
  'climate_group',
  'climate_zone',
  'building_type',
  'ventilation',
  'ventilation_type',
  'space_type',
];

/**
 * The dimensions a relationship chart can split by, in menu order (#229).
 * Filtration joins them with #235.
 */
export const SPLIT_DIMENSIONS = ['building_type', 'ventilation', 'ventilation_type'];

/** Label lists for the dimensions whose keys are codes. */
const KEY_OPTIONS: Record<string, OptionItem[]> = {
  country: countryOptions,
  climate_group: climateGroupOptions,
  climate_zone: climateOptions,
  ashrae_group: ashraeGroupOptions,
  ashrae_zone: ashraeOptions,
  building_category: buildingCategoryOptions,
  building_type: buildingTypeOptions,
  ventilation: yesNoOptions,
  ventilation_type: [
    ...mechanicalVentilationTypeOptions,
    // a spelling found in the data, outside the vocabulary contributors pick from
    { value: 'balanced mechanical ventilation', label: 'Balanced mechanical' },
  ],
  space_type: spaceTypeOptions,
  occupancy: occupancyOptions,
  air_filtration: yesNoOptions,
  instrument_grade: equipmentGradeOptions,
  outdoor_env: outdoorEnvOptions,
  age_group: ageGroupOptions,
  socioeconomic_status: socioeconomicStatusOptions,
  // bands keyed by the bound below them, each up to and with the next one:
  // backend/api/services/explore/dimensions.py, TIME_RESOLUTION and STUDY_DURATION
  time_resolution: [
    { value: '0', label: '1 min or less' },
    { value: '60', label: '1–5 min' },
    { value: '300', label: '5–15 min' },
    { value: '900', label: '15 min–1 h' },
    { value: '3600', label: '1 h–1 day' },
    { value: '86400', label: '1 day–2 weeks' },
    { value: '1209600', label: 'Over 2 weeks' },
  ],
  study_duration: [
    { value: '0', label: '1 month or less' },
    { value: '1', label: '2–3 months' },
    { value: '3', label: '4–6 months' },
    { value: '6', label: '7–12 months' },
    { value: '12', label: '1–2 years' },
    { value: '24', label: 'Over 2 years' },
  ],
};

/**
 * Human label of a bucket key: the study name for studies, the option label
 * for coded dimensions, the key itself otherwise.
 */
export function keyLabel(dimension: string, key: string): string {
  if (dimension === 'study') return useExploreStore().studyNames.get(key) || key;
  if (dimension === 'dataset') return useExploreStore().datasetNames.get(key) || key;
  return KEY_OPTIONS[dimension]?.find((opt) => opt.value === key)?.label || key;
}

/**
 * The levels that mean nothing under a bucket key, which a drill goes past:
 * a building without mechanical ventilation has no mechanical ventilation
 * type, whatever its spaces record.
 */
const NOT_APPLICABLE_UNDER: Record<string, Record<string, string[]>> = {
  ventilation: { no: ['ventilation_type'] },
};

/** Whether the level `next` means something under `key` of `dimension`. */
export function appliesUnder(dimension: string, key: string | null, next: string): boolean {
  if (key === null) return true;
  return !NOT_APPLICABLE_UNDER[dimension]?.[key]?.includes(next);
}

export type ClickKind = 'filter' | 'drill' | 'navigate';

export interface ChartClick {
  kind: ClickKind;
  /** the dimension the clicked bucket key belongs to */
  dimension: ExploreDimension;
  /** the request the chart is showing (drill merges into a copy of it) */
  params: ExploreParams;
  /** index of the dimension in bucket.key */
  keyIndex?: number;
  router?: Router;
}

type FiltersStore = ReturnType<typeof useFiltersStore>;

/** A field of the global filters: the bucket keys selected in it, and how a click adds one. */
interface GlobalFilter {
  selected: (filters: FiltersStore) => string[];
  /** absent when a bucket key cannot be written back to the field */
  add?: (filters: FiltersStore, value: string) => void;
}

/** A list field holding bucket keys as they are. */
function listFilter(field: (filters: FiltersStore) => string[]): GlobalFilter {
  return {
    selected: field,
    add: (filters, value) => {
      const list = field(filters);
      if (!list.includes(value)) list.push(value);
    },
  };
}

/** The global filter field a dimension's filter_path maps to. */
const GLOBAL_FILTERS: Record<string, GlobalFilter> = {
  identifier: listFilter((f) => f.study_ids),
  '$building.country': listFilter((f) => f.countries),
  // the store keeps "Name, CC" and a region or city key is the bare name,
  // without its country: a selected one highlights, a click cannot add one
  '$building.region': { selected: (f) => f.regions.map(cityName) },
  '$building.city': { selected: (f) => f.cities.map(cityName) },
  '$building.climate_zone': listFilter((f) => f.climate_zones),
  '$building.ashrae_zone': listFilter((f) => f.ashrae_zones),
  '$building.type': listFilter((f) => f.building_types),
  '$building.mechanical_ventilation': {
    selected: (f) => (f.mechanical_ventilation ? [f.mechanical_ventilation] : []),
    add: (f, value) => {
      f.mechanical_ventilation = value;
    },
  },
  '$space.mechanical_ventilation_type': listFilter((f) => f.mechanical_ventilation_types),
};

/** Whether a click on a dimension with this filter_path can set a global filter. */
export function hasGlobalFilter(path: string | null | undefined): boolean {
  return !!path && !!GLOBAL_FILTERS[path]?.add;
}

/** The keys of a dimension already selected in the global filters. */
export function selectedFilterKeys(path: string | null | undefined): string[] {
  const filter = path ? GLOBAL_FILTERS[path] : undefined;
  return filter ? filter.selected(useFiltersStore()) : [];
}

/**
 * Merge a bucket key into the request filter, following `filter_path`. A
 * list of keys matches any of them, null matching a missing value: how the
 * unknown keys, summed into one row, are drilled together.
 */
export function refine(
  params: ExploreParams,
  dimension: ExploreDimension,
  key: string | (string | null)[],
): ExploreParams {
  const path = dimension.filter_path;
  if (!path) throw new Error(`dimension ${dimension.key} cannot become a filter`);
  const next: ExploreParams = { ...params, filter: { ...(params.filter || {}) } };
  if (path === 'parameters' || path === 'from') {
    if (Array.isArray(key)) throw new Error(`dimension ${dimension.key} cannot match several keys`);
    if (path === 'parameters') {
      next.parameters = [key];
    } else {
      next.from = key;
      next.to = nextPeriod(dimension.key, key);
    }
    return next;
  }
  const filter = next.filter as Record<string, unknown>;
  if (path.startsWith('$')) {
    const [block, field] = path.split('.', 2);
    if (!block || !field) throw new Error(`malformed filter path ${path}`);
    filter[block] = { ...((filter[block]) || {}), [field]: key };
  } else {
    filter[path] = key;
  }
  return next;
}

function nextPeriod(dimension: string, key: string): string {
  const date = new Date(key);
  if (dimension === 'year') date.setUTCFullYear(date.getUTCFullYear() + 1);
  else if (dimension === 'month') date.setUTCMonth(date.getUTCMonth() + 1);
  else date.setUTCDate(date.getUTCDate() + 1);
  return date.toISOString().substring(0, 10);
}

/**
 * Every chart click is one of three declared kinds. `filter` pushes the
 * criterion into the global filters store (every chart, the map and the
 * lists re-query); `drill` returns the refined request with `by` set to
 * the next level; `navigate` opens the catalog view of the bucket.
 * Returns the drill request, or null for the other kinds.
 */
export function onBucketClick(chart: ChartClick, bucket: ExploreBucket): ExploreParams | null {
  const key = bucket.key[chart.keyIndex ?? 0];
  if (key === null || key === undefined) return null;
  if (chart.kind === 'filter') {
    const path = chart.dimension.filter_path;
    const add = path ? GLOBAL_FILTERS[path]?.add : undefined;
    if (!add) throw new Error(`no global filter for dimension ${chart.dimension.key}`);
    add(useFiltersStore(), key);
    useFiltersStore().notifyUpdate();
    return null;
  }
  if (chart.kind === 'drill') {
    if (!chart.dimension.drill_to) throw new Error(`dimension ${chart.dimension.key} has no drill level`);
    const next = refine(chart.params, chart.dimension, key);
    next.by = [chart.dimension.drill_to];
    return next;
  }
  if (!chart.router) throw new Error('navigate needs a router');
  if (chart.dimension.key === 'study') {
    void chart.router.push({ path: '/study', query: { id: key } });
  } else {
    // the bar's own scope, not its criteria alone: the pollutants and the
    // years it was drawn for come with it, into the filters the data hub reads (#238)
    applyExploreParams(refine(chart.params, chart.dimension, key));
    useMapStore().showMap = false;
    void chart.router.push('/data-hub');
  }
  return null;
}
