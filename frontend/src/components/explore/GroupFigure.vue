<template>
  <ChartCard :eyebrow="eyebrowText" :title="title" :note="note" :image="image" time-note note-tip>
    <template #controls>
      <FigureMenu
        v-if="parameterOptions.length > 1"
        :label="t('explore_figures.groups.pollutant')"
        :model-value="parameter"
        :options="parameterOptions"
        @update:model-value="onParameter"
      />
    </template>
    <!-- the header of the rows, as the drill path of the bar charts: out of the frame, so it stays when a level is empty -->
    <div class="group-figure__path">
      <DrillPath :steps="steps" @pop="popTo" />
    </div>
    <FigureFrame :height="0" fit="content" :loading="loading" :error="error" :empty="emptyMessage">
      <RangeList
        :rows="mineFirst(visible)"
        :min="scale.min"
        :max="scale.max"
        :reference="reference"
        :min-rows="limit"
        :ticks="ticks"
        :format-tick="formatValue"
        :axis-title="axisName"
        @select="onSelect"
      />
    </FigureFrame>
    <ReferenceSource v-if="!emptyMessage" :parameter="parameter" :benchmark="benchmark" line @pick="onReference" />
    <template #footer>
      <button v-if="hasMore" type="button" class="figure-link" @click="showAll = true">
        {{ t('ranked_bars.show_all', { count: rows.length }) }}
      </button>
      <CompareNote :parameter="parameter" />
      <span v-if="hint" class="group-figure__hint" :title="hint">
        <q-icon name="ads_click" size="16px" class="q-mr-xs" />{{ hint }}
      </span>
    </template>
    <FigureDialog v-model="showAll" :eyebrow="eyebrowText" :title="title" :note="note" :loading="loading">
      <div class="group-figure__path">
        <DrillPath :steps="steps" @pop="popTo" />
      </div>
      <RangeList
        :rows="mineFirst(rows)"
        :min="scale.min"
        :max="scale.max"
        :reference="reference"
        :ticks="ticks"
        :format-tick="formatValue"
        :axis-title="axisName"
        @select="onSelect"
      />
      <template v-if="hint" #footer>{{ hint }}</template>
    </FigureDialog>
  </ChartCard>
</template>

<script setup lang="ts">
/**
 * A pollutant's levels per group of one dimension (ventilation type,
 * climate, building type): the middle half of the means over the reference's
 * averaging period (hours, days, or one mean per space for a long-term
 * reference; days without a reference), the median as a dot and a number,
 * and the reference line. A
 * click on a group shows the groups of the next level of the path (a climate
 * group, its zones), then its datasets; a click on a dataset opens its study.
 */
import CompareNote from '@/components/compare/CompareNote.vue';
import ChartCard from '@/components/explore/ChartCard.vue';
import type { FigureImage } from '@/components/explore/figureImage';
import DrillPath, { type DrillStep } from '@/components/explore/DrillPath.vue';
import FigureDialog from '@/components/explore/FigureDialog.vue';
import FigureFrame from '@/components/explore/FigureFrame.vue';
import FigureMenu from '@/components/explore/FigureMenu.vue';
import ReferenceSource from '@/components/explore/ReferenceSource.vue';
import RangeList, { type RangeRow } from '@/components/explore/RangeList.vue';
import { isUnknownKey, keyLabel, niceTicks, refine, withUnitName } from '@/components/plots/charts';
import { exploreFilter, exploreRange } from '@/api/explore';
import { useChartFormat } from '@/composables/useChartFormat';
import { useParameterChoice } from '@/composables/useContextScope';
import { useDrillStack } from '@/composables/useDrillStack';
import { useExploreRequest } from '@/composables/useExploreQuery';
import { useFigureReference } from '@/composables/useFigureReference';
import { useGroupSamples } from '@/composables/useGroupSamples';
import type { ExploreBenchmark, ExploreParams, ExploreResult } from '@/models';
import { onFiltersApplied, useLatestRun } from '@/composables/useFilterUpdates';

interface Props {
  /** what the pollutant is crossed with, e.g. "ventilation" */
  aspect: string;
  title: string;
  /** dimension keys from /stats/schema, one row per value: the first level, then each drill */
  path: string[];
  /** groups shown before the rest go to the "Show all" dialog */
  limit?: number;
}

