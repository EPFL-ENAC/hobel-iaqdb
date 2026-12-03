<template>
  <ChartCard :eyebrow="eyebrow" :title="title" :note="note" :image="image" time-note>
    <template #controls>
      <span class="figure-field">
        <span>{{ t('explore_figures.correlation.method') }}</span>
        <FigureToggle :model-value="method" :options="methodOptions" @update:model-value="onMethod" />
      </span>
      <span class="figure-field figure-field--bare">
        <MatrixPicker
          :model-value="selected"
          :options="coverage.options.value"
          :records="coverage.records.value"
          :locked="exploreStore.parameters"
          :defaults="DEFAULT_SET"
          :max="MAX_PARAMETERS"
          :eyebrow="eyebrow"
          :loading="coverage.loading.value"
          @update:model-value="onPicked"
        />
      </span>
    </template>
    <FigureFrame
      :height="height"
      :loading="loading"
      :error="error"
      :empty="emptyMessage"
      :slow="t('explore_figures.correlation.slow')"
    >
      <div class="correlation-figure__matrix" :style="gridStyle" role="table">
        <template v-for="(row, j) in order" :key="row">
          <span class="correlation-figure__label" :style="`grid-row: ${j + 1}; grid-column: 1;`" role="rowheader">{{
            shortParameterName(row)
          }}</span>
          <button
            v-for="(col, i) in order"
            :key="col"
            type="button"
            class="correlation-figure__cell"
            :class="{
              'correlation-figure__cell--self': row === col,
              'correlation-figure__cell--strongest': isStrongest(row, col),
            }"
            :style="cellStyle(row, col, i, j)"
            :disabled="row === col || !cellOf(row, col)?.n"
            @click="onCell(row, col)"
          >
            <span>{{ row === col ? '–' : formatR(cellOf(row, col)?.r ?? null) }}</span>
            <!-- the studies behind r: one or two can make a pooled r on their own -->
            <span v-if="row !== col && studiesOf(row, col)" class="correlation-figure__studies">{{
              studiesOf(row, col)
            }}</span>
            <q-tooltip v-if="row !== col">
              <div>
                <b>{{ shortParameterName(col) }} × {{ shortParameterName(row) }}</b>
              </div>
              <div>{{ describe(row, col) }}</div>
              <div v-if="cellOf(row, col)?.enough">{{ withinOf(row, col) }}</div>
            </q-tooltip>
          </button>
        </template>
        <span
          v-for="(col, i) in order"
          :key="`x-${col}`"
          class="correlation-figure__label correlation-figure__label--x"
          :style="`grid-row: ${order.length + 1}; grid-column: ${i + 2};`"
          >{{ shortParameterName(col) }}</span
        >
      </div>
    </FigureFrame>
    <StudiesDialog
      v-model="studiesOpen"
      :title="listedTitle"
      :method="method"
      :r="listed?.cell.r"
      :within="listed?.cell.within"
      :points-label="t('explore_figures.studies.paired_hours')"
    >
      <template v-if="listed?.cell.r !== null" #footer>
        <q-btn v-close-popup flat no-caps :label="t('explore_figures.studies.plot_pair')" @click="onPlot" />
      </template>
    </StudiesDialog>
  </ChartCard>
</template>

<script setup lang="ts">
/**
 * How the pollutants move together: one cell per pair, the correlation of
 * their hourly means in the same space at the same hour, teal when they rise
 * together, red when one falls as the other rises. The strongest pair is
 * outlined. A click on a cell lists the studies behind its r, with a
 * button that plots the pair. The matrix opens on a default set, and adds
 * the pollutants selected in the filters; a dialog picks others.
 */
import ChartCard from '@/components/explore/ChartCard.vue';
import { drawMatrix } from '@/components/explore/figureDrawings';
import { ACCENT, GAP, GREY_7, INK, MUTED_FILL, TRACK, type FigureImage } from '@/components/explore/figureImage';
import FigureFrame from '@/components/explore/FigureFrame.vue';
import FigureToggle from '@/components/explore/FigureToggle.vue';
import MatrixPicker from '@/components/explore/MatrixPicker.vue';
import StudiesDialog from '@/components/explore/StudiesDialog.vue';
import { shortParameterName } from '@/components/plots/charts';
import { exploreFilter, exploreRange } from '@/api/explore';
import { useChartFormat } from '@/composables/useChartFormat';
import { useParametersWithRecords } from '@/composables/useContextScope';
import { useExploreRequest } from '@/composables/useExploreQuery';
import type { ExploreWithin } from '@/models';
import { onFiltersApplied, useLatestRun } from '@/composables/useFilterUpdates';

interface Props {
  eyebrow: string;
  title: string;
  /** height of the matrix: its cells share it, however many pollutants */
  height?: number;
}

type Method = 'pearson' | 'spearman';

const props = withDefaults(defineProps<Props>(), { height: 380 });
const { t, locale } = useI18n();
const { describeWithin } = useChartFormat();
const exploreStore = useExploreStore();

