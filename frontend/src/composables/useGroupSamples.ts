/**
 * Which groups a statistics chart would draw (#232), so that its menus never
 * offer a choice that leaves it empty. For each slot of a menu (a context, a
 * segment) and each averaging period, one `sample` request gives the spaces
 * behind every group of every pollutant under the page's filters. A chart
 * draws a known group of enough spaces only, at the grain of its reference:
 * a pollutant read with daily samplers can have its groups by day but none
 * by hour.
 *
 * Event based: the chart calls `refresh()` before it settles its menus.
 */
import type { ExploreBucket, ExploreParams } from '@/models';
import { isUnknownKey } from '@/components/plots/charts';
import { exploreFilter, exploreRange } from '@/api/explore';
import { useExploreRequest } from '@/composables/useExploreQuery';
import { inScheme } from '@/composables/useClimateDimensions';

/** the grains a reference can set: its averaging period */
export type SampleGrain = 'hour' | 'day' | 'space';
const GRAINS: readonly SampleGrain[] = ['hour', 'day', 'space'];

/** a known group of enough spaces: one the charts draw */
export function drawn(bucket: ExploreBucket): boolean {
  return !!bucket.enough && !isUnknownKey(bucket.key[0]);
}

/**
 * The samples of the groups of each slot. `keyOf` gives the dimension a slot
 * asks for, by default the slot after the reader's climate scheme (#235).
 */
export function useGroupSamples(slots: readonly string[], keyOf?: (slot: string) => string) {
  const exploreStore = useExploreStore();
  const settingsStore = useSettingsStore();
  const dimensionOf = keyOf ?? ((slot: string) => inScheme(slot, settingsStore.climateScheme));
  const requests = slots.flatMap((slot) =>
    GRAINS.map((grain) => ({ slot, grain, request: useExploreRequest('measurements') })),
  );

  /** `slot|grain` -> the pollutants with a group drawn; null until every request answered */
  const drawnBy = computed(() => {
    const found = new Map<string, Set<string>>();
    for (const { slot, grain, request } of requests) {
      // a slot without its dimension in the schema has no group
      const buckets = request.skipped.value ? [] : request.result.value?.buckets;
      if (!buckets) return null;
      found.set(`${slot}|${grain}`, new Set(buckets.filter(drawn).flatMap((bucket) => bucket.key[1] ?? [])));
    }
    return found;
  });

  /** the grain a pollutant's chart reads until the user picks another reference */
  function defaultGrain(slug: string): SampleGrain {
    return exploreStore.defaultBenchmarkOf(slug)?.grain ?? 'day';
  }

  /** whether the chart draws a group of the slot for the pollutant at the grain; true until known */
  function drawsIn(slug: string, slot: string, grain: SampleGrain = defaultGrain(slug)): boolean {
    return drawnBy.value?.get(`${slot}|${grain}`)?.has(slug) ?? true;
  }

  /** the pollutants with a group drawn in one slot at least, at their default grain; null until known */
  const parameters = computed(() => {
    const found = drawnBy.value;
    if (!found) return null;
    const slugs = new Set<string>();
    for (const set of found.values()) for (const slug of set) slugs.add(slug);
    return new Set([...slugs].filter((slug) => slots.some((slot) => drawsIn(slug, slot))));
  });

  /** pollutants with a reference were measured, but in no group of enough spaces */
  const tooSmall = computed(() =>
    requests.some(({ request }) =>
      request.result.value?.buckets.some((bucket) => !!exploreStore.defaultBenchmarkOf(bucket.key[1] ?? null)),
    ),
  );

  /** the spaces a group needs, from the backend */
  const minSpaces = computed(() =>
    requests.map(({ request }) => request.result.value?.meta.min_spaces).find((min) => min !== undefined),
  );

  const loading = computed(() => requests.some(({ request }) => request.loading.value));
  const error = computed(() => requests.map(({ request }) => request.error.value).find(Boolean) ?? null);

  function query(slot: string, grain: SampleGrain): ExploreParams | null {
    const key = dimensionOf(slot);
    if (!exploreStore.dimension(key)) return null;
    return {
      agg: 'sample',
      by: [key, 'parameter'],
      grain,
      filter: exploreFilter(),
      ...exploreRange(),
      ...(exploreStore.parameters.length ? { parameters: [...exploreStore.parameters] } : {}),
    };
  }

  /** Reload the samples under the filters. */
  async function refresh(): Promise<void> {
    await Promise.all(requests.map(({ slot, grain, request }) => request.load(query(slot, grain))));
  }

  return { drawsIn, parameters, tooSmall, minSpaces, loading, error, refresh };
}
