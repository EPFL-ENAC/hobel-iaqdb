/**
 * The requests of the monthly pattern (#232): the spaces of each pollutant,
 * the years of a pollutant, and per period the levels, the shares above the
 * reference and the mix of groups.
 */
import { exploreFilter, exploreRange } from '@/api/explore';
import { useExploreRequest } from '@/composables/useExploreQuery';
import type { PatternBy, PatternSplit } from '@/components/explore/patternLines';
import type { ExploreParams, ExploreResult } from '@/models';
import type { Ref } from 'vue';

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
 * the years with a point of enough spaces for the pollutant: calendar years by month, season
 * years (1 December to 30 November) by season
 */
export function yearsOf(result: ExploreResult | null): number[] {
  const years = (result?.buckets || []).flatMap((b) => (b.enough && b.key[0] ? [Number(b.key[0].slice(0, 4))] : []));
  return [...new Set(years)];
}

/** `climateSplit`: the climate split of the reader's scheme */
export function usePatternRequests(climateSplit: Readonly<Ref<PatternSplit>>) {
  const exploreStore = useExploreStore();
  /**
   * the spaces of each pollutant by month of the year, the points of the first view: a pollutant
   * without a month of enough spaces has no point to show (#232)
   */
  const sampleRequest = useExploreRequest('measurements');
  const yearsRequest = useExploreRequest('measurements');
  /** the points of the level shown, split each way: the menu offers a split only with a point to show */
  const splitRequests = {
    climate: useExploreRequest('measurements'),
    hemisphere: useExploreRequest('measurements'),
  };
  const statsRequest = useExploreRequest('measurements');
  const exceedanceRequest = useExploreRequest('measurements');
  const mixRequest = useExploreRequest('measurements');

  /** the pollutants measured in enough spaces in one month at least; null until known */
  const sampled = computed(() => {
    const buckets = sampleRequest.result.value?.buckets;
    return buckets ? new Set(buckets.flatMap((b) => (b.enough && b.key[1] ? [b.key[1]] : []))) : null;
  });
  /** pollutants with a reference were measured, but each in too few spaces */
  const tooSmall = computed(
    () => !!sampleRequest.result.value?.buckets.some((b) => !!exploreStore.defaultBenchmarkOf(b.key[1] ?? null)),
  );

  const loading = computed(
    () =>
      sampleRequest.loading.value ||
      yearsRequest.loading.value ||
      splitRequests.climate.loading.value ||
      splitRequests.hemisphere.loading.value ||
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
      agg: 'sample',
      by: ['month_of_year', 'parameter'],
      grain: 'day',
      ...(exploreStore.parameters.length ? { parameters: [...exploreStore.parameters] } : {}),
    });
  }

  /**
   * the years of a grouping with a point to show for the pollutant: one month, or one season, of
   * enough spaces; none without a pollutant
   */
  function loadYears(parameter: string | null, grouping: 'month' | 'season'): Promise<ExploreResult | null> {
    if (!parameter) return yearsRequest.load(null);
    return yearsRequest.load({
      filter: exploreFilter(),
      ...exploreRange(),
      agg: 'sample',
      by: grouping === 'season' ? ['season_year', 'season'] : ['year', 'month'],
      parameters: [parameter],
      grain: 'day',
    });
  }

  /** the request of a split's points */
  function splitRequest(value: PatternSplit) {
    return value === 'hemisphere' ? splitRequests.hemisphere : splitRequests.climate;
  }

  /** whether a split leaves a point to show at the level shown; true until known */
  function splitDrawn(value: PatternSplit): boolean {
    if (value === 'none') return true;
    const buckets = splitRequest(value).result.value?.buckets;
    return !buckets || buckets.some((b) => !!b.enough);
  }

  /** Load the points of a level split each way, for the split menu. */
  async function probeSplits(level: Level | null): Promise<void> {
    await Promise.all(
      ([climateSplit.value, 'hemisphere'] as const).map((value) =>
        splitRequest(value).load(level && { ...level.stats, agg: 'sample', by: [level.by, value] }),
      ),
    );
  }

  async function loadLevel(level: Level | null): Promise<Loaded | null> {
    // the split menu follows the level shown, a drilled month included
    const [, stats, exceedance, mix] = await Promise.all([
      probeSplits(level),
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
    splitDrawn,
    probeSplits,
  };
}
