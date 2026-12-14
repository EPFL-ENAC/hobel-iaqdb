/**
 * The pollutant and context menus of the statistics charts. Both offer only
 * what has data under the global filters: pollutants with records, contexts
 * with at least one known value for the chosen pollutant, or, for a chart
 * that says which it can draw (`offered`), the contexts with a group to show.
 *
 * Event based: the chart calls `refresh()` when it mounts and when the
 * filters are applied; it resolves once the menus settled, so the chart
 * loads its data after.
 */
import type { Ref } from 'vue';
import { isUnknownKey, SPLIT_DIMENSIONS, STATS_CONTEXTS } from '@/components/plots/charts';
import { exploreFilter, exploreRange } from '@/api/explore';
import { useExploreRequest } from '@/composables/useExploreQuery';
import { inScheme } from '@/composables/useClimateDimensions';
import { DEFAULT_PARAMETER } from '@/stores/explore';

/**
 * The pollutants with records under the global filters, in catalog order.
 * `options` is empty until the first `refresh()` resolves.
 */
export function useParametersWithRecords() {
  const exploreStore = useExploreStore();
  const coverage = useExploreRequest('measurements');

  /** slugs with records under the filters; null until known */
  const available = computed(() => {
    const buckets = coverage.result.value?.buckets;
    if (!buckets) return null;
    return new Set(
      buckets.flatMap((b) => (b.key[0] && b.n_records ? [b.key[0]] : [])),
    );
  });

  /** records of each pollutant under the filters */
  const records = computed(
    () =>
      new Map(
        (coverage.result.value?.buckets || []).flatMap((b) =>
          b.key[0] && b.n_records ? [[b.key[0], b.n_records] as const] : [],
        ),
      ),
  );

  const options = computed(() => {
    const withData = available.value;
    return withData
      ? exploreStore.parameterOptions.filter((opt) => withData.has(opt.value))
      : [];
  });

  /** Reload which pollutants have records. */
  async function refresh(): Promise<void> {
    await coverage.load({
      agg: 'coverage',
      by: ['parameter'],
      filter: exploreFilter(),
      ...exploreRange(),
    });
  }

  return { available, records, options, loading: coverage.loading, refresh };
}

/** Options of the pollutant menu. */
export interface ParameterChoiceOptions {
  /** list only pollutants with a benchmark, for charts that compare to one */
  withBenchmark?: boolean;
  /** list only these pollutants, e.g. those the chart has pairs for; null lists every one */
  among?: Ref<Set<string> | null> | undefined;
}

/**
 * The pollutant a chart shows, one at a time: the menu lists the globally
 * selected pollutants (all when none is) that have records, and a benchmark
 * when `withBenchmark`.
 */
export function useParameterChoice({
  withBenchmark = false,
  among,
}: ParameterChoiceOptions = {}) {
  const { t } = useI18n();
  const exploreStore = useExploreStore();
  const parameter = ref<string | null>(null);
  const coverage = useParametersWithRecords();

  /** the selected pollutants with records, benchmark or not */
  const withRecords = computed(() => {
    const selected = new Set(exploreStore.parameters);
    const withData = coverage.available.value;
    const listed = among?.value;
    return exploreStore.parameterOptions.filter(
      (opt) =>
        (!selected.size || selected.has(opt.value)) &&
        (!withData || withData.has(opt.value)) &&
        (!listed || listed.has(opt.value)),
    );
  });

  const parameterOptions = computed(() =>
    withBenchmark
      ? withRecords.value.filter((opt) => !!exploreStore.defaultBenchmarkOf(opt.value))
      : withRecords.value,
  );

  const parameterLabel = computed(() =>
    exploreStore.parameterLabel(parameter.value || ''),
  );

  /** why the chart is empty: no records for the pollutant, or none offered */
  const noDataMessage = computed(() => {
    if (parameter.value)
      return t('plots.no_data_for', { parameters: parameterLabel.value });
    // with records but none offered: none of them has a benchmark
    const names = withRecords.value.map((opt) =>
      exploreStore.parameterLabel(opt.value),
    );
    return names.length
      ? t('plots.no_benchmark', { parameter: names.join(', ') })
      : t('plots.no_data');
  });

  /** keeps the choice while offered, else the default, else the first */
  function settle() {
    const values = parameterOptions.value.map((opt) => opt.value);
    if (parameter.value && values.includes(parameter.value)) return;
    parameter.value = values.includes(DEFAULT_PARAMETER)
      ? DEFAULT_PARAMETER
      : (values[0] ?? null);
  }

  /** Reload which pollutants have records, then settle the choice. */
  async function refresh(): Promise<void> {
    await coverage.refresh();
    settle();
  }

  return {
    parameter,
    parameterOptions,
    parameterLabel,
    noDataMessage,
    refresh,
  };
}