/**
 * The groups of one dimension of the path, or the datasets of one group. The
 * stats buckets give the datasets and spaces of each group (#232).
 */
interface Level {
  /** the dimension of the groups, null for the datasets */
  by: string | null;
  stats: ExploreParams;
  datasets: boolean;
}

const props = withDefaults(defineProps<Props>(), { limit: 5 });
const i18n = useI18n();
const { t } = i18n;
const { formatValue, describeSample, describeHidden } = useChartFormat();
const router = useRouter();
const exploreStore = useExploreStore();

/**
 * the pollutants with a group to show under the filters: a known group of enough spaces at the
 * grain of the pollutant's reference. The menu offers no pollutant that leaves the chart empty
 */
const samples = useGroupSamples(['first'], () => first.value);

// the pollutant is one of the page's selection with a group to show: the default, else the first
const compareStore = useCompareStore();
const parameters = useParameterChoice({ among: samples.parameters });
const { parameter, parameterOptions, parameterLabel, noDataMessage } = parameters;
const showAll = ref(false);
/** a newer refresh stops the rounds of the one under way */
const beginRefresh = useLatestRun();

const statsRequest = useExploreRequest('measurements');
const shown = shallowRef<{ level: Level; loaded: ExploreResult } | null>(null);

/** the dimension of the first level, the one the pollutant must be known in */
const first = computed(() => props.path[0] ?? '');

const { stack, current, show, popTo } = useDrillStack<Level, ExploreResult>({
  fetch: (level) => statsRequest.load(level?.stats ?? null),
  paint: (level, loaded) => {
    shown.value = { level, loaded };
    // the datasets are keyed by id: their names come from the catalog
    if (level.datasets) void exploreStore.loadDatasetNames(loaded.buckets.flatMap((b) => (b.key[1] ? [b.key[1]] : [])));
  },
  clear: () => (shown.value = null),
});

const loading = computed(() => samples.loading.value || statsRequest.loading.value);
const error = computed(() => samples.error.value ?? statsRequest.error.value);
const emptyMessage = computed(() => {
  if (!parameter.value || statsRequest.empty.value) return noDataMessage.value;
  if (!shown.value || rows.value.length) return '';
  // every group is below the minimum sample size: the figure says so in its place
  return hiddenText.value || noDataMessage.value;
});

const eyebrowText = computed(() =>
  t('explore_figures.groups.eyebrow', {
    pollutant: parameter.value ? parameterLabel.value : t('explore_figures.groups.pollutant'),
    aspect: props.aspect,
  }),
);

const { benchmark, pick } = useFigureReference(parameter);

/** the ranges draw themselves: the image adds the units and the reference */
const image = computed<FigureImage>(() => ({
  pollutants: parameter.value ? [parameter.value] : [],
  reference: benchmark.value,
}));
const reference = computed(() => benchmark.value?.value ?? null);
/** the levels are means over the reference's averaging period, so the line and the boxes agree */
const grain = computed(() => benchmark.value?.grain ?? 'day');

/** "climate zone" (1) or "climate zones" (2); null for the datasets */
function levelName(by: string | null, count: number): string {
  if (by === null) return t('explore_figures.level_names.dataset', count);
  const levelKey = `explore_figures.level_names.${by}`;
  return i18n.te(levelKey) ? t(levelKey, count) : (exploreStore.dimension(by)?.label ?? by).toLowerCase();
}

/** the levels of the path, then the datasets: named in the header, the one shown marked */
const steps = computed<DrillStep[]>(() => {
  const names = [...props.path.map((by) => levelName(by, 2)), levelName(null, 2)];
  return names.map((name, i) => ({
    label: name.charAt(0).toUpperCase() + name.slice(1),
    state: i < stack.value.length - 1 ? 'past' : i === stack.value.length - 1 ? 'current' : 'next',
  }));
});

const hint = computed(() => {
  if (!shown.value || !rows.value.length) return '';
  return shown.value.level.datasets ? t('explore_figures.hint_open') : t('explore_figures.hint_drill');
});

