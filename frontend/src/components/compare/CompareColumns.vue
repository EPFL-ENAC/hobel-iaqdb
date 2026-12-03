<template>
  <div class="compare-columns">
    <p class="text-help q-mb-sm">{{ t('compare.dialog.columns_lead') }}</p>
    <q-select
      v-if="hasTimestamp"
      class="compare-columns__format q-mb-md"
      dense
      outlined
      emit-value
      map-options
      :label="t('compare.dialog.format')"
      :model-value="format"
      :options="formatOptions"
      @update:model-value="(value) => emit('update:format', value)"
    />
    <div class="compare-columns__table" role="table">
      <div class="compare-columns__row compare-columns__row--head" role="row">
        <span role="columnheader">{{ t('compare.dialog.column') }}</span>
        <span role="columnheader">{{ t('compare.dialog.role') }}</span>
        <span role="columnheader">{{ t('compare.dialog.pollutant') }}</span>
        <span role="columnheader">{{ t('compare.dialog.unit') }}</span>
        <span role="columnheader">{{ t('compare.dialog.space') }}</span>
        <span role="columnheader">{{ t('compare.dialog.preview') }}</span>
      </div>
      <div v-for="(choice, i) in modelValue" :key="choice.column" class="compare-columns__row" role="row">
        <span class="compare-columns__name" role="cell">{{ choice.column }}</span>
        <q-select
          dense
          outlined
          emit-value
          map-options
          role="cell"
          :aria-label="t('compare.dialog.role')"
          :model-value="choice.role"
          :options="roleOptions"
          @update:model-value="(role) => setRole(i, role)"
        />
        <template v-if="choice.role === 'pollutant'">
          <q-select
            dense
            outlined
            emit-value
            map-options
            use-input
            input-debounce="0"
            role="cell"
            :aria-label="t('compare.dialog.pollutant')"
            :model-value="choice.parameter"
            :options="filteredParameters"
            @filter="filterParameters"
            @update:model-value="(slug) => setParameter(i, slug)"
          />
          <q-select
            dense
            outlined
            role="cell"
            :aria-label="t('compare.dialog.unit')"
            :model-value="choice.unit"
            :options="unitsOf(choice.parameter)"
            @update:model-value="(unit) => update(i, { unit })"
          />
          <q-input
            dense
            outlined
            role="cell"
            :aria-label="t('compare.dialog.space')"
            :model-value="choice.space"
            @update:model-value="(space) => update(i, { space: String(space ?? '') })"
          />
          <span class="compare-columns__preview" role="cell">{{ preview(choice) }}</span>
        </template>
        <template v-else-if="choice.role === 'timestamp'">
          <span class="compare-columns__preview compare-columns__preview--wide" role="cell">{{
            timestampPreview(choice.column)
          }}</span>
        </template>
      </div>
    </div>
  </div>
</template>

<script lang="ts">
import type { TimestampFormat } from '@/utils/compare/parse';

export type ColumnRole = 'timestamp' | 'pollutant' | 'ignore';

/** One column of the reader's file and what the reader makes of it. */
export interface ColumnChoice {
  column: string;
  role: ColumnRole;
  parameter: string | null;
  unit: string;
  space: string;
}

export type { TimestampFormat };
</script>

<script setup lang="ts">
/**
 * The columns step of "Compare my data" (#234): one row per column of the
 * reader's file, with its role, its pollutant, its unit and the name of its
 * space. The last cell shows the first values after the conversion, so that
 * the reader can see a wrong unit.
 */
import { TIMESTAMP_FORMATS, parseTime, parseValue } from '@/utils/compare/parse';
import { useChartFormat } from '@/composables/useChartFormat';
import type { ExploreParameter } from '@/models';

interface Props {
  modelValue: ColumnChoice[];
  format: TimestampFormat | null;
  /** the first rows of the file */
  samples: Record<string, string>[];
  parameters: ExploreParameter[];
}