/** Options of the context menu. */
export interface ContextChoiceOptions {
  /** adds an "All" entry (null), the initial choice */
  optional?: boolean;
  /** the initial choice when not optional */
  initial?: string;
  /** contexts left out, e.g. the dimension the chart already groups by */
  exclude?: string[];
  /**
   * a dimension the chart needs known: contexts and values are offered only
   * where some data has a known key of it, e.g. a ventilation type
   */
  requireKnown?: string;
  /**
   * whether the chart draws a group of a context slot (a key of
   * STATS_CONTEXTS) for the pollutant: the menu then offers only these, and
   * asks the backend nothing itself
   */
  offered?: (slot: string) => boolean;
}

/** Group-by of a menu query: the menu's dimension, then the one it needs known. */
function menuBy(key: string, requireKnown?: string): string[] {
  return requireKnown ? [key, requireKnown] : [key];
}

/** Whether a menu bucket counts: a known menu key, and a known required key. */
function counts(
  bucket: { key: (string | null)[] },
  requireKnown?: string,
): boolean {
  const key = bucket.key[0];
  if (key === null || key === undefined) return false;
  return !requireKnown || !isUnknownKey(bucket.key[1]);
}

/**
 * The context a chart compares or narrows to. The menu lists the contexts
 * with at least one known value for the pollutant. `optional` adds an "All"
 * entry (null); otherwise the choice starts on `initial`.
 */
export function useContextChoice(
  parameter: Ref<string | null>,
  {
    optional = false,
    initial = 'country',
    exclude = [],
    requireKnown,
    offered,
  }: ContextChoiceOptions = {},
) {
  const { t } = useI18n();
  const exploreStore = useExploreStore();
  const settingsStore = useSettingsStore();
  const context = ref<string | null>(optional ? null : initial);
  // a probe per slot: a climate slot asks for the key of the reader's scheme (#235)
  const slots = STATS_CONTEXTS.filter((key) => !exclude.includes(key)).map(
    (slot) => [slot, useExploreRequest('measurements')] as const,
  );
  const probes = computed(() =>
    slots.map(
      ([slot, probe]) => [inScheme(slot, settingsStore.climateScheme), probe, slot] as const,
    ),
  );

  /** context keys with a known value, or offered; null until every probe answered */
  const available = computed(() => {
    const keys = new Set<string>();
    for (const [key, probe, slot] of probes.value) {
      if (offered) {
        if (offered(slot)) keys.add(key);
        continue;
      }
      const buckets = probe.result.value?.buckets;
      if (!buckets) return null;
      if (buckets.some((b) => counts(b, requireKnown))) keys.add(key);
    }
    return keys;
  });

  const contextOptions = computed(() => {
    const withData = available.value;
    const options = probes.value.flatMap(([key]) => {
      const dimension = exploreStore.dimension(key);
      if (!dimension || (withData && !withData.has(key))) return [];
      return [{ value: key, label: dimension.label }];
    });
    return optional
      ? [{ value: null, label: t('plots.no_context') }, ...options]
      : options;
  });

  const contextDimension = computed(() =>
    context.value ? exploreStore.dimension(context.value) : undefined,
  );

  /**
   * Reload which contexts have data for the pollutant; a context that lost
   * its data falls back to the first one offered. Coverage reads
   * `dataset_parameter` only, no fact scan: it keys a dataset by every
   * building of its study, loose for a value but enough to tell whether a
   * context has any known one. A required known key needs the two keys on
   * the same rows, so only then a fact count.
   */
  async function refresh(): Promise<void> {
    const slug = parameter.value;
    // a climate context follows the scheme: Köppen groups become ASHRAE groups
    if (context.value)
      context.value = inScheme(context.value, settingsStore.climateScheme);
    await Promise.all(
      probes.value.map(([key, request]) => {
        if (offered || !slug || !exploreStore.dimension(key)) return request.load(null);
        return request.load({
          ...(requireKnown
            ? { agg: 'count', by: menuBy(key, requireKnown) }
            : { agg: 'coverage', by: [key] }),
          parameters: [slug],
          filter: exploreFilter(),
          ...exploreRange(),
        });
      }),
    );
    const options = contextOptions.value;
    if (!options.some((opt) => opt.value === context.value))
      context.value = options[0]?.value ?? null;
  }

  return { context, contextOptions, contextDimension, refresh };
}

/**
 * The "Split by" menu of a relationship chart (#229): none, or one of
 * SPLIT_DIMENSIONS, with its label from the schema.
 */
export function useSplitChoice() {
  const { t } = useI18n();
  const exploreStore = useExploreStore();
  const split = ref<string | null>(null);
  const splitOptions = computed(() => [
    { value: null, label: t('explore_figures.split.none') },
    ...SPLIT_DIMENSIONS.flatMap((key) => {
      const dimension = exploreStore.dimension(key);
      return dimension ? [{ value: key, label: dimension.label }] : [];
    }),
  ]);
  return { split, splitOptions };
}
