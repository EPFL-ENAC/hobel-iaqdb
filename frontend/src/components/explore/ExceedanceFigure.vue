<template>
  <ChartCard :eyebrow="eyebrowText" :title="title" :note="note" :image="image" time-note>
    <template #controls>
      <FigureMenu
        v-if="parameterOptions.length > 1"
        :label="t('explore_figures.exceedance.pollutant')"
        :model-value="parameter"
        :options="parameterOptions"
        @update:model-value="onParameter"
      />
      <FigureMenu
        v-if="segmentOptions.length > 1"
        :label="t('explore_figures.exceedance.segment')"
        :model-value="segment"
        :options="segmentOptions"
        @update:model-value="onSegment"
      />
    </template>
    <FigureFrame :height="height" :loading="loading" :error="error" :empty="emptyMessage">
      <div ref="plot">
        <e-charts
          autoresize
          :init-options="initOptions"
          :option="option"
          :update-options="updateOptions"
          @click="onClick"
        />
      </div>
    </FigureFrame>
    <ReferenceSource v-if="!emptyMessage" :parameter="parameter" :benchmark="benchmark" compared @pick="onReference" />
    <template v-if="category !== null || footerHints || compareNote" #footer>
      <button v-if="category !== null" type="button" class="figure-link" @click="onBack">
        <q-icon name="arrow_back" size="14px" class="q-mr-xs" />{{ t('explore_figures.exceedance.back') }}
      </button>
      <span v-if="footerHints" class="exceedance-figure__hints">
        <span v-if="drillable">
          <q-icon name="ads_click" size="16px" class="q-mr-xs" />{{ t('explore_figures.hint_drill') }}
        </span>
        <span v-if="unknownText && !emptyMessage">{{ unknownText }}</span>
      </span>
      <CompareNote :parameter="parameter" />
    </template>
  </ChartCard>
</template>

<script setup lang="ts">
/**
 * Where a pollutant exceeds its reference most (#232): for each group of one
 * building segment, a column of the share of periods above the reference,
 * worst first, with the buildings behind it under its label. The periods are
 * the reference's averaging period, and the query is the distribution's. The
 * first column is all the data under the filters. The menus offer only the
 * pollutants and the segments with a group to show. The building type
 * segment shows the categories of building types first, and a click on one
 * its types (#289).
 */
import CompareNote from '@/components/compare/CompareNote.vue';
import ECharts from 'vue-echarts';
import type { EChartsOption } from 'echarts';
import { graphic, use } from 'echarts/core';
import { BarChart } from 'echarts/charts';
import { SVGRenderer } from 'echarts/renderers';
import { GridComponent, TooltipComponent } from 'echarts/components';
import ChartCard from '@/components/explore/ChartCard.vue';
import { drawECharts, type FigureImage } from '@/components/explore/figureImage';
import FigureFrame from '@/components/explore/FigureFrame.vue';
import FigureMenu from '@/components/explore/FigureMenu.vue';
import ReferenceSource from '@/components/explore/ReferenceSource.vue';
import {
  FIGURE_ACCENT,
  FIGURE_CHECK,
  FIGURE_MINE,
  GRID,
  MUTED,
  axisTitle,
  initOptions,
  isUnknownKey,
  keyLabel,
  plotGrid,
  updateOptions,
} from '@/components/plots/charts';
import { exploreFilter, exploreRange } from '@/api/explore';
import { useChartFormat } from '@/composables/useChartFormat';
import { useParameterChoice } from '@/composables/useContextScope';
import { useExploreRequest } from '@/composables/useExploreQuery';
import { useGroupSamples } from '@/composables/useGroupSamples';
import { inScheme } from '@/composables/useClimateDimensions';
import { useFigureReference } from '@/composables/useFigureReference';
import type { ExploreBenchmark, ExploreBucket, ExploreParams } from '@/models';
import { onFiltersApplied, useLatestRun } from '@/composables/useFilterUpdates';

use([SVGRenderer, BarChart, GridComponent, TooltipComponent]);

/** the building segments of the menu, in its order; the climate one takes the group of the reader's scheme */
const SEGMENTS = ['building_type', 'construction_decade', 'ventilation_type', 'climate_group'] as const;
type Segment = (typeof SEGMENTS)[number];