const props = defineProps<Props>();
const emit = defineEmits<{
  'update:modelValue': [value: ColumnChoice[]];
  'update:format': [value: TimestampFormat];
}>();
const { t } = useI18n();
const { formatValue } = useChartFormat();

/** the values a preview shows */
const PREVIEW = 5;

const hasTimestamp = computed(() => props.modelValue.some((c) => c.role === 'timestamp'));
const roleOptions = computed(() =>
  (['timestamp', 'pollutant', 'ignore'] as const).map((value) => ({
    value,
    label: t(`compare.dialog.roles.${value}`),
  })),
);
const formatOptions = computed(() =>
  TIMESTAMP_FORMATS.map((value) => ({ value, label: t(`compare.dialog.formats.${value}`) })),
);

const parameterOptions = computed(() =>
  props.parameters.map((p) => ({ value: p.slug, label: p.unit ? `${p.label} (${p.unit})` : p.label })),
);
const filteredParameters = ref(parameterOptions.value);
function filterParameters(text: string, done: (update: () => void) => void): void {
  done(() => {
    const needle = text.toLowerCase();
    filteredParameters.value = parameterOptions.value.filter((o) => o.label.toLowerCase().includes(needle));
  });
}

function parameterOf(slug: string | null): ExploreParameter | undefined {
  return props.parameters.find((p) => p.slug === slug);
}

function unitsOf(slug: string | null): string[] {
  return Object.keys(parameterOf(slug)?.conversions ?? {});
}

function update(i: number, change: Partial<ColumnChoice>): void {
  const next = props.modelValue.map((choice, j) => (j === i ? { ...choice, ...change } : choice));
  emit('update:modelValue', next);
}

/** One timestamp column at most: the role moves from the former one, which turns to ignore. */
function setRole(i: number, role: ColumnRole): void {
  const next = props.modelValue.map((choice, j) => {
    if (j === i) return { ...choice, role };
    return role === 'timestamp' && choice.role === 'timestamp' ? { ...choice, role: 'ignore' as const } : choice;
  });
  emit('update:modelValue', next);
}

/** another pollutant: its canonical unit */
function setParameter(i: number, slug: string): void {
  update(i, { parameter: slug, unit: parameterOf(slug)?.unit ?? '' });
}

/** "412.5, 415, NA, …": the first values, converted to the canonical unit */
function preview(choice: ColumnChoice): string {
  const conversion = parameterOf(choice.parameter)?.conversions[choice.unit];
  if (!conversion) return '';
  return props.samples
    .slice(0, PREVIEW)
    .map((row) => {
      const cell = parseValue(row[choice.column] ?? '');
      if (cell.kind !== 'value') return (row[choice.column] ?? '').trim() || '–';
      return formatValue(cell.value * conversion.factor + conversion.offset);
    })
    .join(', ');
}

/** the first times as read with the format, or the raw text of a cell that does not read */
function timestampPreview(column: string): string {
  return props.samples
    .slice(0, 3)
    .map((row) => {
      const text = row[column] ?? '';
      const time = props.format ? parseTime(text, props.format) : null;
      return time === null ? `${text.trim()} ✗` : new Date(time).toISOString().slice(0, 16).replace('T', ' ');
    })
    .join(', ');
}
</script>

<style scoped lang="scss">
.compare-columns__format {
  max-width: 320px;
}

.compare-columns__table {
  display: grid;
  gap: 6px;
  overflow-x: auto;
}

.compare-columns__row {
  display: grid;
  grid-template-columns: minmax(120px, 1.2fr) 130px minmax(160px, 1.4fr) 100px minmax(110px, 1fr) minmax(140px, 1.4fr);
  gap: 8px;
  align-items: center;
  min-width: 860px;
}

.compare-columns__row--head {
  color: $grey-8;
  font-size: 12px;
}

.compare-columns__name {
  overflow-wrap: anywhere;
  font-weight: 500;
}

.compare-columns__preview {
  color: $grey-8;
  font-size: 12px;
  font-variant-numeric: tabular-nums;
}

.compare-columns__preview--wide {
  grid-column: span 4;
}
</style>
