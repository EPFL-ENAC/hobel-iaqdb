<template>
  <ChartCard :eyebrow="eyebrowText" :title="title" :note="note" :image="image" time-note>
    <template #controls>
      <FigureMenu
        v-if="parameterOptions.length > 1"
        :label="t('explore_figures.distribution.pollutant')"
        :model-value="parameter"
        :options="parameterOptions"
        @update:model-value="onParameter"
      />
      <FigureMenu
        :label="t('explore_figures.distribution.context')"
        :model-value="context"
        :options="contextOptions"
        @update:model-value="onContext"
      />
    </template>
    <FigureFrame :height="0" fit="content" :loading="loading" :error="error" :empty="emptyMessage">
      <DistributionTable
        :rows="visible"
        :ticks="ticks"
        :reference="benchmark?.value ?? null"
        :median="databaseMedian"
        :reference-text="referenceLine"
        :median-text="medianLine"
        :share-header="shareHeader"
        :axis-title="axisName"
        :min-rows="limit"
        :format-tick="formatValue"
        :format-share="formatShare"
      />
    </FigureFrame>
    <ReferenceSource
      v-if="!emptyMessage"
      :parameter="parameter"
      :benchmark="benchmark"
      compared
      line
      @pick="onReference"
    />
    <template #footer>
      <button v-if="hasMore" type="button" class="figure-link" @click="showAll = true">
        {{ t('ranked_bars.show_all', { count: groupRows.length }) }}
      </button>
      <CompareNote :parameter="parameter" />
      <span v-if="legend" class="distribution-figure__legend row items-center no-wrap q-gutter-x-xs">
        <span class="ellipsis">{{ legend }}</span>
        <GlossaryTip term="middle_half" />
      </span>
    </template>
    <FigureDialog v-model="showAll" :eyebrow="eyebrowText" :title="title" :note="note" :width="1000">
      <DistributionTable
        :rows="rows"
        :ticks="ticks"
        :reference="benchmark?.value ?? null"
        :median="databaseMedian"
        :reference-text="referenceLine"
        :median-text="medianLine"
        :share-header="shareHeader"
        :axis-title="axisName"
        :format-tick="formatValue"
        :format-share="formatShare"
      />
      <template v-if="legend" #footer>
        <span class="distribution-figure__legend row items-center no-wrap q-gutter-x-xs">
          <span class="ellipsis">{{ legend }}</span>
          <GlossaryTip term="middle_half" />
        </span>
      </template>
    </FigureDialog>
  </ChartCard>
</template>

<script setup lang="ts">
/**
 * How a pollutant's levels spread in each group of a context, against the
 * pollutant's reference and the median of the whole database, with each
 * group's share of periods at or below the reference. The levels are means
 * over the reference's averaging period: hourly, daily, or one per space for
 * a long-term reference.
 */
import CompareNote from '@/components/compare/CompareNote.vue';
import ChartCard from '@/components/explore/ChartCard.vue';
import type { FigureImage } from '@/components/explore/figureImage';
import DistributionTable, { type DistributionRow } from '@/components/explore/DistributionTable.vue';
import FigureDialog from '@/components/explore/FigureDialog.vue';
import FigureFrame from '@/components/explore/FigureFrame.vue';
import FigureMenu from '@/components/explore/FigureMenu.vue';
import ReferenceSource from '@/components/explore/ReferenceSource.vue';
import GlossaryTip from '@/components/GlossaryTip.vue';
import { STATS_CONTEXTS, isUnknownKey, keyLabel, niceTicks, withUnitName } from '@/components/plots/charts';
import { exploreFilter, exploreRange } from '@/api/explore';
import { useChartFormat } from '@/composables/useChartFormat';
import { useContextChoice, useParameterChoice } from '@/composables/useContextScope';
import { useExploreRequest } from '@/composables/useExploreQuery';
import { useGroupSamples } from '@/composables/useGroupSamples';
import { useFigureReference } from '@/composables/useFigureReference';
import type { ExploreBenchmark, ExploreParams, ExploreStats } from '@/models';
import { onFiltersApplied, useLatestRun } from '@/composables/useFilterUpdates';