interface Props {
  eyebrow: string;
  title: string;
  /** height of the plot area */
  height?: number;
}

const props = withDefaults(defineProps<Props>(), { height: 320 });
const { t } = useI18n();
const { formatShare, formatCount, describeReference, describeSample, withPollutants } = useChartFormat();
const settingsStore = useSettingsStore();
const compareStore = useCompareStore();

/** the category of building types drilled into, null at the top: its column's key */
const category = ref<string | null>(null);

/** the dimension a segment's top asks for: the building categories, or the climate group of the scheme */
function topDimensionOf(key: string): string {
  return key === 'building_type' ? 'building_category' : inScheme(key, settingsStore.climateScheme);
}

/** the dimension a segment shows: its top, or the types of the category drilled into */
function dimensionOf(key: Segment): string {
  return key === 'building_type' && category.value !== null ? 'building_type' : topDimensionOf(key);
}

/**
 * each segment's groups for every pollutant at each grain: the spaces behind
 * a group depend on the grain, since only the daily ones count daily samples
 */
const samples = useGroupSamples(SEGMENTS, topDimensionOf);
const { tooSmall, minSpaces } = samples;

const parameters = useParameterChoice({ withBenchmark: true, among: samples.parameters });
const { parameter, parameterOptions, noDataMessage } = parameters;
const { benchmark, pick } = useFigureReference(parameter);
/** the pollutant shown, said in the eyebrow: the menu is there only when there is a choice */
const eyebrowText = computed(() => withPollutants(props.eyebrow, parameter.value ? [parameter.value] : []));

const segment = ref<Segment>(SEGMENTS[0]);
/** the segments with a group to show for the pollutant, at the reference's grain */
const segmentOptions = computed(() => {
  const slug = parameter.value;
  const grain = benchmark.value?.grain;
  if (!slug || !grain) return [];
  return SEGMENTS.filter((key) => samples.drawsIn(slug, key, grain)).map((key) => ({
    value: key,
    label: t(`explore_figures.exceedance.segments.${inScheme(key, settingsStore.climateScheme)}`),
  }));
});

/** Keep the segment while it has a group to show, else take the first that has. */
function settleSegment(): void {
  const options = segmentOptions.value;
  const first = options[0];
  if (first && !options.some((option) => option.value === segment.value)) segment.value = first.value;
}

/** all the data under the filters, for the bar on top */
const overallRequest = useExploreRequest('measurements');
/** the groups of the segment */
const segmentRequest = useExploreRequest('measurements');
const allRequests = [overallRequest, segmentRequest];

const loading = computed(() => samples.loading.value || allRequests.some((request) => request.loading.value));
const error = computed(
  () => samples.error.value ?? allRequests.map((request) => request.error.value).find(Boolean) ?? null,
);

const emptyMessage = computed(() => {
  if (!parameter.value || !benchmark.value)
    return tooSmall.value ? t('explore_figures.exceedance.none', { min: minSpaces.value }) : noDataMessage.value;
  if (overallRequest.empty.value) return noDataMessage.value;
  // every group is unknown or below the minimum: the figure says so in its place
  return groups.value.length ? '' : hiddenText.value;
});

/** a newer refresh stops the rounds of the one under way */
const beginRefresh = useLatestRun();

/** The groups of each segment by pollutant, then the menus, then the chart: on mount and when the filters are applied. */
async function refresh(): Promise<void> {
  const live = beginRefresh();
  category.value = null;
  await samples.refresh();
  if (!live()) return;
  await parameters.refresh();
  if (!live()) return;
  settleSegment();
  await reload();
}

function onParameter(value: string | null): void {
  parameter.value = value;
  settleSegment();
  void reload();
}

function onSegment(value: Segment): void {
  segment.value = value;
  if (category.value === null) {
    void segmentRequest.load(segmentQuery());
    return;
  }
  // the column of all the data covered the category: it covers all again
  category.value = null;
  void reload();
}

/** the top of the building type segment: a click on a category shows its types */
const drillable = computed(
  () => segment.value === 'building_type' && category.value === null && !emptyMessage.value && !loading.value,
);

