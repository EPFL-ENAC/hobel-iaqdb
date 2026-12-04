/**
 * The requests of the monthly pattern (#232): the spaces of each pollutant,
 * the years of a pollutant, and per period the levels, the shares above the
 * reference and the mix of groups.
 */
import { exploreFilter, exploreRange } from '@/api/explore';
import { useExploreRequest } from '@/composables/useExploreQuery';
import type { PatternBy, PatternSplit } from '@/components/explore/patternLines';
import type { ExploreParams, ExploreResult } from '@/models';

/** A period by its months, days or seasons: the levels, the shares above the reference, the mix of groups. */
export interface Level {
  stats: ExploreParams;
  /** null for a long-term reference: a month has no long-term mean to compare */
  exceedance: ExploreParams | null;
  /** the readings by climate group and hemisphere: which lines mix them */
  mix: ExploreParams;
  by: PatternBy;
  split: PatternSplit;
  /** the year or the month shown; null for all years, the period of the filters */
  from: string | null;
  to: string | null;
}

export interface Loaded {
  stats: ExploreResult;
  exceedance: ExploreResult | null;
  mix: ExploreResult | null;
}

/**
 * the years with enough spaces for the pollutant: a year with fewer has no point to show.
 * Calendar years by month, season years (1 December to 30 November) by season
 */
export function yearsOf(result: ExploreResult | null): number[] {
  return (result?.buckets || []).flatMap((b) => (b.enough && b.key[0] ? [Number(b.key[0].slice(0, 4))] : []));
}

export function usePatternRequests() {
  const exploreStore = useExploreStore();
  /** the spaces of each pollutant: one with fewer than the minimum has no point to show (#232) */
  const sampleRequest = useExploreRequest('measurements');
  const yearsRequest = useExploreRequest('measurements');
  const statsRequest = useExploreRequest('measurements');
  const exceedanceRequest = useExploreRequest('measurements');
  const mixRequest = useExploreRequest('measurements');

  /** the pollutants measured in enough spaces; null until known */
  const sampled = computed(() => {
    const buckets = sampleRequest.result.value?.buckets;
    return buckets ? new Set(buckets.flatMap((b) => (b.enough && b.key[0] ? [b.key[0]] : []))) : null;
  });
  /** pollutants with a reference were measured, but each in too few spaces */
  const tooSmall = computed(
    () => !!sampleRequest.result.value?.buckets.some((b) => !!exploreStore.defaultBenchmarkOf(b.key[0] ?? null)),
  );

  const loading = computed(
    () =>
      sampleRequest.loading.value ||
      yearsRequest.loading.value ||
      statsRequest.loading.value ||
      exceedanceRequest.loading.value ||
      mixRequest.loading.value,
  );
  /** without its years, the figure cannot offer one to show */
  const error = computed(() => statsRequest.error.value || yearsRequest.error.value || sampleRequest.error.value);

  /** the spaces of each pollutant of the filters */
  function loadSample(): Promise<ExploreResult | null> {
    return sampleRequest.load({
      filter: exploreFilter(),
      ...exploreRange(),
      agg: 'stats',
      by: ['parameter'],
      grain: 'day',
      ...(exploreStore.parameters.length ? { parameters: [...exploreStore.parameters] } : {}),
    });
  }

  /** the years of a grouping with enough spaces for the pollutant; none without a pollutant */
  function loadYears(parameter: string | null, grouping: 'month' | 'season'): Promise<ExploreResult | null> {
    if (!parameter) return yearsRequest.load(null);
    return yearsRequest.load({
      filter: exploreFilter(),
      ...exploreRange(),
      agg: 'stats',
      by: [grouping === 'season' ? 'season_year' : 'year'],
      parameters: [parameter],
      grain: 'day',
    });
  }

  async function loadLevel(level: Level | null): Promise<Loaded | null> {
    const [stats, exceedance, mix] = await Promise.all([
      statsRequest.load(level?.stats ?? null),
      exceedanceRequest.load(level?.exceedance ?? null),
      mixRequest.load(level?.mix ?? null),
    ]);
    return stats ? { stats, exceedance, mix } : null;
  }

  return {
    sampleRequest,
    yearsRequest,
    statsRequest,
    sampled,
    tooSmall,
    loading,
    error,
    loadSample,
    loadYears,
    loadLevel,
  };
}
