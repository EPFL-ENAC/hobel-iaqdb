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
        <e-charts autoresize :init-options="initOptions" :option="option" :update-options="updateOptions" />
      </div>
    </FigureFrame>
    <ReferenceSource v-if="!emptyMessage" :parameter="parameter" :benchmark="benchmark" compared @pick="onReference" />
    <template v-if="unknownText && !emptyMessage" #footer>
      <span class="exceedance-figure__hint">{{ unknownText }}</span>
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
 * pollutants and the segments with a group to show.
 */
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
import { useFigureReference } from '@/composables/useFigureReference';
import type { ExploreBenchmark, ExploreBucket, ExploreParams } from '@/models';
import { onFiltersApplied, useLatestRun } from '@/composables/useFilterUpdates';

use([SVGRenderer, BarChart, GridComponent, TooltipComponent]);

/** the building segments of the menu, in its order */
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
const exploreStore = useExploreStore();
const compareStore = useCompareStore();

/** each segment's groups for every pollutant: the spaces behind a group are the same at every grain */
const sampleRequests = SEGMENTS.map((key) => ({ key, request: useExploreRequest('measurements') }));

/** a known group of enough spaces, for the pollutant in `key[1]` */
function shown(bucket: ExploreBucket): boolean {
  return !!bucket.enough && !isUnknownKey(bucket.key[0]);
}

/** the pollutants with a group to show in one segment at least; null until known */
const segmented = computed(() => {
  const loaded = sampleRequests.map(({ request }) => request.result.value?.buckets);
  if (loaded.some((buckets) => !buckets)) return null;
  return new Set(loaded.flatMap((buckets) => (buckets ?? []).filter(shown).flatMap((bucket) => bucket.key[1] ?? [])));
});

/** pollutants with a reference were measured, but in no group with enough spaces */
const tooSmall = computed(() =>
  sampleRequests.some(({ request }) =>
    request.result.value?.buckets.some((bucket) => !!exploreStore.defaultBenchmarkOf(bucket.key[1] ?? null)),
  ),
);

/** the spaces a group needs, from the backend */
const minSpaces = computed(() =>
  sampleRequests.map(({ request }) => request.result.value?.meta.min_spaces).find((min) => min !== undefined),
);

const parameters = useParameterChoice({ withBenchmark: true, among: segmented });
const { parameter, parameterOptions, noDataMessage } = parameters;
const { benchmark, pick } = useFigureReference(parameter);
/** the pollutant shown, said in the eyebrow: the menu is there only when there is a choice */
const eyebrowText = computed(() => withPollutants(props.eyebrow, parameter.value ? [parameter.value] : []));

const segment = ref<Segment>(SEGMENTS[0]);
/** the segments with a group to show for the pollutant */
const segmentOptions = computed(() =>
  sampleRequests
    .filter(({ request }) =>
      request.result.value?.buckets.some((bucket) => bucket.key[1] === parameter.value && shown(bucket)),
    )
    .map(({ key }) => ({ value: key, label: t(`explore_figures.exceedance.segments.${key}`) })),
);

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
const allRequests = [...sampleRequests.map(({ request }) => request), overallRequest, segmentRequest];

const loading = computed(() => allRequests.some((request) => request.loading.value));
const error = computed(() => allRequests.map((request) => request.error.value).find(Boolean) ?? null);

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
  await Promise.all(sampleRequests.map(({ key, request }) => request.load(sampleQuery(key))));
  if (!live()) return;
  await parameters.refresh();
  if (!live()) return;
  settleSegment();
  await reload();
}

/** The stats query carries the spaces of each group; the page's pollutants, if any, narrow it. */
function sampleQuery(key: Segment): ExploreParams {
  return {
    agg: 'stats',
    by: [key, 'parameter'],
    grain: 'day',
    filter: exploreFilter(),
    ...exploreRange(),
    ...(exploreStore.parameters.length ? { parameters: [...exploreStore.parameters] } : {}),
  };
}

function onParameter(value: string | null): void {
  parameter.value = value;
  settleSegment();
  void reload();
}

function onSegment(value: Segment): void {
  segment.value = value;
  void segmentRequest.load(segmentQuery());
}

/** another reference: other shares, and other periods when its averaging differs */
function onReference(b: ExploreBenchmark): void {
  pick(b);
  void reload();
}

onMounted(() => void refresh());
onFiltersApplied(() => void refresh());

/** The distribution's exceedance query for all the data; none without a pollutant and its reference. */
function exceedanceQuery(): ExploreParams | null {
  const b = benchmark.value;
  const slug = parameter.value;
  if (!slug || !b) return null;
  return {
    parameters: [slug],
    grain: b.grain,
    filter: exploreFilter(),
    ...exploreRange(),
    agg: 'exceedance',
    threshold: b.value,
  };
}

/** The same, by the segment. */
function segmentQuery(): ExploreParams | null {
  const base = exceedanceQuery();
  return base && { ...base, by: [segment.value] };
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
  return t(`explore_figures.level_names.${segment.value}`, count);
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
      : keyLabel(segment.value, value);
  return {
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
    label,
    share: above.share,
    sublabel: t('compare.bar.spaces', compareStore.seriesOf(slug).length),
    color: FIGURE_MINE,
    tip: `<b>${name}</b><br/>${text}`,
  };
});

/** the reader's data, all the data under the filters, the unknown groups included, then the groups */
const columns = computed<Column[]>(() => {
  const bucket = overallRequest.result.value?.buckets[0];
  if (!bucket?.exceedance) return [];
  const label = t('explore_figures.exceedance.all');
  const hint = `<span style="color:${MUTED}">${t('explore_figures.exceedance.all_hint')}</span>`;
  return [
    ...(mineColumn.value ? [mineColumn.value] : []),
    {
      label,
      share: bucket.exceedance.share,
      sublabel: t('buildings_with_count', bucket.n_buildings ?? 0),
      color: FIGURE_CHECK,
      tip: `${tipOf(label, bucket)}<br/>${hint}`,
    },
    ...groups.value,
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
        cursor: 'default',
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
.exceedance-figure__hint {
  margin-left: auto;
  color: $grey-9;
}
</style>