/** A click on a category's column, not the first one of all the data, shows its building types. */
function onClick(event: { componentType?: string; dataIndex?: number }): void {
  if (!drillable.value || event.componentType !== 'series' || !event.dataIndex) return;
  const key = columns.value[event.dataIndex]?.key;
  if (!key) return;
  category.value = key;
  void reload();
}

/** the footer's hints: how to drill, and the share of the data in no group */
const footerHints = computed(() => drillable.value || (!!unknownText.value && !emptyMessage.value));

function onBack(): void {
  category.value = null;
  void reload();
}

/** another reference: other shares, and other periods and segments when its averaging differs */
function onReference(b: ExploreBenchmark): void {
  pick(b);
  settleSegment();
  void reload();
}

onMounted(() => void refresh());
onFiltersApplied(() => void refresh());
watch(
  () => settingsStore.climateScheme,
  () => void refresh(),
);

/** The distribution's exceedance query for all the data; none without a pollutant and its reference. */
function exceedanceQuery(): ExploreParams | null {
  const b = benchmark.value;
  const slug = parameter.value;
  if (!slug || !b) return null;
  const filter = exploreFilter();
  return {
    parameters: [slug],
    grain: b.grain,
    // drilled into a category, all the data is that of the category
    filter:
      category.value === null
        ? filter
        : { ...filter, $building: { ...filter.$building, building_category: category.value } },
    ...exploreRange(),
    agg: 'exceedance',
    threshold: b.value,
  };
}

/** The same, by the segment. */
function segmentQuery(): ExploreParams | null {
  const base = exceedanceQuery();
  return base && { ...base, by: [dimensionOf(segment.value)] };
}

async function reload(): Promise<void> {
  await Promise.all([overallRequest.load(exceedanceQuery()), segmentRequest.load(segmentQuery())]);
}

/** "hours", "days" or "spaces": the reference's averaging period */
const periods = computed(() => t(`explore_figures.distribution.periods.${benchmark.value?.grain ?? 'day'}`));
/** "Hours above": the share column */
const valueHeader = computed(() => t(`explore_figures.exceedance.above.${benchmark.value?.grain ?? 'day'}`));
const referenceText = computed(() => (benchmark.value ? describeReference(benchmark.value) : ''));

/** "construction period", "construction periods": the segment's level name for `count` */
function levelName(count: number): string {
  return t(`explore_figures.level_names.${dimensionOf(segment.value)}`, count);
}

/** "12% of 4,210 hours above 1,200 ppm" */
function describeAbove(bucket: ExploreBucket): string {
  return t('explore_figures.exceedance.tip', {
    share: formatShare(bucket.exceedance?.share ?? 0),
    count: formatCount(bucket.n),
    periods: periods.value,
    value: referenceText.value,
  });
}

/** one column of the chart */
interface Column {
  /** its bucket key; null for the column of all the data and for the reader's data */
  key: string | null;
  label: string;
  share: number;
  /** under the label: the buildings behind the column, or the spaces of the reader's file */
  sublabel: string;
  color: string;
  /** the tooltip, in HTML */
  tip: string;
}

/** its name, the share above the reference, then the sample behind it */
function tipOf(name: string, bucket: ExploreBucket): string {
  return [
    `<b>${name.replace(/[&<>"']/g, (char) => `&#${char.charCodeAt(0)};`)}</b>`,
    describeAbove(bucket),
    `<span style="color:${MUTED}">${describeSample(bucket)}</span>`,
  ].join('<br/>');
}

function columnOf(bucket: ExploreBucket): Column {
  const value = bucket.key[0] ?? '';
  const label =
    segment.value === 'construction_decade'
      ? t('explore_figures.exceedance.decade', { year: value })
      : keyLabel(dimensionOf(segment.value), value);
  return {
    key: value,
    label,
    share: bucket.exceedance?.share ?? 0,
    sublabel: t('buildings_with_count', bucket.n_buildings ?? 0),
    color: FIGURE_ACCENT,
    tip: tipOf(label, bucket),
  };
}

