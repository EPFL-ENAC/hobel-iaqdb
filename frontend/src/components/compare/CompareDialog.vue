<template>
  <q-dialog
    :model-value="compareStore.dialog"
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
          <q-file
            outlined
            dense
            accept=".csv,.txt,text/csv"
            :label="t('compare.dialog.pick')"
            :model-value="file"
            :disable="reading !== null"
            @update:model-value="onFile"
          >
            <template #prepend><q-icon name="upload_file" /></template>
          </q-file>
          <q-separator class="q-my-md" />
          <CompareFormat :parameters="parameters" />
        </template>

        <template v-else>
          <p class="text-help">{{ t('compare.dialog.summary_lead') }}</p>
          <div class="compare-dialog__bins" role="table">
            <div class="compare-dialog__bin compare-dialog__bin--head" role="row">
              <span role="columnheader">{{ t('compare.dialog.space') }}</span>
              <span role="columnheader">{{ t('compare.dialog.pollutant') }}</span>
              <span v-for="bin in BINS" :key="bin" role="columnheader">{{ t(`compare.dialog.${bin}`) }}</span>
            </div>
            <div v-for="s in read" :key="s.key" class="compare-dialog__bin" role="row">
              <span role="cell">{{ s.space }}</span>
              <span role="cell">{{ shortParameterName(s.parameter) }}</span>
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
        <div v-if="problem" class="text-negative q-mt-md" role="alert">{{ problem }}</div>
      </q-card-section>

      <q-separator />
      <q-card-actions align="right">
        <q-btn flat no-caps :label="t('compare.dialog.cancel')" @click="close" />
        <q-btn v-if="step !== 'file'" flat no-caps :label="t('compare.dialog.back')" @click="back" />
        <q-btn
          v-if="step === 'summary'"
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
 * "Compare my data" (#234): the reader picks a CSV file in the one layout
 * that CompareFormat shows, then sees what loaded. The browser reads the
 * file, in a Web Worker; nothing is sent. The result goes to the compare
 * store, which keeps it in memory.
 */
import { useQuasar } from 'quasar';
import CompareFormat from '@/components/compare/CompareFormat.vue';
import { shortParameterName } from '@/components/plots/charts';
import { useChartFormat } from '@/composables/useChartFormat';
import { parameterUnits, type Bin, type FileProblem, type Hemisphere, type SeriesData } from '@/utils/compare/parse';
import type { ReadMessage, ReadRequest } from '@/utils/compare/compare.worker';

const STEPS = ['file', 'summary'] as const;
type Step = (typeof STEPS)[number];
const BINS: Bin[] = ['loaded', 'missing', 'unparseable_value', 'unparseable_timestamp'];
/** the largest file the dialog reads */
const MAX_BYTES = 500 * 1024 * 1024;
/** the pollutants of one file: the rank card asks for them in one request */
const MAX_POLLUTANTS = 10;

const { t } = useI18n();
const $q = useQuasar();
const { formatCount, formatShare } = useChartFormat();
const compareStore = useCompareStore();
const exploreStore = useExploreStore();

const step = ref<Step>('file');
const file = shallowRef<File | null>(null);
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

watch(
  () => compareStore.dialog,
  (open) => {
    if (!open) return;
    void exploreStore.loadSchema();
    problem.value = '';
    step.value = 'file';
    file.value = null;
    hemisphere.value = compareStore.hemisphere;
  },
);

function formatBytes(bytes: number): string {
  return `${Math.round(bytes / 1024 / 1024)} MB`;
}

function problemText(found: FileProblem): string {
  switch (found.code) {
    case 'columns':
      return t('compare.problems.columns', { columns: found.missing.join(', ') });
    case 'space':
      return t('compare.problems.space', { row: found.row });
    case 'parameter':
      return t('compare.problems.parameter', { row: found.row, value: found.value });
    case 'unit':
      return t('compare.problems.unit', {
        row: found.row,
        value: found.value,
        parameter: found.parameter,
        units: found.units.join(', '),
      });
    case 'too_many':
      return t('compare.problems.too_many', { max: found.max });
  }
}

/** The whole file, in the worker: the hourly sums and the bins of each space and pollutant. */
async function onFile(picked: File | null): Promise<void> {
  problem.value = '';
  file.value = picked;
  if (!picked) return;
  if (picked.size > MAX_BYTES) {
    problem.value = t('compare.dialog.too_large', { size: formatBytes(picked.size), max: formatBytes(MAX_BYTES) });
    return;
  }
  await exploreStore.loadSchema();
  reading.value = 0;
  worker?.terminate();
  worker = new Worker(new URL('../../utils/compare/compare.worker.ts', import.meta.url), { type: 'module' });
  const size = picked.size || 1;
  worker.onmessage = (event: MessageEvent<ReadMessage>) => {
    const message = event.data;
    if (message.kind === 'progress') {
      reading.value = Math.min(1, message.bytes / size);
      return;
    }
    stopWorker();
    if (message.kind === 'problem') problem.value = problemText(message.problem);
    else if (message.kind === 'error') problem.value = t('compare.dialog.read_error', { message: message.message });
    else if (!message.series.length) problem.value = t('compare.dialog.empty');
    else {
      read.value = message.series;
      step.value = 'summary';
      problem.value = loadedAny.value ? '' : t('compare.dialog.nothing_loaded');
    }
  };
  worker.onerror = (event) => {
    stopWorker();
    problem.value = t('compare.dialog.read_error', { message: event.message });
  };
  const request: ReadRequest = {
    file: picked,
    parameters: parameterUnits(parameters.value),
    maxParameters: MAX_POLLUTANTS,
  };
  worker.postMessage(request);
}

function stopWorker(): void {
  worker?.terminate();
  worker = null;
  reading.value = null;
}

const loadedAny = computed(() => read.value.some((s) => s.bins.loaded > 0));

function compare(): void {
  if (!file.value || !loadedAny.value) return;
  compareStore.set({ file: file.value, series: read.value, hemisphere: hemisphere.value });
  close();
}

function back(): void {
  stopWorker();
  problem.value = '';
  file.value = null;
  step.value = 'file';
}

function close(): void {
  compareStore.dialog = false;
}

/** closed by Escape or a click outside too: stop reading and drop the draft */
function onHide(): void {
  stopWorker();
  close();
  read.value = [];
}

onBeforeUnmount(stopWorker);
</script>

<style scoped lang="scss">
/* the violet of the reader's data, for every primary control of the dialog */
.compare-dialog {
  --q-primary: #{$figure-mine};
}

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
  grid-template-columns: minmax(120px, 1.5fr) minmax(100px, 1fr) repeat(4, minmax(70px, 1fr));
  gap: 8px;
  font-variant-numeric: tabular-nums;
}

.compare-dialog__bin--head {
  color: $grey-8;
  font-size: 12px;
}
</style>