interface Props {
  eyebrow: string;
  title: string;
  /** groups shown before the rest go to the "Show all" dialog */
  limit?: number;
}

const props = withDefaults(defineProps<Props>(), { limit: 6 });
const i18n = useI18n();
const { t } = i18n;
const { formatValue, formatShare, formatCount, describeReference, withPollutants, describeSample, describeHidden } =
  useChartFormat();
const compareStore = useCompareStore();

/**
 * the groups of every context for every pollutant: the menus offer only the
 * pollutants and the contexts with a group to show at the reference's grain
 */
const samples = useGroupSamples(STATS_CONTEXTS);
const parameters = useParameterChoice({ withBenchmark: true, among: samples.parameters });
const { parameter, parameterOptions, noDataMessage } = parameters;
const { benchmark, pick } = useFigureReference(parameter);
const contexts = useContextChoice(parameter, {
  offered: (slot) => !!parameter.value && samples.drawsIn(parameter.value, slot, benchmark.value?.grain),
});
const { context, contextOptions, contextDimension } = contexts;
/** the pollutant shown, said in the eyebrow: the menu is there only when there is a choice */
const eyebrowText = computed(() => withPollutants(props.eyebrow, parameter.value ? [parameter.value] : []));
const showAll = ref(false);
/** a newer refresh stops the rounds of the one under way */
const beginRefresh = useLatestRun();

/** the levels per group, under the filters */
const statsRequest = useExploreRequest('measurements');
/** the share of periods above the reference per group, under the filters */
const exceedanceRequest = useExploreRequest('measurements');
/** the median of the whole database, filters aside */
const databaseRequest = useExploreRequest('measurements');

const loading = computed(
  () =>
    samples.loading.value ||
    statsRequest.loading.value ||
    exceedanceRequest.loading.value ||
    databaseRequest.loading.value,
);
/** the figure stands on the menus and the levels; the other requests only add to it */
const error = computed(() => samples.error.value ?? statsRequest.error.value);

const emptyMessage = computed(() => {
  if (!parameter.value || !benchmark.value) return noDataMessage.value;
  if (statsRequest.empty.value) return noDataMessage.value;
  // the levels are not in yet: the spinner, not a message
  if (statsRequest.loading.value || !statsRequest.result.value) return '';
  // every group is below the minimum sample size: the figure says so in its place,
  // or that there is no data when the only group left out is the unknown one
  return groupRows.value.length ? '' : hiddenText.value || noDataMessage.value;
});

/** Settle the menus, then load: on mount and when the filters are applied. */
async function refresh(): Promise<void> {
  const live = beginRefresh();
  await samples.refresh();
  if (!live()) return;
  await parameters.refresh();
  if (!live()) return;
  await contexts.refresh();
  if (!live()) return;
  await reload();
}

async function onParameter(value: string | null): Promise<void> {
  parameter.value = value;
  await contexts.refresh();
  await reload();
}

function onContext(value: string | null): void {
  context.value = value;
  void reload();
}

onMounted(() => void refresh());
onFiltersApplied(() => void refresh());
// another climate scheme: its contexts in the menu, and the chart on them
watch(
  () => useSettingsStore().climateScheme,
  () => void refresh(),
);

/** another reference: other levels and shares when its averaging differs, and the contexts with groups at it */
async function onReference(b: ExploreBenchmark): Promise<void> {
  pick(b);
  await contexts.refresh();
  await reload();
}