/** Settle the pollutant, then restart from the groups: on mount and when the filters are applied. */
async function refresh(): Promise<void> {
  const live = beginRefresh();
  await samples.refresh();
  if (!live()) return;
  await parameters.refresh();
  if (!live()) return;
  await restart();
}

function onParameter(value: string | null): void {
  parameter.value = value;
  void restart();
}

/**
 * Another reference: the same drill at its averaging period. A reference
 * with the same period only moves the line, without a request.
 */
function onReference(b: ExploreBenchmark): void {
  const before = grain.value;
  pick(b);
  if (grain.value === before || !stack.value.length) return;
  void show(stack.value.map((level) => ({ ...level, stats: { ...level.stats, grain: grain.value } })));
}

onMounted(() => void refresh());
onFiltersApplied(() => void refresh());

function restart(): Promise<void> {
  const slug = parameter.value;
  if (!slug || !exploreStore.dimension(first.value)) return show([]);
  return show([
    {
      by: first.value,
      stats: {
        agg: 'stats',
        by: [first.value],
        parameters: [slug],
        grain: grain.value,
        filter: exploreFilter(),
        ...exploreRange(),
      },
      datasets: false,
    },
  ]);
}

/**
 * A group shows the groups of the next level of the path in it, after the
 * last level its datasets, each with its study; a dataset opens its study.
 */
function onSelect(row: RangeRow): void {
  const level = current.value;
  if (!level) return;
  if (level.datasets || !level.by) {
    const study = row.key.split('/')[0];
    if (study) void router.push({ path: '/study', query: { id: study } });
    return;
  }
  const dimension = exploreStore.dimension(level.by);
  if (!dimension) return;
  const stats = refine(level.stats, dimension, row.key);
  const next = props.path[props.path.indexOf(level.by) + 1];
  if (next && exploreStore.dimension(next)) {
    void show([...stack.value, { by: next, stats: { ...stats, by: [next] }, datasets: false }]);
    return;
  }
  stats.by = ['study', 'dataset'];
  void show([...stack.value, { by: null, stats, datasets: true }]);
}

const unit = computed(() => shown.value?.loaded.meta.unit || '');
/** the grain of the levels shown, which can lag the reference while a new set loads */
const shownGrain = computed(() => shown.value?.level.stats.grain ?? 'day');
/** what a bucket counts: hours, days or spaces */
const periods = computed(() => t(`explore_figures.distribution.periods.${shownGrain.value}`));
/** the scale's title, under the ranges */
const axisName = computed(() => withUnitName(t(`explore_figures.mean_axis.${shownGrain.value}`), unit.value));

/**
 * The buckets with levels to show. At a group level these are the known
 * groups that reach the minimum sample size, and `hidden` counts the known
 * groups below it (#232). The datasets level leaves none out, so a click on
 * a group lists all its datasets.
 */
const kept = computed(() => {
  const value = shown.value;
  if (!value) return { buckets: [], hidden: 0 };
  const buckets = value.loaded.buckets.filter((bucket) => bucket.stats);
  if (value.level.datasets) return { buckets, hidden: 0 };
  // an unknown group is no kind of ventilation, climate or building
  const known = buckets.filter((bucket) => bucket.key[0] && !isUnknownKey(bucket.key[0]));
  const enough = known.filter((bucket) => bucket.enough);
  return { buckets: enough, hidden: known.length - enough.length };
});

/** "Not shown: 2 climate zones, each with fewer than 3 spaces." */
const hiddenText = computed(() => {
  const value = shown.value;
  if (!value) return '';
  const count = kept.value.hidden;
  return describeHidden(count, levelName(value.level.by, count), value.loaded.meta.min_spaces);
});

/**
 * What one row is, then that a gap between the groups has more causes than
 * the one grouped by; the datasets differ in everything, so not said there.
 * Last, the groups left out.
 */
const note = computed(() => {
  const level = shown.value?.level;
  if (!level) return '';
  const name = levelName(level.datasets ? null : level.by, 1);
  const parts = [
    t('explore_figures.groups.reading', { level: name, means: t(`explore_figures.means_of.${shownGrain.value}`) }),
  ];
  if (!level.datasets) parts.push(t('explore_figures.caveat', { level: name }));
  if (hiddenText.value) parts.push(hiddenText.value);
  return parts.join(' ');
});