const buckets = computed(() => segmentRequest.result.value?.buckets || []);
/** the known groups: the unknown one only counts in the hint */
const known = computed(() => buckets.value.filter((bucket) => !isUnknownKey(bucket.key[0])));
/** the groups with enough spaces, worst first */
const groups = computed(() =>
  known.value
    .filter((bucket) => bucket.enough)
    .map(columnOf)
    .sort((a, b) => b.share - a.share),
);

/**
 * "Your data" (#234): the share of the reader's file above the reference, at
 * its averaging period; none when the file has no such pollutant. The browser
 * computes it: the file never leaves it.
 */
/** the footer says the reader's file lacks the pollutant */
const compareNote = computed(() => compareStore.active && !!parameter.value && !compareStore.has(parameter.value));
const mineColumn = computed<Column | null>(() => {
  const slug = parameter.value;
  const b = benchmark.value;
  if (!slug || !b || !compareStore.has(slug)) return null;
  const above = compareStore.above(slug, b.grain, b.value);
  if (!above) return null;
  const label = t('compare.mine');
  const text = t('explore_figures.exceedance.tip', {
    share: formatShare(above.share),
    count: formatCount(above.n),
    periods: periods.value,
    value: referenceText.value,
  });
  const name = label.replace(/[&<>"']/g, (char) => `&#${char.charCodeAt(0)};`);
  return {
    key: null,
    label,
    share: above.share,
    sublabel: t('compare.bar.spaces', compareStore.seriesOf(slug).length),
    color: FIGURE_MINE,
    tip: `<b>${name}</b><br/>${text}`,
  };
});

/** the reader's data, then all the data under the filters, the unknown groups included, or the category drilled into, then the groups */
const columns = computed<Column[]>(() => {
  const bucket = overallRequest.result.value?.buckets[0];
  if (!bucket?.exceedance) return [];
  const drilled = category.value;
  const label = drilled === null ? t('explore_figures.exceedance.all') : keyLabel('building_category', drilled);
  const hintText = t(`explore_figures.exceedance.${drilled === null ? 'all_hint' : 'category_hint'}`);
  const hint = `<span style="color:${MUTED}">${hintText}</span>`;
  // a category of one building type: its bar would repeat the category's
  const single = drilled !== null && known.value.length === 1 && groups.value.length === 1;
  return [
    ...(mineColumn.value ? [mineColumn.value] : []),
    {
      key: null,
      label,
      share: bucket.exceedance.share,
      sublabel: t('buildings_with_count', bucket.n_buildings ?? 0),
      color: FIGURE_CHECK,
      tip: `${tipOf(label, bucket)}<br/>${hint}`,
    },
    ...(single ? [] : groups.value),
  ];
});

/** the plot's width: a label breaks into lines as wide as its column */
const plot = ref<HTMLElement | null>(null);
const plotWidth = ref(0);
const resizes = new ResizeObserver(([entry]) => (plotWidth.value = entry?.contentRect.width ?? 0));
onMounted(() => {
  if (plot.value) resizes.observe(plot.value);
});
onBeforeUnmount(() => resizes.disconnect());

/** the room the y axis' labels take, left of the columns */
const AXIS_ROOM = 40;
/** a column narrower would break a word such as "Single-family": its label turns */
const MIN_COLUMN = 84;
/** past this length in px, a turned label is cut short: the tooltip gives it in full */
const TURNED_LABEL = 160;
const TEXT = '#424242';
const LABEL_RICH = {
  name: { color: TEXT, fontSize: 12, lineHeight: 16 },
  count: { color: MUTED, fontSize: 11, lineHeight: 16 },
};

/** a column's label: its group, then its buildings on a line of their own */
function labelText(column: Column): string {
  // the line break inside the count: between the two, a broken label loses it
  return `{name|${column.label}}{count|\n${column.sublabel}}`;
}

/** the height of a label broken into lines of `width` px, as ECharts lays it out */
function labelHeight(column: Column, width: number): number {
  return new graphic.Text({
    style: { text: labelText(column), width, overflow: 'break', rich: LABEL_RICH },
  }).getBoundingRect().height;
}

/** The columns at `width` px, the share on top; under each, its label and its buildings. */
function optionAt(width: number): EChartsOption {
  const list = columns.value;
  if (!list.length || !width) return {};
  const column = (width - AXIS_ROOM) / list.length;
  const turned = column < MIN_COLUMN;
  const labelWidth = column - 8;
  // the counts on one line: each label ends as far under the axis as the tallest one
  const tallest = turned ? 0 : Math.max(...list.map((c) => labelHeight(c, labelWidth)));
  return {
    tooltip: {
      trigger: 'item',
      formatter: (params) => {
        const first = Array.isArray(params) ? params[0] : params;
        return first ? (list[first.dataIndex]?.tip ?? '') : '';
      },
    },
    grid: plotGrid({ left: 0, right: 0, top: 36, bottom: 0 }),
    xAxis: {
      type: 'category',
      data: list.map((column) => column.label),
      axisLine: { lineStyle: { color: GRID } },
      axisTick: { show: false },
      axisLabel: {
        interval: 0,
        ...(turned
          ? { rotate: 35, width: TURNED_LABEL, overflow: 'truncate' as const }
          : { width: labelWidth, overflow: 'break' as const, verticalAlign: 'bottom' as const, margin: 8 + tallest }),
        formatter: (_: string, i: number) => {
          const label = list[i];
          return label ? labelText(label) : '';
        },
        rich: LABEL_RICH,
      },
    },
    yAxis: {
      ...axisTitle('y', valueHeader.value),
      type: 'value',
      min: 0,
      max: 1,
      interval: 0.25,
      axisLine: { show: false },
      axisTick: { show: false },
      axisLabel: { color: MUTED, fontSize: 11, formatter: (v: number) => formatShare(v) },
      splitLine: { lineStyle: { color: GRID, width: 1 } },
    },
    series: [
      {
        type: 'bar',
        data: list.map((column) => ({ value: column.share, itemStyle: { color: column.color } })),
        barMaxWidth: 56,
        cursor: drillable.value ? 'pointer' : 'default',
        emphasis: { disabled: true },
        label: {
          show: true,
          position: 'top',
          color: TEXT,
          fontSize: 12,
          formatter: (p: { value: unknown }) => (typeof p.value === 'number' ? formatShare(p.value) : ''),
        },
      },
    ],
  };
}

const option = computed(() => optionAt(plotWidth.value));

/** "No construction period for 71% of the hours" */
const unknownText = computed(() => {
  const total = buckets.value.reduce((sum, bucket) => sum + bucket.n, 0);
  const unknown = total - known.value.reduce((sum, bucket) => sum + bucket.n, 0);
  if (!unknown) return '';
  return t('explore_figures.exceedance.unknown', {
    segment: levelName(1),
    share: formatShare(unknown / total),
    periods: periods.value,
  });
});

/** "Not shown, each with fewer than 3 spaces: 2 construction periods.", then how the spaces are counted */
const hiddenText = computed(() => {
  const count = known.value.length - groups.value.length;
  const min = minSpaces.value;
  if (!count || min === undefined) return '';
  const hidden = t('explore_figures.exceedance.hidden', { min, groups: `${count} ${levelName(count)}` }, count);
  return `${hidden} ${t('explore_figures.space_rule')}`;
});

/** what one bar is, that a gap has more causes than the segment, then the groups left out */
const note = computed(() => {
  if (!benchmark.value) return '';
  return [
    t('explore_figures.exceedance.reading', { periods: periods.value }),
    mineColumn.value ? t('compare.mine_reading') : '',
    t('explore_figures.caveat', { level: levelName(1) }),
    hiddenText.value,
  ]
    .filter(Boolean)
    .join(' ');
});

const image = computed<FigureImage>(() => ({
  draw: (width) => drawECharts(optionAt(width), width, props.height),
  pollutants: parameter.value ? [parameter.value] : [],
  reference: benchmark.value,
  notes: unknownText.value ? [unknownText.value] : [],
}));
</script>

<style scoped lang="scss">
.exceedance-figure__hints {
  display: flex;
  flex-wrap: wrap;
  gap: 4px 16px;
  margin-left: auto;
  color: $grey-9;
}
</style>
