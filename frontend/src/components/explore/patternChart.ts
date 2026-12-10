/**
 * The ECharts option of the monthly pattern: a median line per group over the
 * periods, against the reference, and under them the shares of periods above
 * it. A single line also gets its middle half as a band.
 */
import type { EChartsOption, LineSeriesOption, BarSeriesOption } from 'echarts';
import { FIGURE_GAP, GRID, MUTED, axisTitle, niceTicks } from '@/components/plots/charts';
import type { PatternLine, PatternSlot } from '@/components/explore/patternLines';
import type { MyLine } from '@/composables/useMyPatternLine';

export interface PatternChartInput {
  slots: PatternSlot[];
  lines: PatternLine[];
  /** the reader's own line (#234): medians only, no band, no share */
  mine: MyLine | null;
  /** the reference's value, and the label of its red line */
  reference: { value: number; label: string };
  /** false for a long-term reference: no share per period */
  shares: boolean;
  /** the title over the shares, or why there are none */
  sharesTitle: string;
  /** the y axis title */
  yName: string;
  /** a click on a period shows its days */
  clickable: boolean;
  /** a legend names the lines: with a split or the reader's line, even of one line */
  legend: boolean;
  /** the tooltip of a slot */
  tooltip: (index: number) => string;
  formatValue: (value: number) => string;
  formatShare: (value: number) => string;
}

const LEFT = 48;
const AXIS_LABEL = { color: MUTED, fontSize: 11 };

/**
 * the levels' grid, then the shares' grid under it, in pixels from the top;
 * room above the levels for the reference's label when the reference is the
 * top tick, and for the legend
 */
function grids(legend: boolean) {
  const room = legend ? 24 : 0;
  return { levels: { top: 36 + room, height: 200 - room }, shares: { top: 292, height: 72 } };
}

/** the levels' scale: the band, or the medians without one, and the reference */
function levelTicks({ lines, mine, reference }: PatternChartInput): number[] {
  const values = [
    ...lines.flatMap((line) =>
      line.points.flatMap((p) => (!p ? [] : lines.length === 1 ? [p.stats.p25, p.stats.p75] : [p.stats.p50])),
    ),
    ...(mine?.values.flatMap((v) => (v === null ? [] : [v])) ?? []),
  ];
  return niceTicks(Math.min(...values, reference.value), Math.max(...values, reference.value), 4);
}

/** the middle half of a single line, stacked on its floor that is not drawn */
function band(line: PatternLine): LineSeriesOption[] {
  const common = { type: 'line' as const, stack: 'band', lineStyle: { opacity: 0 }, symbol: 'none', silent: true };
  return [
    { ...common, data: line.points.map((p) => p?.stats.p25 ?? '-'), tooltip: { show: false } },
    {
      ...common,
      data: line.points.map((p) => (p ? p.stats.p75 - p.stats.p25 : '-')),
      areaStyle: { color: line.color, opacity: 0.18 },
    },
  ];
}

/** the reference as a red line, labelled at its right end */
function referenceLine(reference: PatternChartInput['reference']): NonNullable<LineSeriesOption['markLine']> {
  return {
    silent: true,
    symbol: 'none',
    lineStyle: { color: FIGURE_GAP, type: 'solid', width: 1.5 },
    label: {
      position: 'insideEndTop',
      distance: 6,
      padding: [2, 0, 4, 0],
      lineHeight: 16,
      color: FIGURE_GAP,
      fontSize: 11,
      formatter: reference.label,
    },
    data: [{ yAxis: reference.value }],
  };
}

/** a median line per group, the first carrying the reference */
function medians(input: PatternChartInput): LineSeriesOption[] {
  return input.lines.map((line, i) => ({
    type: 'line',
    name: line.label,
    data: line.points.map((p) => p?.stats.p50 ?? '-'),
    connectNulls: false,
    symbol: 'circle',
    symbolSize: 6,
    lineStyle: { color: line.color, width: 1.5 },
    itemStyle: { color: 'white', borderColor: line.color, borderWidth: 1.5 },
    cursor: input.clickable ? 'pointer' : 'default',
    // the reference's label sits above the line: not cut at the grid's edge
    clip: false,
    ...(i === 0 ? { markLine: referenceLine(input.reference) } : {}),
  }));
}

