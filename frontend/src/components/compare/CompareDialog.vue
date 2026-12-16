<template>
  <q-dialog
    :model-value="compareStore.dialog"
    :maximized="$q.screen.lt.sm"
    @update:model-value="(open) => open || close()"
    @hide="onHide"
  >
    <q-card class="compare-dialog" :style="$q.screen.lt.sm ? '' : 'width: 960px; max-width: 94vw'">
      <q-card-section class="row items-center no-wrap">
        <div class="text-h6">
          {{ step === 'match' ? t('compare.match.title') : t('compare.dialog.title') }}
        </div>
        <q-space />
        <q-btn flat round dense icon="close" :aria-label="t('compare.dialog.cancel')" @click="close" />
      </q-card-section>
      <q-separator />

      <q-card-section class="compare-dialog__body">
        <template v-if="step === 'file'">
          <div class="compare-dialog__template">
            <q-btn
              unelevated
              no-caps
              color="mine"
              icon="download"
              :label="t('compare.dialog.template')"
              @click="downloadTemplate"
            />
            <span class="text-help">{{ t('compare.dialog.template_hint') }}</span>
          </div>

          <label
            class="compare-dialog__drop"
            :class="{ 'compare-dialog__drop--over': over, 'compare-dialog__drop--busy': busy }"
            @dragover.prevent="over = true"
            @dragleave="over = false"
            @drop.prevent="onDrop"
          >
            <input type="file" accept=".csv,.txt,.tsv,text/csv" class="compare-dialog__input" @change="onPick" />
            <q-icon name="upload_file" size="40px" />
            <span class="compare-dialog__drop-title">{{ t('compare.dialog.drop') }}</span>
            <span class="compare-dialog__privacy">
              <q-icon name="lock" size="16px" />
              {{ t('compare.dialog.privacy') }}
            </span>
          </label>

          <q-expansion-item
            dense-toggle
            class="compare-dialog__format"
            :label="t('compare.dialog.format')"
            :caption="t('compare.dialog.format_caption')"
          >
            <div class="q-pa-md"><CompareFormat :parameters="exploreStore.schema?.parameters ?? []" /></div>
          </q-expansion-item>
        </template>

        <CompareMatch
          v-else-if="preview && mapping"
          v-model="mapping"
          :header="preview.header"
          :rows="preview.rows"
          :parameters="parameters"
          :ambiguous-dates="ambiguousDates"
          @template="downloadTemplate"
        />

        <div v-if="reading !== null" class="q-mt-md">
          {{ t('compare.dialog.reading', { share: formatShare(reading) }) }}
          <q-linear-progress :value="reading" class="q-mt-xs" color="mine" />
        </div>
        <div v-if="problem" class="compare-dialog__problem" role="alert">
          <q-icon name="error_outline" size="20px" />
          <div>
            {{ problem }}
            <a href="#" class="text-mine" @click.prevent="downloadTemplate">{{
              t('compare.dialog.problem_template')
            }}</a>
          </div>
        </div>
      </q-card-section>

      <template v-if="step === 'match'">
        <q-separator />
        <q-card-actions align="right">
          <q-btn flat no-caps :label="t('compare.dialog.back')" @click="back" />
          <q-btn
            unelevated
            no-caps
            color="mine"
            :label="t('compare.dialog.compare')"
            :disable="!ready || busy"
            @click="read"
          />
        </q-card-actions>
      </template>
    </q-card>
  </q-dialog>
</template>

<script setup lang="ts">
/**
 * "Compare my data" (#234): the reader drops a CSV file. A file in the
 * template layout reads at once; any other file opens the "Match your
 * columns" step, then reads. The browser reads the file, in a Web Worker;
 * nothing is sent. The result goes to the compare store, which keeps it in
 * memory, and the dialog closes.
 */
import { useQuasar } from 'quasar';
import CompareFormat from '@/components/compare/CompareFormat.vue';
import CompareMatch from '@/components/compare/CompareMatch.vue';
import { downloadTemplate } from '@/components/compare/downloadTemplate';
import { shortParameterName } from '@/components/plots/charts';
import { useChartFormat } from '@/composables/useChartFormat';
import { guessMapping } from '@/utils/compare/guess';
import { mappingGap, parameterUnits, type FileProblem, type Mapping } from '@/utils/compare/parse';
import { previewFile, type FilePreview } from '@/utils/compare/preview';
import type { ReadMessage, ReadRequest } from '@/utils/compare/compare.worker';

/** the largest file the dialog reads */
const MAX_BYTES = 500 * 1024 * 1024;
/** the pollutants of one file */
const MAX_POLLUTANTS = 10;

const { t } = useI18n();
const $q = useQuasar();
const { formatShare } = useChartFormat();
const compareStore = useCompareStore();
const exploreStore = useExploreStore();

const step = ref<'file' | 'match'>('file');
const file = shallowRef<File | null>(null);
const preview = shallowRef<FilePreview | null>(null);
const mapping = ref<Mapping | null>(null);
const ambiguousDates = ref(false);
/** a file is dragged over the drop zone */
const over = ref(false);
/** the share of the file read, while the worker reads it */
const reading = ref<number | null>(null);
const problem = ref('');
let worker: Worker | null = null;

const busy = computed(() => reading.value !== null);
const parameters = computed(() => parameterUnits(exploreStore.schema?.parameters ?? []));
const ready = computed(() => {
  const m = mapping.value;
  return !!m && !mappingGap(m) && (m.roles.some((r) => r.kind === 'space') || !!m.space.trim());
});

watch(
  () => compareStore.dialog,
  (open) => {
    if (!open) return;
    void exploreStore.loadSchema();
    reset();
    const dropped = compareStore.dropped;
    compareStore.dropped = null;
    if (dropped) void onFile(dropped);
  },
);