/** the endpoint caps a matrix at 10 parameters (45 cells) */
const MAX_PARAMETERS = 10;
/** the pollutants the matrix opens on, when they have data: the five most survey respondents named (#229) */
const DEFAULT_SET = ['co2', 'pm2_5', 'air_temperature', 'relative_humidity', 'no2'];

/** picked in the dialog, else the default set; the matrix adds the pollutants selected in the filters */
const base = ref<string[]>([...DEFAULT_SET]);
/** the pollutants of the matrix */
const selected = ref<string[]>([]);
const method = ref<Method>('spearman');

const coverage = useParametersWithRecords();
const { result, loading, error, empty, load } = useExploreRequest('relationships');

const methodOptions = computed<{ value: Method; label: string }[]>(() => [
  { value: 'pearson', label: t('plots.pearson') },
  { value: 'spearman', label: t('plots.spearman') },
]);

/** what one cell is and what its colour says */
const note = computed(() => t('explore_figures.correlation.reading', { method: t(`plots.${method.value}`) }));

const emptyMessage = computed(() => {
  if (selected.value.length < 2) return t('explore_figures.correlation.pick_two');
  return empty.value ? t('plots.no_data') : '';
});

/** the axis order: as the matrix returned it */
const order = computed(() => result.value?.meta.parameters || []);

interface Cell {
  r: number | null;
  n: number;
  spaces: number;
  studies: number | undefined;
  enough: boolean;
  within: ExploreWithin | undefined;
}

/** r, paired hours, spaces and studies of each pair, both orders */
const cells = computed(() => {
  const map = new Map<string, Cell>();
  for (const bucket of result.value?.buckets || []) {
    const [a, b] = bucket.key;
    if (!a || !b) continue;
    const cell = {
      r: bucket.n ? (bucket.fit?.r ?? null) : null,
      n: bucket.n,
      spaces: bucket.n_spaces ?? 0,
      studies: bucket.n_studies,
      enough: bucket.enough !== false,
      within: bucket.within,
    };
    map.set(`${a}|${b}`, cell);
    map.set(`${b}|${a}`, cell);
  }
  return map;
});

function cellOf(a: string, b: string) {
  return cells.value.get(`${a}|${b}`);
}

/** the pair with the largest |r| */
const strongest = computed(() => {
  let best: { key: string; r: number } | null = null;
  for (const [key, cell] of cells.value)
    if (cell.r !== null && (!best || Math.abs(cell.r) > Math.abs(best.r))) best = { key, r: cell.r };
  return best?.key ?? null;
});

function isStrongest(a: string, b: string): boolean {
  const key = strongest.value;
  return !!key && (key === `${a}|${b}` || key === `${b}|${a}`);
}

const gridStyle = computed(() => {
  const n = order.value.length;
  return `grid-template-columns: auto repeat(${n}, minmax(0, 1fr)); grid-template-rows: repeat(${n}, minmax(0, 1fr)) auto;`;
});

/** teal as they rise together, red as one falls; the stronger, the deeper */
function cellStyle(a: string, b: string, i: number, j: number): string {
  const place = `grid-row: ${j + 1}; grid-column: ${i + 2};`;
  const r = a === b ? null : (cellOf(a, b)?.r ?? null);
  if (r === null) return place;
  const depth = 0.12 + 0.88 * Math.abs(r);
  const color = r >= 0 ? `rgba(74, 163, 154, ${depth})` : `rgba(229, 57, 43, ${depth * 0.6})`;
  const text = Math.abs(r) > 0.6 ? 'white' : 'inherit';
  return `${place} background: ${color}; color: ${text};`;
}

/** the matrix in the image, coloured as the cells are */
const image = computed<FigureImage>(() => ({
  draw: (width) =>
    drawMatrix(
      {
        labels: order.value.map(shortParameterName),
        cells: order.value.map((row) =>
          order.value.map((col) => {
            const r = row === col ? null : (cellOf(row, col)?.r ?? null);
            if (row === col) return { text: '–', fill: MUTED_FILL, opacity: 1, ink: GREY_7, strongest: false };
            if (r === null) return { text: '–', fill: TRACK, opacity: 1, ink: INK, strongest: false };
            const depth = 0.12 + 0.88 * Math.abs(r);
            return {
              text: formatR(r),
              fill: r >= 0 ? ACCENT : GAP,
              opacity: r >= 0 ? depth : depth * 0.6,
              ink: Math.abs(r) > 0.6 ? 'white' : INK,
              strongest: isStrongest(row, col),
            };
          }),
        ),
        height: props.height,
      },
      width,
    ),
}));

/** .28, -.21: two decimals without the leading zero */
function formatR(r: number | null): string {
  if (r === null) return '–';
  return r.toFixed(2).replace(/^(-?)0\./, '$1.');
}