/** the reader's medians, over the groups' lines; not clickable, as the drill shows the database */
function mineLine(input: PatternChartInput): LineSeriesOption[] {
  const mine = input.mine;
  if (!mine) return [];
  return [
    {
      type: 'line',
      name: mine.label,
      data: mine.values.map((v) => v ?? '-'),
      connectNulls: false,
      symbol: 'circle',
      symbolSize: 6,
      lineStyle: { color: mine.color, width: 2 },
      itemStyle: { color: mine.color, borderColor: mine.color, borderWidth: 1.5 },
      z: 3,
      clip: false,
    },
  ];
}

/** the shares above the reference, side by side per period; a label on each bar of a single line */
function shareBars(input: PatternChartInput): BarSeriesOption[] {
  if (!input.shares) return [];
  return input.lines.map((line) => ({
    type: 'bar',
    name: line.label,
    xAxisIndex: 1,
    yAxisIndex: 1,
    data: line.points.map((p) => p?.above ?? '-'),
    barCategoryGap: '40%',
    itemStyle: { color: line.color },
    cursor: input.clickable ? 'pointer' : 'default',
    label: {
      show: input.lines.length === 1,
      position: 'top',
      color: MUTED,
      fontSize: 11,
      formatter: (p: { value: unknown }) => (typeof p.value === 'number' ? input.formatShare(p.value) : ''),
    },
  }));
}

/** the periods under each grid, labelled under the shares only */
function xAxes(input: PatternChartInput): NonNullable<EChartsOption['xAxis']> {
  const data = input.slots.map((slot) => slot.label);
  const common = { type: 'category' as const, data, axisTick: { show: false } };
  return [
    { ...common, gridIndex: 0, axisLine: { show: false }, axisLabel: { show: false } },
    { ...common, gridIndex: 1, axisLine: { lineStyle: { color: GRID } }, axisLabel: AXIS_LABEL },
  ];
}

/** the levels' scale, and the shares' scale where the tallest bar fills the strip, its label above it */
function yAxes(input: PatternChartInput): NonNullable<EChartsOption['yAxis']> {
  const ticks = levelTicks(input);
  const low = ticks[0] ?? 0;
  const high = ticks[ticks.length - 1] ?? 1;
  return [
    {
      ...axisTitle('y', input.yName),
      type: 'value',
      gridIndex: 0,
      min: low,
      max: high,
      interval: (ticks[1] ?? high) - low,
      axisLine: { show: false },
      axisTick: { show: false },
      axisLabel: { ...AXIS_LABEL, formatter: (v: number) => input.formatValue(v) },
      splitLine: { lineStyle: { color: GRID, width: 1 } },
    },
    {
      type: 'value',
      gridIndex: 1,
      min: 0,
      max: (extent: { max: number }) => Math.max(extent.max, 0.01) * 1.35,
      show: false,
    },
  ];
}

/** the legend of the lines, in their colour; a click hides nothing */
function legendOf(input: PatternChartInput): NonNullable<EChartsOption['legend']> {
  if (!input.legend) return { show: false };
  return {
    top: 4,
    left: LEFT - 6,
    selectedMode: false,
    icon: 'roundRect',
    itemWidth: 14,
    itemHeight: 4,
    textStyle: { color: '#424242', fontSize: 11 },
    data: [...input.lines, ...(input.mine ? [input.mine] : [])].map((line) => ({
      name: line.label,
      itemStyle: { color: line.color },
    })),
  };
}

export function patternOption(input: PatternChartInput): EChartsOption {
  if (!input.lines.length) return {};
  const { levels, shares } = grids(input.legend);
  return {
    title: {
      text: input.sharesTitle,
      left: LEFT,
      top: shares.top - 34,
      textStyle: { color: MUTED, fontSize: 11, fontWeight: 'normal' },
    },
    legend: legendOf(input),
    tooltip: {
      trigger: 'axis',
      axisPointer: { type: 'shadow', shadowStyle: { color: 'rgba(0, 0, 0, 0.04)' } },
      formatter: (params) => {
        const first = Array.isArray(params) ? params[0] : params;
        return first ? input.tooltip(first.dataIndex) : '';
      },
    },
    grid: [
      { left: LEFT, right: 16, ...levels },
      { left: LEFT, right: 16, ...shares },
    ],
    xAxis: xAxes(input),
    yAxis: yAxes(input),
    series: [
      ...(input.lines.length === 1 && input.lines[0] ? band(input.lines[0]) : []),
      ...medians(input),
      ...mineLine(input),
      ...shareBars(input),
    ],
  };
}
