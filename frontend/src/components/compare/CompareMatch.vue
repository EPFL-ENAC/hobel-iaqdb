<template>
  <div class="compare-match">
    <p class="compare-match__lead">{{ t('compare.match.lead') }}</p>
    <p class="compare-match__template">
      {{ t('compare.match.too_complicated') }}
      <a href="#" class="text-mine" @click.prevent="emit('template')">{{ t('compare.match.template_link') }}</a>
    </p>

    <div class="compare-match__scroll">
      <table class="compare-match__table">
        <thead>
          <tr>
            <th v-for="(name, i) in header" :key="i" class="compare-match__head">
              <q-select
                dense
                outlined
                options-dense
                emit-value
                map-options
                use-input
                fill-input
                hide-selected
                input-debounce="0"
                :model-value="choiceOf(mapping.roles[i])"
                :options="filtered"
                :aria-label="t('compare.match.column_label', { name })"
                class="compare-match__choice"
                :class="{ 'compare-match__choice--used': mapping.roles[i]?.kind !== 'ignore' }"
                @filter="onFilter"
                @update:model-value="(choice: string) => setChoice(i, choice)"
              />
              <q-select
                v-if="readingOf(i)"
                dense
                borderless
                options-dense
                class="compare-match__unit"
                :model-value="readingOf(i)!.unit"
                :options="unitsOf(readingOf(i)!.parameter)"
                :prefix="t('compare.match.unit_prefix')"
                :aria-label="t('compare.match.unit_label', { name })"
                @update:model-value="(unit: string) => setUnit(i, unit)"
              />
              <div class="compare-match__name">{{ name }}</div>
            </th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="(row, r) in shown" :key="r">
            <td
              v-for="(_, i) in header"
              :key="i"
              :class="{ 'compare-match__cell--ignored': mapping.roles[i]?.kind === 'ignore' }"
            >
              {{ row[i] ?? '' }}
            </td>
          </tr>
        </tbody>
      </table>
    </div>

    <div class="compare-match__questions">
      <q-input
        v-if="!hasRoom"
        v-model="room"
        dense
        outlined
        class="compare-match__room"
        :label="t('compare.match.room')"
        :hint="t('compare.match.room_hint')"
      />
      <div v-if="ambiguousDates" class="compare-match__dates">
        <div class="text-weight-medium">{{ t('compare.match.dates') }}</div>
        <q-option-group v-model="dates" inline :options="dateOptions" color="mine" />
      </div>
    </div>

    <div class="compare-match__preview" aria-live="polite">
      <q-icon name="visibility" class="q-mr-xs" />
      <span v-if="gap" class="text-negative">{{ t(`compare.match.gaps.${gap}`) }}</span>
      <span v-else>{{ t('compare.match.preview', { row: previewAt + 2, text: previewText }) }}</span>
    </div>
  </div>
</template>

<script setup lang="ts">
/**
 * The "Match your columns" step of "Compare my data" (#234): the first rows
 * of the reader's file, a dropdown above each column, and a line that reads
 * one row as the choices say. guess.ts fills in the first choices; for most
 * logger exports the reader only clicks Compare. The file is never edited.
 */
import { shortParameterName } from '@/components/plots/charts';
import { previewRow } from '@/utils/compare/guess';
import { mappingGap, type ColumnRole, type Mapping, type RoleKind } from '@/utils/compare/parse';
import type { DateOrder } from '@/utils/compare/dates';
import type { ParameterUnits } from '@/utils/compare/names';

const props = defineProps<{
  header: string[];
  rows: string[][];
  parameters: ParameterUnits[];
  ambiguousDates: boolean;
}>();
const emit = defineEmits<{ template: [] }>();
const mapping = defineModel<Mapping>({ required: true });

const { t, locale } = useI18n();

/** the rows of the table */
const SHOWN_ROWS = 5;
/** the roles that go to one column at most */
const SINGLE: RoleKind[] = ['time', 'date', 'clock', 'space', 'parameter', 'value', 'unit'];
const ROLE_KINDS: RoleKind[] = ['ignore', 'time', 'date', 'clock', 'space', 'parameter', 'value', 'unit'];

const shown = computed(() => props.rows.slice(0, SHOWN_ROWS));

interface Option {
  label: string;
  value: string;
}
const options = computed<Option[]>(() => [
  ...ROLE_KINDS.map((kind) => ({ value: kind, label: t(`compare.match.roles.${kind}`) })),
  ...props.parameters.map((p) => ({ value: `reading:${p.slug}`, label: `${shortParameterName(p.slug)} · ${p.label}` })),
]);
const filtered = ref<Option[]>([]);

function onFilter(text: string, update: (fn: () => void) => void): void {
  update(() => {
    const needle = text.trim().toLowerCase();
    filtered.value = needle ? options.value.filter((o) => o.label.toLowerCase().includes(needle)) : options.value;
  });
}