/** The three requests of the context and pollutant; none when either is missing. */
async function reload(): Promise<void> {
  const dimension = contextDimension.value;
  const b = benchmark.value;
  const slug = parameter.value;
  const ready = !!dimension && !!slug && !!b;
  // the reference's averaging period sets the grain of the levels and the shares
  const base: ExploreParams | null = ready ? { by: [dimension.key], parameters: [slug], grain: b.grain } : null;
  const scoped = { filter: exploreFilter(), ...exploreRange() };
  await Promise.all([
    statsRequest.load(base && { ...base, ...scoped, agg: 'stats' }),
    exceedanceRequest.load(base && { ...base, ...scoped, agg: 'exceedance', threshold: b?.value ?? 0 }),
    databaseRequest.load(ready ? { by: ['parameter'], parameters: [slug], grain: b.grain, agg: 'stats' } : null),
  ]);
}

const databaseMedian = computed(() => databaseRequest.result.value?.buckets[0]?.stats?.p50 ?? null);

const unit = computed(() => statsRequest.result.value?.meta.unit || benchmark.value?.unit || '');

function withUnit(value: number): string {
  return unit.value ? `${formatValue(value)} ${unit.value}` : formatValue(value);
}

/**
 * the groups with levels, and how many known groups fall below the minimum
 * sample size and are not shown. The unknown group is a row when it has enough
 * spaces, but no country or type: below the minimum, the note does not count it
 */
const groups = computed(() => {
  const buckets = (statsRequest.result.value?.buckets || []).filter((bucket) => bucket.stats);
  const shown = buckets.filter((bucket) => bucket.enough);
  const hidden = buckets.filter((bucket) => !bucket.enough && !isUnknownKey(bucket.key[0]));
  return { shown, hidden: hidden.length };
});

/** the lines said on hover of a row */
function tooltipOf(stats: ExploreStats, count: number, periods: string): string[] {
  return [
    t('explore_figures.distribution.tip_median', { value: withUnit(stats.p50) }),
    t('explore_figures.distribution.tip_middle', { low: withUnit(stats.p25), high: withUnit(stats.p75) }),
    t('explore_figures.distribution.tip_range', { low: withUnit(stats.p05), high: withUnit(stats.p95) }),
    t('explore_figures.distribution.tip_count', { count: count.toLocaleString(), periods }),
  ];
}

/** one row per group shown, highest median first */
const groupRows = computed<DistributionRow[]>(() => {
  const dimension = contextDimension.value;
  if (!dimension) return [];
  const shares = new Map(
    (exceedanceRequest.result.value?.buckets || []).map((b) => [b.key[0] ?? null, b.exceedance?.share]),
  );
  const periods = t(`explore_figures.distribution.periods.${benchmark.value?.grain ?? 'day'}`);
  return groups.value.shown
    .flatMap((bucket, i) => {
      const key = bucket.key[0] ?? null;
      const stats = bucket.stats;
      if (!stats) return [];
      const above = shares.get(key);
      return [
        {
          // keys are unique, null aside
          key: key ?? `null-${i}`,
          label: key === null ? t('plots.unknown') : keyLabel(dimension.key, key),
          sublabel: describeSample(bucket),
          stats,
          share: above === undefined ? null : 1 - above,
          tooltip: tooltipOf(stats, bucket.n, periods),
        },
      ];
    })
    .sort((a, b) => b.stats.p50 - a.stats.p50);
});

/**
 * "Your data" (#234): the reader's file at the grain of the reference, with
 * its share of periods at or below it, as a list of one row. None when the
 * file has no such pollutant. The browser computes it: the file never leaves it.
 */
const mineRows = computed<DistributionRow[]>(() => {
  const slug = parameter.value;
  const b = benchmark.value;
  if (!slug || !b || !compareStore.has(slug)) return [];
  const levels = compareStore.levels(slug, b.grain);
  if (!levels) return [];
  const above = compareStore.above(slug, b.grain, b.value);
  const periods = t(`explore_figures.distribution.periods.${b.grain}`);
  const { mean, min, p05, p25, p50, p75, p95, max } = levels;
  const stats: ExploreStats = { mean, min, p05, p25, p50, p75, p95, max };
  const row: DistributionRow = {
    key: 'compare-mine',
    mine: true,
    label: t('compare.mine'),
    sublabel: t('compare.sample', {
      spaces: t('compare.bar.spaces', compareStore.seriesOf(slug).length),
      count: formatCount(levels.n),
      periods,
    }),
    stats,
    share: above ? 1 - above.share : null,
    tooltip: tooltipOf(stats, levels.n, periods),
  };
  return [row];
});

