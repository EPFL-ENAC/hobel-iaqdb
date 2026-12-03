<template>
  <q-dialog
    :model-value="!!compareStore.dialog"
    :maximized="$q.screen.lt.sm"
    @update:model-value="(open) => open || close()"
    @hide="onHide"
  >
    <q-card class="compare-dialog" :style="$q.screen.lt.sm ? '' : 'width: 960px; max-width: 94vw'">
      <q-card-section class="row items-center no-wrap">
        <div class="text-h6">{{ t('compare.dialog.title') }}</div>
        <q-space />
        <span class="compare-dialog__steps">
          <span
            v-for="name in STEPS"
            :key="name"
            class="compare-dialog__step"
            :class="{ 'compare-dialog__step--current': name === step }"
            >{{ t(`compare.dialog.steps.${name}`) }}</span
          >
        </span>
      </q-card-section>
      <q-separator />

      <q-card-section class="compare-dialog__body">
        <q-banner dense rounded class="compare-dialog__privacy q-mb-md">
          <template #avatar><q-icon name="lock" /></template>
          {{ t('compare.dialog.privacy') }}
        </q-banner>

        <template v-if="step === 'file'">
          <p class="text-help">{{ t('compare.dialog.file_lead') }}</p>
          <q-file
            outlined
            dense
            accept=".csv,.txt,text/csv"
            :label="t('compare.dialog.pick')"
            :model-value="file"
            @update:model-value="onFile"
          >
            <template #prepend><q-icon name="upload_file" /></template>
          </q-file>
        </template>

        <CompareColumns
          v-else-if="step === 'columns'"
          v-model="choices"
          v-model:format="format"
          :samples="samples"
          :parameters="parameters"
        />

        <template v-else>
          <p class="text-help">{{ t('compare.dialog.summary_lead') }}</p>
          <div class="compare-dialog__bins" role="table">
            <div class="compare-dialog__bin compare-dialog__bin--head" role="row">
              <span role="columnheader">{{ t('compare.dialog.column') }}</span>
              <span v-for="bin in BINS" :key="bin" role="columnheader">{{ t(`compare.dialog.${bin}`) }}</span>
            </div>
            <div v-for="s in read" :key="s.column" class="compare-dialog__bin" role="row">
              <span role="cell">{{ s.column }}</span>
              <span v-for="bin in BINS" :key="bin" role="cell">{{ formatCount(s.bins[bin]) }}</span>
            </div>
          </div>
          <div class="q-mt-md">
            <div class="text-weight-medium">{{ t('compare.dialog.hemisphere') }}</div>
            <q-option-group v-model="hemisphere" inline :options="hemisphereOptions" />
            <div class="text-help">{{ t('compare.dialog.hemisphere_hint') }}</div>
          </div>
        </template>

        <div v-if="reading !== null" class="q-mt-md">
          {{ t('compare.dialog.reading', { share: formatShare(reading) }) }}
          <q-linear-progress :value="reading" class="q-mt-xs" color="primary" />
        </div>
        <div v-if="shownProblem" class="text-negative q-mt-md">{{ shownProblem }}</div>
      </q-card-section>

      <q-separator />
      <q-card-actions align="right">
        <q-btn flat no-caps :label="t('compare.dialog.cancel')" @click="close" />
        <q-btn v-if="step !== 'file'" flat no-caps :label="t('compare.dialog.back')" @click="back" />
        <q-btn
          v-if="step === 'columns'"
          unelevated
          no-caps
          color="primary"
          :label="t('compare.dialog.next')"
          :disable="!!columnsProblem || reading !== null"
          @click="readFile"
        />
        <q-btn
          v-else-if="step === 'summary'"
          unelevated
          no-caps
          color="primary"
          :label="t('compare.dialog.compare')"
          :disable="!loadedAny"
          @click="compare"
        />
      </q-card-actions>
    </q-card>
  </q-dialog>
</template>

<script setup lang="ts">
/**
 * "Compare my data" (#234): the reader picks a CSV file, maps its columns,
 * then sees what loaded. The browser reads the file, in a Web Worker for the
 * whole file; nothing is sent. The result goes to the compare store, which
 * keeps it in memory.
 */
import Papa from 'papaparse';
import { useQuasar } from 'quasar';
import CompareColumns, { type ColumnChoice } from '@/components/compare/CompareColumns.vue';
import { useChartFormat } from '@/composables/useChartFormat';
import {
  guessFormat,
  guessParameter,
  guessUnit,
  parseTime,
  type Bin,
  type FileMapping,
  type Hemisphere,
  type SeriesData,
  type TimestampFormat,
} from '@/utils/compare/parse';
import type { ReadMessage, ReadRequest } from '@/utils/compare/compare.worker';

