<template>
  <ChartCard :eyebrow="eyebrowText" :title="title" :note="note" :image="image" time-note>
    <template #controls>
      <FigureMenu
        v-if="parameterOptions.length > 1"
        :label="t('explore_figures.pattern.pollutant')"
        :model-value="parameter"
        :options="parameterOptions"
        @update:model-value="onParameter"
      />
      <FigureMenu
        :label="t('explore_figures.pattern.year')"
        :model-value="year"
        :options="yearOptions"
        @update:model-value="onYear"
      />
      <FigureMenu
        :label="t('explore_figures.pattern.group_by')"
        :model-value="grouping"
        :options="groupingOptions"
        @update:model-value="onGrouping"
      />
      <FigureMenu
        :label="t('explore_figures.pattern.split_by')"
        :model-value="split"
        :options="splitOptions"
        @update:model-value="onSplit"
      />
    </template>
    <FigureFrame :height="height" :loading="loading" :error="error" :empty="emptyMessage">
      <e-charts
        autoresize
        :init-options="initOptions"
        :option="option"
        :update-options="updateOptions"
        @click="onClick"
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
      <button v-if="drilled" type="button" class="figure-link" @click="popTo(0)">
        <q-icon name="arrow_back" size="14px" class="q-mr-xs" />{{ t('explore_figures.pattern.back', { year }) }}
      </button>
      <span v-if="hint" class="pattern-figure__hint">
        <q-icon name="ads_click" size="16px" class="q-mr-xs" />{{ hint }}
      </span>
    </template>
  </ChartCard>
</template>

<script setup lang="ts">
/**
 * A pollutant through the year (#232): the median of each month or season
 * against the reference, a line per climate group or hemisphere, and under it
 * the share of periods above the reference. Over all years, or over one year,
 * where a click on a month shows its days. A long-term reference has no share
 * per month: it compares with one mean per space over the whole period.
 */
import { inScheme } from '@/composables/useClimateDimensions';
import { ASHRAE_GROUP_COLORS } from '@/layers/ashrae_zones';
import ECharts from 'vue-echarts';
import type { EChartsOption } from 'echarts';
import { use } from 'echarts/core';
import { BarChart, LineChart } from 'echarts/charts';
import { SVGRenderer } from 'echarts/renderers';
import {
  GridComponent,
  LegendComponent,
  MarkLineComponent,
  TitleComponent,
  TooltipComponent,
} from 'echarts/components';
import ChartCard from '@/components/explore/ChartCard.vue';
import { drawECharts, type FigureImage } from '@/components/explore/figureImage';
import FigureFrame from '@/components/explore/FigureFrame.vue';
import FigureMenu from '@/components/explore/FigureMenu.vue';
import ReferenceSource from '@/components/explore/ReferenceSource.vue';
import { patternOption } from '@/components/explore/patternChart';
import {
  SPLIT_KEYS,
  mixedLines,
  slotsOf,
  toLines,
  type LineLook,
  type PatternBy,
  type PatternLine,
  type PatternSlot,
  type PatternSplit,
} from '@/components/explore/patternLines';
import {
  FIGURE_ACCENT,
  MUTED,
  SERIES_COLORS,
  SERIES_UNKNOWN,
  initOptions,
  keyLabel,
  updateOptions,
  withUnitName,
} from '@/components/plots/charts';
import { exploreFilter, exploreRange } from '@/api/explore';
import { useChartFormat } from '@/composables/useChartFormat';
import { useParameterChoice } from '@/composables/useContextScope';
import { useDrillStack } from '@/composables/useDrillStack';
import { useExploreRequest } from '@/composables/useExploreQuery';
import { useFigureReference } from '@/composables/useFigureReference';
import type { ExploreBenchmark, ExploreParams, ExploreResult } from '@/models';
import { onFiltersApplied, useLatestRun } from '@/composables/useFilterUpdates';

use([
  SVGRenderer,
  LineChart,
  BarChart,
  GridComponent,
  LegendComponent,
  MarkLineComponent,
  TitleComponent,
  TooltipComponent,
]);

interface Props {
  eyebrow: string;
  title: string;
  /** height of the plot area: the levels, then the shares under them */
  height?: number;
}