function choiceOf(role: ColumnRole | undefined): string {
  if (!role) return 'ignore';
  return role.kind === 'reading' ? `reading:${role.parameter}` : role.kind;
}

function setChoice(column: number, choice: string): void {
  let role: ColumnRole;
  if (choice.startsWith('reading:')) {
    const slug = choice.slice('reading:'.length);
    const parameter = props.parameters.find((p) => p.slug === slug);
    role = { kind: 'reading', parameter: slug, unit: parameter?.unit ?? '' };
  } else role = { kind: choice as Exclude<RoleKind, 'reading'> };
  const roles = mapping.value.roles.map((r, i): ColumnRole => {
    if (i === column) return role;
    // a role of one column leaves the column it was on
    return SINGLE.includes(role.kind) && r.kind === role.kind ? { kind: 'ignore' } : r;
  });
  mapping.value = { ...mapping.value, roles };
}

function readingOf(column: number) {
  const role = mapping.value.roles[column];
  return role?.kind === 'reading' ? role : null;
}

function unitsOf(slug: string): string[] {
  return Object.keys(props.parameters.find((p) => p.slug === slug)?.conversions ?? {});
}

function setUnit(column: number, unit: string): void {
  const roles = mapping.value.roles.map((r, i) => (i === column && r.kind === 'reading' ? { ...r, unit } : r));
  mapping.value = { ...mapping.value, roles };
}

const hasRoom = computed(() => mapping.value.roles.some((r) => r.kind === 'space'));
const room = computed({
  get: () => mapping.value.space,
  set: (space: string) => (mapping.value = { ...mapping.value, space }),
});
const dates = computed({
  get: () => (mapping.value.dates === 'iso' ? 'dmy' : mapping.value.dates),
  set: (order: DateOrder) => (mapping.value = { ...mapping.value, dates: order }),
});

const timeFormat = computed(
  () =>
    new Intl.DateTimeFormat(locale.value, {
      day: 'numeric',
      month: 'long',
      year: 'numeric',
      hour: '2-digit',
      minute: '2-digit',
      timeZone: 'UTC',
    }),
);

/** the first row with a date, so that a first row of units or blanks does not hide the reading */
const previewAt = computed(() => {
  const at = props.rows.findIndex((cells) => previewRow(cells, mapping.value, props.parameters).time !== null);
  return Math.max(0, at);
});

const dateOptions = computed(() =>
  (['dmy', 'mdy'] as const).map((order) => {
    const time = previewRow(
      props.rows[previewAt.value] ?? [],
      { ...mapping.value, dates: order },
      props.parameters,
    ).time;
    return { value: order, label: time === null ? t(`compare.match.orders.${order}`) : timeFormat.value.format(time) };
  }),
);

const gap = computed(() => mappingGap(mapping.value) ?? (hasRoom.value || room.value.trim() ? null : 'room'));

const previewText = computed(() => {
  const row = previewRow(props.rows[previewAt.value] ?? [], mapping.value, props.parameters);
  const parts = [
    row.time === null ? t('compare.match.no_time') : timeFormat.value.format(row.time),
    row.space || '–',
    ...row.readings.map((r) => `${shortParameterName(r.parameter)} ${r.value || '–'} ${r.unit}`.trim()),
  ];
  return parts.join(' · ');
});
</script>

<style scoped lang="scss">
.compare-match__lead {
  margin: 0 0 4px;
}

.compare-match__template {
  margin: 0 0 12px;
  color: $grey-8;
}

.compare-match__scroll {
  overflow-x: auto;
  border: 1px solid $grey-4;
  border-radius: 6px;
}

.compare-match__table {
  border-collapse: collapse;
  font-size: 13px;
  font-variant-numeric: tabular-nums;

  th,
  td {
    padding: 6px 10px;
    text-align: left;
    white-space: nowrap;
    border-bottom: 1px solid $grey-3;
  }
}

.compare-match__head {
  vertical-align: top;
  min-width: 180px;
  font-weight: 400;
  background: $grey-1;
}

.compare-match__choice--used :deep(.q-field__control) {
  background: $figure-mine-tint;
}

.compare-match__unit {
  font-size: 12px;
}

.compare-match__name {
  margin-top: 4px;
  color: $grey-7;
  font-size: 12px;
  font-family: monospace;
}

.compare-match__cell--ignored {
  color: $grey-5;
}

.compare-match__questions {
  display: flex;
  flex-wrap: wrap;
  gap: 16px 32px;
  margin-top: 12px;
}

.compare-match__room {
  min-width: 260px;
}

.compare-match__preview {
  margin-top: 16px;
  padding: 8px 12px;
  border-left: 4px solid $figure-mine;
  background: $figure-mine-tint;
  color: $grey-10;
}
</style>
