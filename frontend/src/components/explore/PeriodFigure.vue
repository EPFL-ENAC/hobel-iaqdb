<template>
  <ChartCard
    :eyebrow="eyebrowText"
    :title="title"
    :note="t('explore_figures.measurement_period.reading')"
    :image="image"
  >
    <FigureFrame :height="height" :loading="loading" :error="error" :empty="empty ? t('plots.no_data') : ''">
      <e-charts autoresize :init-options="initOptions" :option="option" :update-options="updateOptions" />
    </FigureFrame>
  </ChartCard>
</template>

<script setup lang="ts">
/**
 * The years that the datasets cover: one bar per year, the datasets with
 * readings in it, within the selected years and of the selected pollutants.
 * A dataset that covers several years counts in each of them. The tooltip
 * also says how many of them started in that year.
 */
import ECharts from 'vue-echarts';
import type { EChartsOption } from 'echarts';
import { use } from 'echarts/core';
import { BarChart } from 'echarts/charts';
import { SVGRenderer } from 'echarts/renderers';
import { GridComponent, TooltipComponent } from 'echarts/components';
import ChartCard from '@/components/explore/ChartCard.vue';
import { drawECharts, type FigureImage } from '@/components/explore/figureImage';
import FigureFrame from '@/components/explore/FigureFrame.vue';
import { FIGURE_ACCENT, GRID, MUTED, axisTitle, initOptions, plotGrid, updateOptions } from '@/components/plots/charts';
import { exploreFilter } from '@/api/explore';
import { useChartFormat } from '@/composables/useChartFormat';
import { useExploreRequest } from '@/composables/useExploreQuery';

use([SVGRenderer, BarChart, GridComponent, TooltipComponent]);

interface Props {
  eyebrow: string;
  title: string;
  /** height of the plot area */
  height?: number;
}

const props = withDefaults(defineProps<Props>(), { height: 260 });
const { t } = useI18n();
const { formatCount, withPollutants } = useChartFormat();
const filtersStore = useFiltersStore();
const exploreStore = useExploreStore();
/** the selected pollutants, which the figure counts together */
const eyebrowText = computed(() => withPollutants(props.eyebrow, exploreStore.parameters));

const { result, loading, error, empty, load } = useExploreRequest('measurements');

/**
 * Load the readings per year and dataset: on mount and when the filters are
 * applied. The range is always the selected years, so that readings with a
 * wrong date, for example in 1970, do not stretch the axis.
 */
function reload(): void {
  const { min, max } = filtersStore.measurement_years;
  void load({
    agg: 'count',
    by: ['year', 'dataset'],
    grain: 'day',
    filter: exploreFilter(),
    from: `${min}-01-01`,
    to: `${max + 1}-01-01`,
    ...(exploreStore.parameters.length ? { parameters: [...exploreStore.parameters] } : {}),
  });
}

onMounted(reload);
filtersStore.$onAction(({ name, after }) => {
  if (name === 'notifyUpdate') after(reload);
});

/** year → the datasets with readings in it */
const datasetsByYear = computed(() => {
  const map = new Map<number, Set<string>>();
  for (const bucket of result.value?.buckets || []) {
    const [start, dataset] = bucket.key;
    if (!start || !dataset) continue;
    // the start of the year, as a naive timestamp: new Date() would read it as local time
    const year = Number(start.slice(0, 4));
    map.set(year, (map.get(year) ?? new Set()).add(dataset));
  }
  return map;
});

/** year → the datasets whose first year in the range it is */
const startedByYear = computed(() => {
  const first = new Map<string, number>();
  for (const [year, datasets] of datasetsByYear.value)
    for (const dataset of datasets) first.set(dataset, Math.min(first.get(dataset) ?? year, year));
  const counts = new Map<number, number>();
  for (const year of first.values()) counts.set(year, (counts.get(year) ?? 0) + 1);
  return counts;
});

/** every year from the first to the last with readings, gaps included */
const years = computed(() => {
  const keys = [...datasetsByYear.value.keys()];
  if (!keys.length) return [];
  const first = Math.min(...keys);
  return Array.from({ length: Math.max(...keys) - first + 1 }, (_, i) => first + i);
});

const option = computed<EChartsOption>(() => {
  const labels = years.value;
  if (!labels.length) return {};
  return {
    tooltip: {
      trigger: 'axis',
      axisPointer: { type: 'shadow', shadowStyle: { color: 'rgba(0, 0, 0, 0.04)' } },
      formatter: (params) => {
        const item = Array.isArray(params) ? params[0] : params;
        if (!item) return '';
        const year = labels[item.dataIndex] ?? 0;
        return [
          `<b>${year}</b>`,
          `${t('explore_figures.measurement_period.with_readings')}: <b>${formatCount(Number(item.value))}</b>`,
          `${t('explore_figures.measurement_period.started')}: <b>${formatCount(startedByYear.value.get(year) ?? 0)}</b>`,
        ].join('<br/>');
      },
    },
    grid: plotGrid({ left: 0, right: 0, top: 12, bottom: 0 }),
    xAxis: {
      ...axisTitle('x', t('explore_figures.measurement_period.axis_x')),
      type: 'category',
      data: labels.map(String),
      axisLine: { lineStyle: { color: GRID } },
      axisTick: { show: false },
      axisLabel: { color: MUTED, fontSize: 11 },
    },
    yAxis: {
      ...axisTitle('y', t('explore_figures.measurement_period.axis_y')),
      type: 'value',
      minInterval: 1,
      splitNumber: 3,
      axisLine: { show: false },
      axisTick: { show: false },
      axisLabel: { color: MUTED, fontSize: 11 },
      splitLine: { lineStyle: { color: GRID, width: 1 } },
    },
    series: [
      {
        type: 'bar',
        data: labels.map((year) => datasetsByYear.value.get(year)?.size ?? 0),
        barCategoryGap: '20%',
        cursor: 'default',
        itemStyle: { color: FIGURE_ACCENT },
        emphasis: { disabled: true },
      },
    ],
  };
});

/** the image draws the chart again, at its width */
const image = computed<FigureImage>(() => ({ draw: (width) => drawECharts(option.value, width, props.height) }));
</script>