function describe(a: string, b: string): string {
  const cell = cellOf(a, b);
  if (!cell?.n) return t('plots.no_common_hours');
  const behind = [
    ...(cell.studies === undefined ? [] : [t('plots.studies_count', cell.studies)]),
    t('plots.spaces_count', cell.spaces),
    t('plots.paired_hours_count', { count: cell.n.toLocaleString(locale.value) }),
  ].join(' · ');
  // below the minimum sample size the cell stays blank: say why
  if (!cell.enough) return `${t('plots.too_little_data')} · ${behind}`;
  if (cell.r === null) return t('plots.no_common_hours');
  return `r = ${cell.r.toFixed(2)} · ${behind}`;
}

/** "3 studies"; nothing for a pair never measured together */
function studiesOf(a: string, b: string): string {
  const cell = cellOf(a, b);
  return cell?.n && cell.studies !== undefined ? t('plots.studies_count', cell.studies) : '';
}

/** the r within each study of the pair, in one line */
function withinOf(a: string, b: string): string {
  return describeWithin(cellOf(a, b)?.within);
}

/** the cell whose studies the dialog lists */
const listed = ref<{ row: string; col: string; cell: Cell } | null>(null);
const studiesOpen = ref(false);
const listedTitle = computed(() =>
  listed.value ? `${shortParameterName(listed.value.col)} × ${shortParameterName(listed.value.row)}` : '',
);

function onCell(row: string, col: string): void {
  const cell = cellOf(row, col);
  if (!cell) return;
  listed.value = { row, col, cell };
  studiesOpen.value = true;
}

function onPlot(): void {
  if (listed.value) exploreStore.showPair(listed.value.col, listed.value.row);
}

function reload(): void {
  void load(
    selected.value.length >= 2
      ? {
          agg: 'matrix',
          parameters: [...selected.value],
          method: method.value,
          filter: exploreFilter(),
          ...exploreRange(),
        }
      : null,
  );
}

/**
 * The pollutants of the matrix: the base, then the pollutants selected in
 * the filters (R5), among those with records. Past the cap, those of the
 * filters stay. With fewer than two, the pollutants with records fill up to
 * the size of the default set.
 */
function matrixOf(picked: string[]): string[] {
  const offered = coverage.options.value.map((opt) => opt.value);
  const has = new Set(offered);
  const wanted = [...new Set([...picked, ...exploreStore.parameters])].filter((slug) => has.has(slug));
  if (wanted.length < 2) return [...new Set([...wanted, ...offered])].slice(0, DEFAULT_SET.length);
  if (wanted.length <= MAX_PARAMETERS) return wanted;
  const fromFilters = new Set(exploreStore.parameters);
  const filtersFirst = [...wanted.filter((s) => fromFilters.has(s)), ...wanted.filter((s) => !fromFilters.has(s))];
  const kept = new Set(filtersFirst.slice(0, MAX_PARAMETERS));
  return wanted.filter((slug) => kept.has(slug));
}

/** a newer refresh stops the rounds of the one under way */
const beginRefresh = useLatestRun();

/** Pollutants with data, then the matrix, then load: on mount and when the filters are applied. */
async function refresh(): Promise<void> {
  const live = beginRefresh();
  await coverage.refresh();
  if (!live()) return;
  selected.value = matrixOf(base.value);
  reload();
}

function onMethod(value: Method): void {
  method.value = value;
  reload();
}

/**
 * The dialog's pick becomes the base. A pollutant of the filters stays out
 * of the base unless it was in it, so that it leaves the matrix with the
 * filters.
 */
function onPicked(value: string[]): void {
  const fromFilters = new Set(exploreStore.parameters);
  base.value = value.filter((slug) => !fromFilters.has(slug) || base.value.includes(slug));
  selected.value = matrixOf(base.value);
  reload();
}

onMounted(() => void refresh());
onFiltersApplied(() => void refresh());
</script>

<style scoped lang="scss">
.correlation-figure__matrix {
  display: grid;
  gap: 8px;
  font-size: 0.875rem;
  color: $grey-10;
}

.correlation-figure__label {
  align-self: center;
  padding-right: 8px;
  font-size: 0.8125rem;
  text-align: right;
  white-space: nowrap;
}

.correlation-figure__label--x {
  padding: 8px 0 0;
  text-align: center;
}

.correlation-figure__cell {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  min-height: 0;
  padding: 0;
  border: 2px solid transparent;
  background: $figure-track;
  font: inherit;
  font-variant-numeric: tabular-nums;
  color: inherit;
  cursor: pointer;

  &:disabled {
    cursor: default;
  }

  &:not(:disabled):hover {
    border-color: $grey-6;
  }
}

.correlation-figure__studies {
  max-width: 100%;
  overflow: hidden;
  font-size: 0.6875rem;
  line-height: 1.2;
  white-space: nowrap;
  text-overflow: ellipsis;
  opacity: 0.8;
}

.correlation-figure__cell--self {
  background: $figure-muted;
  color: $grey-7;
}

.correlation-figure__cell--strongest {
  border-color: $grey-10;
}
</style>