const STEPS = ['file', 'columns', 'summary'] as const;
type Step = (typeof STEPS)[number];
const BINS: Bin[] = ['loaded', 'missing', 'unparseable_value', 'unparseable_timestamp'];
/** the largest file the dialog reads */
const MAX_BYTES = 500 * 1024 * 1024;
/** the rows read to guess the columns and to preview them */
const SAMPLE_ROWS = 100;
/** the pollutants of one file: the rank card asks for them in one request */
const MAX_POLLUTANTS = 10;

const { t } = useI18n();
const $q = useQuasar();
const { formatCount, formatShare } = useChartFormat();
const compareStore = useCompareStore();
const exploreStore = useExploreStore();

const step = ref<Step>('file');
const file = shallowRef<File | null>(null);
const samples = shallowRef<Record<string, string>[]>([]);
const choices = ref<ColumnChoice[]>([]);
const format = ref<TimestampFormat | null>(null);
const hemisphere = ref<Hemisphere>('north');
const read = shallowRef<SeriesData[]>([]);
/** the share of the file read, while the worker reads it */
const reading = ref<number | null>(null);
const problem = ref('');
let worker: Worker | null = null;

const parameters = computed(() => exploreStore.schema?.parameters ?? []);
const hemisphereOptions = computed(() =>
  (['north', 'south'] as const).map((value) => ({ value, label: t(`compare.dialog.hemispheres.${value}`) })),
);

// the dialog opens on the file, or on the columns of the file in the store
watch(
  () => compareStore.dialog,
  (open) => {
    if (!open) return;
    void exploreStore.loadSchema();
    problem.value = '';
    if (open === 'columns' && compareStore.file && compareStore.mapping) {
      hemisphere.value = compareStore.hemisphere;
      void sample(compareStore.file, compareStore.mapping);
    } else {
      step.value = 'file';
      file.value = null;
    }
  },
);

async function onFile(picked: File | null): Promise<void> {
  problem.value = '';
  if (!picked) return;
  if (picked.size > MAX_BYTES) {
    problem.value = t('compare.dialog.too_large', { size: formatBytes(picked.size), max: formatBytes(MAX_BYTES) });
    return;
  }
  await sample(picked, null);
}

function formatBytes(bytes: number): string {
  return `${Math.round(bytes / 1024 / 1024)} MB`;
}

/** The first rows of the file, then the columns step: from a former mapping, or guessed. */
async function sample(picked: File, mapping: FileMapping | null): Promise<void> {
  await exploreStore.loadSchema();
  const result = await new Promise<Papa.ParseResult<Record<string, string>>>((resolve, reject) =>
    Papa.parse<Record<string, string>>(picked, {
      header: true,
      preview: SAMPLE_ROWS,
      skipEmptyLines: 'greedy',
      complete: resolve,
      error: reject,
    }),
  ).catch((error: Error) => {
    problem.value = t('compare.dialog.read_error', { message: error.message });
    return null;
  });
  if (!result) return;
  const fields = (result.meta.fields ?? []).filter((name) => name.trim() !== '');
  if (fields.length < 2) {
    problem.value = t('compare.dialog.not_csv');
    return;
  }
  file.value = picked;
  samples.value = result.data;
  if (mapping) {
    format.value = mapping.timestamp.format;
    choices.value = fields.map((column) => choiceFrom(column, mapping));
  } else guess(fields);
  step.value = 'columns';
}

function columnSamples(column: string): string[] {
  return samples.value.map((row) => row[column] ?? '');
}

/** The first column that reads as a time is the timestamp; a column named after a pollutant maps to it. */
function guess(fields: string[]): void {
  let timestamp: string | null = null;
  format.value = null;
  for (const column of fields) {
    const found = guessFormat(columnSamples(column));
    if (found) {
      timestamp = column;
      format.value = found;
      break;
    }
  }
  choices.value = fields.map((column) => {
    if (column === timestamp) return { column, role: 'timestamp', parameter: null, unit: '', space: column };
    const parameter = guessParameter(column, parameters.value);
    return parameter
      ? { column, role: 'pollutant', parameter: parameter.slug, unit: guessUnit(column, parameter), space: column }
      : { column, role: 'ignore', parameter: null, unit: '', space: column };
  });
}

function choiceFrom(column: string, mapping: FileMapping): ColumnChoice {
  if (column === mapping.timestamp.column)
    return { column, role: 'timestamp', parameter: null, unit: '', space: column };
  const series = mapping.series.find((s) => s.column === column);
  return series
    ? { column, role: 'pollutant', parameter: series.parameter, unit: series.unit, space: series.space }
    : { column, role: 'ignore', parameter: null, unit: '', space: column };
}