/** A period by its months, days or seasons: the levels, the shares above the reference, the mix of groups. */
interface Level {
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

interface Loaded {
  stats: ExploreResult;
  exceedance: ExploreResult | null;
  mix: ExploreResult | null;
}

interface View {
  slots: PatternSlot[];
  lines: PatternLine[];
  /** the points with fewer spaces than the minimum, not shown */
  hidden: number;
  /** the labels of the lines that mix hemispheres, or climate groups */
  mixed: { hemispheres: string[]; climates: string[] };
}

const EMPTY: View = { slots: [], lines: [], hidden: 0, mixed: { hemispheres: [], climates: [] } };

const props = withDefaults(defineProps<Props>(), { height: 404 });
const { t, locale } = useI18n();
const { formatValue, formatShare, describeReference, describeSample, describeHidden, withPollutants } =
  useChartFormat();
const exploreStore = useExploreStore();
const settingsStore = useSettingsStore();

/**
 * the spaces of each pollutant by month of the year, the points of the first view: a pollutant
 * without a month of enough spaces has no point to show (#232)
 */
const sampleRequest = useExploreRequest('measurements');
/** the pollutants measured in enough spaces in one month at least; null until known */
const sampled = computed(() => {
  const buckets = sampleRequest.result.value?.buckets;
  return buckets ? new Set(buckets.flatMap((b) => (b.enough && b.key[1] ? [b.key[1]] : []))) : null;
});
/** pollutants with a reference were measured, but each in too few spaces */
const tooSmall = computed(
  () => !!sampleRequest.result.value?.buckets.some((b) => !!exploreStore.defaultBenchmarkOf(b.key[1] ?? null)),
);

const parameters = useParameterChoice({ withBenchmark: true, among: sampled });
const { parameter, parameterOptions, noDataMessage } = parameters;
/** the pollutant shown, said in the eyebrow: the menu is there only when there is a choice */
const eyebrowText = computed(() => withPollutants(props.eyebrow, parameter.value ? [parameter.value] : []));
/** all years by calendar month or season, or one year; null without a pollutant */
const year = ref<number | 'all' | null>(null);
const grouping = ref<'month' | 'season'>('month');
/** one line first: the reader splits it by climate group or hemisphere */
const split = ref<PatternSplit>('none');
const view = ref<View>(EMPTY);

const yearsRequest = useExploreRequest('measurements');
/** the points of the level shown, split each way: the menu offers a split only with a point to show */
const splitRequests = {
  climate: useExploreRequest('measurements'),
  hemisphere: useExploreRequest('measurements'),
};
const statsRequest = useExploreRequest('measurements');
const exceedanceRequest = useExploreRequest('measurements');
const mixRequest = useExploreRequest('measurements');

const { stack, current, show, popTo } = useDrillStack<Level, Loaded>({
  fetch: loadLevel,
  paint: (level, loaded) => (view.value = toView(level, loaded)),
  clear: () => (view.value = EMPTY),
});

const { benchmark, pick } = useFigureReference(parameter);
const longTerm = computed(() => benchmark.value?.grain === 'space');
const drilled = computed(() => stack.value.length > 1);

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
/** the points hidden as too small (#232), in one line */
const hiddenText = computed(() => {
  const count = view.value.hidden;
  return describeHidden(count, t('explore_figures.pattern.point', count), statsRequest.result.value?.meta.min_spaces);
});
const emptyMessage = computed(() => {
  if (!parameter.value && tooSmall.value)
    return t('explore_figures.pattern.none', { min: sampleRequest.result.value?.meta.min_spaces });
  if (!parameter.value || !benchmark.value || year.value === null) return noDataMessage.value;
  if (statsRequest.empty.value) return noDataMessage.value;
  // every point too small, or none in a period of the level
  if (!loading.value && current.value && !view.value.lines.length) return hiddenText.value || noDataMessage.value;
  return '';
});

const hint = computed(() =>
  current.value?.by === 'month' && view.value.lines.length ? t('explore_figures.hint_drill') : '',
);

/**
 * the years with a point of enough spaces for the pollutant: calendar years by month, season
 * years (1 December to 30 November) by season
 */
function yearsOf(result: ExploreResult | null): number[] {
  const years = (result?.buckets || []).flatMap((b) => (b.enough && b.key[0] ? [Number(b.key[0].slice(0, 4))] : []));
  return [...new Set(years)];
}

const yearOptions = computed(() => [
  { value: 'all' as const, label: t('explore_figures.pattern.all_years') },
  ...yearsOf(yearsRequest.result.value)
    .sort((a, b) => b - a)
    .map((y) => ({ value: y, label: String(y) })),
]);
const groupingOptions = computed(() =>
  (['month', 'season'] as const).map((value) => ({ value, label: t(`explore_figures.pattern.groupings.${value}`) })),
);
/** the climate split of the reader's scheme */
const climateSplit = computed(() => inScheme('climate_group', settingsStore.climateScheme) as PatternSplit);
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
const splitOptions = computed(() =>
  (['none', climateSplit.value, 'hemisphere'] as const).filter(splitDrawn).map((value) => ({
    value,
    label: t(`explore_figures.pattern.splits.${value}`),
  })),
);

/** a newer refresh stops the rounds of the one under way */
const beginRefresh = useLatestRun();

/** The spaces of each pollutant, then the pollutant, then the year, then load: on mount and when the filters are applied. */
async function refresh(): Promise<void> {
  const live = beginRefresh();
  await sampleRequest.load({
    filter: exploreFilter(),
    ...exploreRange(),
    agg: 'sample',
    by: ['month_of_year', 'parameter'],
    grain: 'day',
    ...(exploreStore.parameters.length ? { parameters: [...exploreStore.parameters] } : {}),
  });
  if (!live()) return;
  await parameters.refresh();
  if (!live()) return;
  await reloadYears();
}

async function onParameter(value: string | null): Promise<void> {
  parameter.value = value;
  await reloadYears();
}

function onYear(value: number | 'all' | null): void {
  year.value = value;
  void restart();
}

/** another grouping: its own years, as a season year starts on 1 December */
function onGrouping(value: 'month' | 'season'): void {
  grouping.value = value;
  void reloadYears();
}

/** another split: the same periods, drilled month included */
function onSplit(value: PatternSplit): void {
  split.value = value;
  void rebuild();
}

onMounted(() => void refresh());
onFiltersApplied(() => void refresh());
// another climate scheme: its groups, for the lines and for the mix said under the chart
watch(climateSplit, (next) => {
  if (split.value === 'climate_group' || split.value === 'ashrae_group') split.value = next;
  void rebuild();
});

/** another reference: the same periods, against it */
function onReference(b: ExploreBenchmark): void {
  pick(b);
  void rebuild();
}

/** The years of the grouping with enough spaces for the pollutant: keeps the year if still offered, else all years. */
async function reloadYears(): Promise<void> {
  if (!parameter.value) {
    await yearsRequest.load(null);
    year.value = null;
    return restart();
  }
  // a year is offered with a point to show: one month, or one season, of enough spaces
  const value = await yearsRequest.load({
    filter: exploreFilter(),
    ...exploreRange(),
    agg: 'sample',
    by: grouping.value === 'season' ? ['season_year', 'season'] : ['year', 'month'],
    parameters: [parameter.value],
    grain: 'day',
  });
  if (!value) return;
  const years = yearsOf(value);
  if (year.value === null || (year.value !== 'all' && !years.includes(year.value))) year.value = 'all';
  return restart();
}

/** The requests of one period: a year or a month, or all years when `from` and `to` are null. */
function levelOf(by: PatternBy, from: string | null, to: string | null): Level | null {
  const b = benchmark.value;
  if (!parameter.value || !b) return null;
  const base: ExploreParams = {
    filter: exploreFilter(),
    parameters: [parameter.value],
    ...(from && to ? { from, to } : exploreRange()),
  };
  const groups = split.value === 'none' ? [by] : [by, split.value];
  return {
    // levels as daily means for one space; the shares at the reference's own averaging
    stats: { ...base, by: groups, agg: 'stats', grain: 'day' },
    exceedance:
      b.grain === 'space' ? null : { ...base, by: groups, agg: 'exceedance', grain: b.grain, threshold: b.value },
    mix: { ...base, by: [climateSplit.value, 'hemisphere'], agg: 'count', grain: 'day' },
    by,
    split: split.value,
    from,
    to,
  };
}

/** Rebuild the first level, all years or the year, and load it: unsplit if its split has no point to show. */
async function restart(): Promise<void> {
  const y = year.value;
  if (y === null) return show([]);
  const season = grouping.value === 'season';
  const first = () => (y === 'all' ? levelOf(season ? 'season' : 'month_of_year', null, null) : yearLevel(y, season));
  await probeSplits(first());
  if (!splitDrawn(split.value)) split.value = 'none';
  const level = first();
  return show(level ? [level] : []);
}

/** Load the points of a level split each way, for the split menu. */
async function probeSplits(level: Level | null): Promise<void> {
  await Promise.all(
    ([climateSplit.value, 'hemisphere'] as const).map((value) =>
      splitRequest(value).load(level && { ...level.stats, agg: 'sample', by: [level.by, value] }),
    ),
  );
}

/**
 * One year by month, or by season from 1 December of the year before:
 * December, January and February are one season in both hemispheres, so a
 * calendar year would put the end of one winter (or southern summer) and the
 * start of the next in one point. The year stays inside the filters' period:
 * the first season year starts with the filters, the last one ends with them.
 */
function yearLevel(y: number, season: boolean): Level | null {
  const { from, to } = exploreRange();
  const [start, end] = season ? [`${y - 1}-12-01`, `${y}-12-01`] : [`${y}-01-01`, `${y + 1}-01-01`];
  // ISO dates: the later start and the earlier end
  return levelOf(season ? 'season' : 'month', from && from > start ? from : start, to && to < end ? to : end);
}

/** Rebuild the levels shown, drilled month included, and load the last one. */
function rebuild(): Promise<void> {
  return show(stack.value.flatMap((level) => levelOf(level.by, level.from, level.to) ?? []));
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

/** a line's label, colour and place: the colour follows the group, never its rank */
function lookOf(split: PatternSplit, key: string | null): LineLook {
  if (split === 'none') return { label: t('explore_figures.pattern.the_line'), color: FIGURE_ACCENT, order: 0 };
  const keys = SPLIT_KEYS[split];
  const order = key === null ? -1 : keys.indexOf(key);
  if (key === null || order < 0)
    return { label: t(`explore_figures.pattern.unknown.${split}`), color: SERIES_UNKNOWN, order: keys.length };
  const label = split === 'hemisphere' ? t(`explore_figures.pattern.hemispheres.${key}`) : keyLabel(split, key);
  const colors = split === 'ashrae_group' ? ASHRAE_GROUP_COLORS : SERIES_COLORS;
  return { label, color: colors[order] ?? SERIES_UNKNOWN, order };
}

function toView(level: Level, { stats, exceedance, mix }: Loaded): View {
  const slots = slotsOf(level.by, level, locale.value, (key) => t(`explore_figures.pattern.seasons.${key}`));
  const { lines, hidden } = toLines(level.by, slots, stats, exceedance, (key) => lookOf(level.split, key));
  return { slots, lines, hidden, mixed: mixedLines(level.by, level.split, lines, mix) };
}

const unit = computed(() => statsRequest.result.value?.meta.unit || benchmark.value?.unit || '');

const referenceText = computed(() => (benchmark.value ? describeReference(benchmark.value) : ''));

/** the periods the reference averages over, e.g. "days" */
const periodsText = computed(() =>
  benchmark.value ? t(`explore_figures.distribution.periods.${benchmark.value.grain}`) : '',
);

/** "The year 2023 runs from 1 December 2022 to 30 November 2023, so that each season is whole." */
function seasonYear(y: number): string {
  return t('explore_figures.pattern.season_year', { year: String(y), previous: String(y - 1) });
}

/** what one point is, the year of a season view, the points hidden, and the lines that mix hemispheres or climates */
const note = computed(() => {
  const { lines, mixed } = view.value;
  const level = current.value;
  if (!lines.length || !level) return '';
  // the groups' names in quotes: a climate group's name holds a comma
  const list = (labels: string[]) =>
    level.split === 'none'
      ? t('explore_figures.pattern.the_line')
      : new Intl.ListFormat(locale.value, { type: 'conjunction' }).format(
          labels.map((name) => t('explore_figures.pattern.line_name', { name })),
        );
  return [
    t(`explore_figures.pattern.reading_${level.by}`),
    level.by === 'season' && level.to && level.from?.endsWith('-12-01') ? seasonYear(Number(level.to.slice(0, 4))) : '',
    lines.length === 1 ? t('explore_figures.pattern.reading_band') : '',
    hiddenText.value,
    mixed.hemispheres.length ? t('explore_figures.pattern.mixed_hemispheres', { lines: list(mixed.hemispheres) }) : '',
    mixed.climates.length ? t('explore_figures.pattern.mixed_climates', { lines: list(mixed.climates) }) : '',
  ]
    .filter(Boolean)
    .join(' ');
});

/** a coloured dot before a line's name in the tooltip */
function dot(color: string): string {
  return `<span style="display:inline-block;width:8px;height:8px;border-radius:50%;margin-right:6px;background:${color}"></span>`;
}

/** the tooltip of a period: per line, its median and middle half, then its sample and its share above the reference */
function tooltipOf(index: number): string {
  const slot = view.value.slots[index];
  const level = current.value;
  if (!slot || !level) return '';
  const u = unit.value ? ` ${unit.value}` : '';
  const rows = view.value.lines.flatMap((line) => {
    const p = line.points[index];
    if (!p) return [];
    const name = level.split === 'none' ? '' : `${dot(line.color)}${line.label}: `;
    const above =
      p.above === null
        ? ''
        : t('explore_figures.pattern.tip_above', {
            share: formatShare(p.above),
            periods: periodsText.value,
            value: referenceText.value,
          });
    const facts = [describeSample(p.bucket), above].filter(Boolean).join(' · ');
    const levels = `<b>${formatValue(p.stats.p50)}${u}</b> (${formatValue(p.stats.p25)} – ${formatValue(p.stats.p75)})`;
    return [`${name}${levels}`, `<span style="color:${MUTED}">${facts}</span>`];
  });
  if (!rows.length) return '';
  const period = level.by === 'day' ? `${slot.label} ${level.from?.slice(0, 7) ?? ''}` : slot.label;
  return [`<b>${period}</b> · ${t('explore_figures.pattern.tip_levels')}`, ...rows].join('<br/>');
}

const option = computed<EChartsOption>(() => {
  const b = benchmark.value;
  const level = current.value;
  if (!b || !level) return {};
  return patternOption({
    slots: view.value.slots,
    lines: view.value.lines,
    reference: { value: b.value, label: t('explore_figures.pattern.reference', { value: referenceText.value }) },
    shares: !longTerm.value,
    // a long-term reference: the strip says why it has no bars
    sharesTitle: longTerm.value
      ? t('explore_figures.pattern.no_share_long_term')
      : t('explore_figures.pattern.share_above', {
          periods: periodsText.value,
          value: referenceText.value,
        }).toUpperCase(),
    // the levels are daily means, whatever the reference's averaging
    yName: withUnitName(t('explore_figures.mean_axis.day'), unit.value),
    clickable: level.by === 'month',
    legend: level.split !== 'none',
    tooltip: tooltipOf,
    formatValue,
    formatShare,
  });
});

const image = computed<FigureImage>(() => ({
  draw: (width) => drawECharts(option.value, width, props.height),
  pollutants: parameter.value ? [parameter.value] : [],
  reference: benchmark.value,
}));

/** a click on a month of a year, its point or its bar, shows its days */
function onClick(event: { componentType?: string; dataIndex?: number }): void {
  const level = current.value;
  const index = event.dataIndex;
  if (!level || level.by !== 'month' || event.componentType !== 'series' || index === undefined) return;
  const slot = view.value.slots[index];
  if (!slot || !view.value.lines.some((line) => line.points[index])) return;
  const to = new Date(`${slot.key}T00:00:00Z`);
  to.setUTCMonth(to.getUTCMonth() + 1);
  const next = levelOf('day', slot.key, to.toISOString().slice(0, 10));
  if (next) void show([...stack.value, next]);
}
</script>

<style scoped lang="scss">
.pattern-figure__hint {
  margin-left: auto;
  color: $grey-9;
}
</style>