function withUnit(value: number): string {
  return unit.value ? `${formatValue(value)} ${unit.value}` : formatValue(value);
}

/** one row per group shown, or per dataset, highest median first */
const rows = computed<RangeRow[]>(() => {
  const level = shown.value?.level;
  if (!level) return [];
  return kept.value.buckets
    .flatMap((bucket) => {
      const stats = bucket.stats;
      if (!stats) return [];
      let key: string;
      let label: string;
      let sublabel: string;
      let clickable = true;
      if (level.datasets) {
        const [study, dataset] = bucket.key;
        // measurements tied to no dataset have nothing to list or open
        if (!dataset) return [];
        key = `${study ?? ''}/${dataset}`;
        label = keyLabel('dataset', dataset);
        // a dataset is one dataset: its spaces, then its study
        const spaces = bucket.n_spaces === undefined ? '' : t('spaces_with_count', bucket.n_spaces);
        sublabel = [spaces, study ? keyLabel('study', study) : ''].filter(Boolean).join(' · ');
        clickable = !!study;
      } else {
        const group = bucket.key[0] ?? '';
        key = group;
        label = keyLabel(level.by ?? first.value, group);
        sublabel = describeSample(bucket);
      }
      return [
        {
          key,
          label,
          sublabel,
          value: formatValue(stats.p50),
          low: stats.p25,
          mid: stats.p50,
          high: stats.p75,
          clickable,
          tooltip: [
            t('explore_figures.distribution.tip_median', { value: withUnit(stats.p50) }),
            t('explore_figures.distribution.tip_middle', { low: withUnit(stats.p25), high: withUnit(stats.p75) }),
            t('explore_figures.distribution.tip_count', { count: bucket.n.toLocaleString(), periods: periods.value }),
          ],
        },
      ];
    })
    .sort((a, b) => b.mid - a.mid);
});

/**
 * The reader's own data (#234), at the grain shown: always the whole file,
 * whatever the filters and the drill. It is no group, so not clickable.
 */
const mineRows = computed<RangeRow[]>(() => {
  const slug = parameter.value;
  if (!slug || !shown.value || !compareStore.has(slug)) return [];
  const at = shownGrain.value;
  // the reader's file has no raw grain: its readings are hourly means at least
  const levels = compareStore.levels(slug, at === 'raw' ? 'hour' : at);
  if (!levels) return [];
  const row: RangeRow = {
    key: 'compare-mine',
    mine: true,
    label: t('compare.mine'),
    sublabel: t('compare.bar.spaces', compareStore.seriesOf(slug).length),
    value: formatValue(levels.p50),
    low: levels.p25,
    mid: levels.p50,
    high: levels.p75,
    tooltip: [
      t('explore_figures.distribution.tip_median', { value: withUnit(levels.p50) }),
      t('explore_figures.distribution.tip_middle', { low: withUnit(levels.p25), high: withUnit(levels.p75) }),
      t('explore_figures.distribution.tip_count', { count: levels.n.toLocaleString(), periods: periods.value }),
    ],
  };
  return [row];
});

function mineFirst(list: RangeRow[]): RangeRow[] {
  return [...mineRows.value, ...list];
}

const hasMore = computed(() => rows.value.length > props.limit);
const visible = computed(() => rows.value.slice(0, props.limit));

/** one scale for the card and the dialog: every range shown and the reference in view */
const ticks = computed(() => {
  const values = mineFirst(rows.value).flatMap((row) => [row.low, row.high]);
  if (reference.value !== null) values.push(reference.value);
  if (!values.length) return [0, 1];
  return niceTicks(Math.min(...values), Math.max(...values), 5);
});
const scale = computed(() => ({ min: ticks.value[0] ?? 0, max: ticks.value[ticks.value.length - 1] ?? 1 }));
</script>

<style scoped lang="scss">
.group-figure__hint {
  min-width: 0;
  margin-left: auto;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  color: $grey-9;
}

.group-figure__path {
  margin-bottom: 16px;
  font-size: 0.6875rem;
  letter-spacing: 0.04em;
  text-transform: uppercase;
  color: $grey-7;
}
</style>