function reset(): void {
  stopWorker();
  step.value = 'file';
  file.value = null;
  preview.value = null;
  mapping.value = null;
  problem.value = '';
}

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
        parameter: shortParameterName(found.parameter),
        units: found.units.join(', '),
      });
    case 'too_many':
      return t('compare.problems.too_many', { max: found.max });
  }
}

function onPick(event: Event): void {
  const input = event.target as HTMLInputElement;
  const picked = input.files?.[0];
  // the same file twice is a change too
  input.value = '';
  if (picked) void onFile(picked);
}

function onDrop(event: DragEvent): void {
  over.value = false;
  const dropped = event.dataTransfer?.files[0];
  if (dropped) void onFile(dropped);
}

/** A file: read at once in the template layout, else guess its columns and show them. */
async function onFile(picked: File): Promise<void> {
  problem.value = '';
  if (picked.size > MAX_BYTES) {
    problem.value = t('compare.dialog.too_large', { size: formatBytes(picked.size), max: formatBytes(MAX_BYTES) });
    return;
  }
  await exploreStore.loadSchema();
  let first: FilePreview;
  try {
    first = await previewFile(picked);
  } catch (error) {
    problem.value = t('compare.dialog.read_error', { message: String(error) });
    return;
  }
  if (!first.header.length || !first.rows.length) {
    problem.value = t('compare.dialog.empty');
    return;
  }
  file.value = picked;
  preview.value = first;
  const guess = guessMapping(first.header, first.rows, parameters.value, picked.name);
  // a new file with the header of the last one: the last column roles are the
  // guess. The room comes from the new file name, and the day order from the
  // new dates: the last order only preselects the answer when they are ambiguous.
  const last = compareStore.lastMapping;
  const same = last && last.header.join('\u0000') === first.header.join('\u0000');
  const lastOrder = same && last.mapping.dates !== 'iso' ? last.mapping.dates : null;
  mapping.value = same
    ? {
        ...guess.mapping,
        roles: last.mapping.roles.map((role) => ({ ...role })),
        dates: guess.ambiguousDates && lastOrder ? lastOrder : guess.mapping.dates,
      }
    : guess.mapping;
  ambiguousDates.value = guess.ambiguousDates;
  if (guess.template || (same && !guess.ambiguousDates && !mappingGap(mapping.value))) read();
  else step.value = 'match';
}

/** The whole file, in the worker: the hourly sums and the bins of each space and pollutant. */
function read(): void {
  const picked = file.value;
  const chosen = mapping.value;
  if (!picked || !chosen || !preview.value) return;
  problem.value = '';
  reading.value = 0;
  worker?.terminate();
  worker = new Worker(new URL('../../utils/compare/compare.worker.ts', import.meta.url), { type: 'module' });
  const size = picked.size || 1;
  const header = preview.value.header;
  worker.onmessage = (event: MessageEvent<ReadMessage>) => {
    const message = event.data;
    if (message.kind === 'progress') {
      reading.value = Math.min(1, message.bytes / size);
      return;
    }
    stopWorker();
    if (message.kind === 'problem') problem.value = problemText(message.problem);
    else if (message.kind === 'error') problem.value = t('compare.dialog.read_error', { message: message.message });
    else if (!message.series.some((s) => s.bins.loaded > 0))
      problem.value = t(step.value === 'match' ? 'compare.dialog.nothing_matched' : 'compare.dialog.nothing_loaded');
    else {
      compareStore.set({ file: picked, series: message.series, header, mapping: chosen });
      close();
    }
  };
  worker.onerror = (event) => {
    stopWorker();
    problem.value = t('compare.dialog.read_error', { message: event.message });
  };
  // plain objects: postMessage cannot copy the reactive mapping
  const request: ReadRequest = {
    file: picked,
    parameters: parameters.value,
    maxParameters: MAX_POLLUTANTS,
    mapping: JSON.parse(JSON.stringify(chosen)) as Mapping,
  };
  worker.postMessage(request);
}

function stopWorker(): void {
  worker?.terminate();
  worker = null;
  reading.value = null;
}

function back(): void {
  reset();
}

function close(): void {
  compareStore.dialog = false;
}

/** closed by Escape or a click outside too: stop reading and drop the draft */
function onHide(): void {
  close();
  reset();
}

onBeforeUnmount(stopWorker);
</script>

<style scoped lang="scss">
.compare-dialog__body {
  max-height: 72vh;
  overflow-y: auto;
}

.compare-dialog__template {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px 16px;
  margin-bottom: 16px;
}

.compare-dialog__drop {
  position: relative;
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 8px;
  padding: 36px 16px;
  border: 2px dashed $figure-mine;
  border-radius: 8px;
  color: $figure-mine;
  text-align: center;
  cursor: pointer;
  transition: background 0.15s;

  &:hover,
  &--over {
    background: $figure-mine-tint;
  }

  &--busy {
    pointer-events: none;
    opacity: 0.6;
  }
}

.compare-dialog__input {
  position: absolute;
  inset: 0;
  opacity: 0;
  cursor: pointer;
}

.compare-dialog__drop-title {
  font-size: 1.125rem;
  font-weight: 500;
}

.compare-dialog__privacy {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  color: $grey-8;
  font-size: 13px;
}

.compare-dialog__format {
  margin-top: 16px;
  border: 1px solid $grey-4;
  border-radius: 4px;
}

.compare-dialog__problem {
  display: flex;
  gap: 8px;
  margin-top: 16px;
  padding: 10px 12px;
  border-radius: 6px;
  background: #fdecea;
  color: $negative;
}
</style>