/** the reader's row first, then the groups */
const rows = computed(() => [...mineRows.value, ...groupRows.value]);
const hasMore = computed(() => groupRows.value.length > props.limit);
const visible = computed(() => rows.value.slice(0, props.limit + mineRows.value.length));

/** one scale for the card and the dialog: every group shown, the reference and the median in view */
const ticks = computed(() => {
  const values = rows.value.flatMap((row) => [row.stats.p05, row.stats.p95]);
  if (benchmark.value) values.push(benchmark.value.value);
  if (databaseMedian.value !== null) values.push(databaseMedian.value);
  if (!values.length) return [0, 1];
  return niceTicks(Math.min(...values), Math.max(...values), 6);
});

const referenceText = computed(() => (benchmark.value ? describeReference(benchmark.value) : ''));

const shareHeader = computed(() =>
  benchmark.value
    ? t('explore_figures.distribution.share_header', {
        periods: t(`explore_figures.distribution.periods.${benchmark.value.grain}`),
        value: referenceText.value,
      })
    : '',
);

/** written beside the two lines */
const referenceLine = computed(() =>
  benchmark.value ? t('explore_figures.distribution.line_reference', { value: withUnit(benchmark.value.value) }) : '',
);
const medianLine = computed(() =>
  databaseMedian.value === null
    ? ''
    : t('explore_figures.distribution.line_median', { value: withUnit(databaseMedian.value) }),
);

/**
 * what the dashed line stands for, under the figure; the reference line has
 * its legend entry beside the reference, and the note says what the boxes are
 */
const legend = computed(() => {
  if (!benchmark.value || !rows.value.length || databaseMedian.value === null) return '';
  const median = t('explore_figures.distribution.legend_median', { value: withUnit(databaseMedian.value) });
  return median.charAt(0).toUpperCase() + median.slice(1);
});

/** the boxes draw themselves: the image adds the units, the reference and the median */
const image = computed<FigureImage>(() => ({
  pollutants: parameter.value ? [parameter.value] : [],
  reference: benchmark.value,
  notes: [legend.value],
}));

/** the grain of the levels, the reference's averaging period */
const grain = computed(() => benchmark.value?.grain ?? 'day');

/** the scale's title, under the ticks */
const axisName = computed(() => withUnitName(t(`explore_figures.mean_axis.${grain.value}`), unit.value));

/** "building type", "building types": the context's level name for `count`, its label when not translated */
function levelName(count: number): string {
  const dimension = contextDimension.value;
  if (!dimension) return '';
  const key = `explore_figures.level_names.${dimension.key}`;
  return i18n.te(key) ? t(key, count) : dimension.label.toLowerCase();
}

const contextName = computed(() => levelName(1));

/** "Not shown: 5 countries, each with fewer than 3 spaces." */
const hiddenText = computed(() => {
  const count = groups.value.hidden;
  return describeHidden(count, levelName(count), statsRequest.result.value?.meta.min_spaces);
});

/**
 * What one row is, then that a gap between the groups has more causes than
 * the context, then the groups left out (#232)
 */
const note = computed(() => {
  if (!contextName.value || !benchmark.value) return '';
  return [
    t('explore_figures.distribution.reading', {
      level: contextName.value,
      means: t(`explore_figures.means_of.${grain.value}`),
    }),
    t('explore_figures.caveat', { level: contextName.value }),
    hiddenText.value,
  ]
    .filter(Boolean)
    .join(' ');
});
</script>

<style scoped lang="scss">
.distribution-figure__legend {
  min-width: 0;
  margin-left: auto;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  color: $grey-8;
}
</style>