const pollutantChoices = computed(() => choices.value.filter((c) => c.role === 'pollutant' && c.parameter));

/** what keeps the reader on the columns step, or '' */
const columnsProblem = computed(() => {
  const timestamp = choices.value.find((c) => c.role === 'timestamp');
  if (!timestamp || !format.value) return t('compare.dialog.no_timestamp');
  const filled = columnSamples(timestamp.column).filter((s) => s.trim() !== '');
  if (!filled.some((s) => parseTime(s, format.value!) !== null))
    return t('compare.dialog.bad_format', {
      column: timestamp.column,
      format: t(`compare.dialog.formats.${format.value}`),
    });
  if (!pollutantChoices.value.length) return t('compare.dialog.no_pollutant');
  if (new Set(pollutantChoices.value.map((c) => c.parameter)).size > MAX_POLLUTANTS)
    return t('compare.dialog.too_many', { max: MAX_POLLUTANTS });
  return '';
});
/** on the columns step, what keeps the reader there comes after a read error */
const shownProblem = computed(() => problem.value || (step.value === 'columns' ? columnsProblem.value : ''));

function mappingOf(): FileMapping {
  const timestamp = choices.value.find((c) => c.role === 'timestamp')!;
  return {
    timestamp: { column: timestamp.column, format: format.value! },
    series: pollutantChoices.value.map((c) => {
      const conversion = parameters.value.find((p) => p.slug === c.parameter)!.conversions[c.unit]!;
      return {
        column: c.column,
        parameter: c.parameter!,
        unit: c.unit,
        space: c.space.trim() || c.column,
        factor: conversion.factor,
        offset: conversion.offset,
      };
    }),
  };
}

let mapping: FileMapping | null = null;

/** The whole file, in the worker: the hourly sums and the bins of each mapped column. */
function readFile(): void {
  if (!file.value || columnsProblem.value) return;
  mapping = mappingOf();
  problem.value = '';
  reading.value = 0;
  worker?.terminate();
  worker = new Worker(new URL('../../utils/compare/compare.worker.ts', import.meta.url), { type: 'module' });
  const size = file.value.size || 1;
  worker.onmessage = (event: MessageEvent<ReadMessage>) => {
    const message = event.data;
    if (message.kind === 'progress') reading.value = Math.min(1, message.bytes / size);
    else {
      stopWorker();
      if (message.kind === 'error') problem.value = t('compare.dialog.read_error', { message: message.message });
      else {
        read.value = message.series;
        step.value = 'summary';
        problem.value = loadedAny.value ? '' : t('compare.dialog.nothing_loaded');
      }
    }
  };
  worker.onerror = (event) => {
    stopWorker();
    problem.value = t('compare.dialog.read_error', { message: event.message });
  };
  const request: ReadRequest = { file: file.value, mapping };
  worker.postMessage(request);
}

function stopWorker(): void {
  worker?.terminate();
  worker = null;
  reading.value = null;
}

const loadedAny = computed(() => read.value.some((s) => s.bins.loaded > 0));

function compare(): void {
  if (!file.value || !mapping || !loadedAny.value) return;
  compareStore.set({ file: file.value, mapping, series: read.value, hemisphere: hemisphere.value });
  close();
}

function back(): void {
  stopWorker();
  problem.value = '';
  step.value = step.value === 'summary' ? 'columns' : 'file';
}

function close(): void {
  compareStore.dialog = null;
}

/** closed by Escape or a click outside too: stop reading and drop the draft */
function onHide(): void {
  stopWorker();
  close();
  samples.value = [];
  read.value = [];
  mapping = null;
}

onBeforeUnmount(stopWorker);
</script>

<style scoped lang="scss">
.compare-dialog__steps {
  display: flex;
  gap: 12px;
  color: $grey-7;
  font-size: 13px;
}

.compare-dialog__step--current {
  color: $grey-10;
  font-weight: 600;
}

.compare-dialog__privacy {
  background: $figure-mine-tint;
  color: $grey-10;
}

.compare-dialog__body {
  max-height: 70vh;
  overflow-y: auto;
}

.compare-dialog__bins {
  display: grid;
  gap: 4px;
}

.compare-dialog__bin {
  display: grid;
  grid-template-columns: minmax(160px, 2fr) repeat(4, minmax(80px, 1fr));
  gap: 8px;
  font-variant-numeric: tabular-nums;
}

.compare-dialog__bin--head {
  color: $grey-8;
  font-size: 12px;
}
</style>
