<template>
  <!-- width 0 and min-width 100%: the panel takes the width of the row, but never widens the table around it -->
  <div class="item-detail">
    <p v-if="text" class="item-detail__text">{{ text }}</p>

    <dl v-if="shownFields.length" class="item-detail__fields">
      <div v-for="field in shownFields" :key="field.label">
        <dt class="item-detail__label">{{ field.label }}</dt>
        <dd class="item-detail__value">{{ field.value }}</dd>
      </div>
    </dl>

    <template v-if="rows.length">
      <div class="item-detail__title">{{ title }} ({{ rows.length }})</div>

      <!-- one card per record: the first column names the card, the other columns that have a value follow -->
      <div v-if="layout === 'cards'" class="item-detail__cards">
        <div v-for="(row, index) in rows" :key="index" class="item-detail__card">
          <div class="item-detail__card-title">{{ cardTitle(row) }}</div>
          <dl class="item-detail__card-fields">
            <template v-for="field in cardFields(row)" :key="field.label">
              <dt class="item-detail__label">{{ field.label }}</dt>
              <dd class="item-detail__value">{{ field.value }}</dd>
            </template>
          </dl>
        </div>
      </div>

      <q-markup-table v-else flat bordered dense wrap-cells class="item-detail__table">
        <thead>
          <tr>
            <th v-for="col in columns" :key="col.name" :class="`text-${col.align ?? 'left'}`">
              {{ col.label }}
            </th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="(row, index) in rows" :key="index">
            <td v-for="col in columns" :key="col.name" :class="`text-${col.align ?? 'left'}`">
              {{ isEmpty(col.value(row)) ? '–' : col.value(row) }}
            </td>
          </tr>
        </tbody>
      </q-markup-table>
    </template>

    <p v-if="!text && !shownFields.length && !rows.length" class="item-detail__none">
      {{ t('study.no_details') }}
    </p>
  </div>
</template>

<script setup lang="ts" generic="T">
import type { DetailColumn, DetailField, DetailValue } from '@/components/models';

interface Props {
  text?: string | undefined;
  fields?: DetailField[];
  title?: string;
  columns?: DetailColumn<T>[];
  rows?: T[];
  // cards: for records with more fields than a table row can show without a sideways scroll
  layout?: 'table' | 'cards';
}
const props = withDefaults(defineProps<Props>(), {
  text: undefined,
  fields: () => [],
  title: '',
  columns: () => [],
  rows: () => [],
  layout: 'table',
});

const { t } = useI18n();

// "unknown" says no more than an empty value: the coded value, its "Unknown" label, or free text
function isEmpty(value: DetailValue) {
  return (
    value === null ||
    value === undefined ||
    value === '' ||
    (typeof value === 'string' && value.trim().toLowerCase() === 'unknown')
  );
}

const shownFields = computed(() => props.fields.filter((field) => !isEmpty(field.value)));

function cardTitle(row: T) {
  return props.columns[0]?.value(row);
}

function cardFields(row: T): DetailField[] {
  return props.columns
    .slice(1)
    .map((col) => ({ label: col.label, value: col.value(row) }))
    .filter((field) => !isEmpty(field.value));
}
</script>

<style scoped lang="scss">
.item-detail {
  width: 0;
  min-width: 100%;
  white-space: normal;
}

.item-detail__text {
  max-width: 70ch;
  margin: 0 0 16px;
  font-size: 0.875rem;
  line-height: 1.5;
  white-space: pre-line;
  color: $grey-9;
}

// two columns at most, one on a phone
.item-detail__fields {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px 24px;
  margin: 0 0 16px;

  @media (max-width: $breakpoint-xs-max) {
    grid-template-columns: minmax(0, 1fr);
  }
}

.item-detail__label {
  font-size: 0.75rem;
  color: $grey-7;
}

.item-detail__value {
  margin: 0;
  font-size: 0.8125rem;
  color: $grey-10;
  overflow-wrap: anywhere;
}

.item-detail__title {
  margin-bottom: 8px;
  font-size: 0.8125rem;
  font-weight: 500;
  color: $grey-10;
}

// white cards on the grey panel: each nested record stands apart from the row that opened it
.item-detail__cards {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;

  @media (max-width: $breakpoint-xs-max) {
    grid-template-columns: minmax(0, 1fr);
  }
}

.item-detail__card {
  padding: 10px 12px;
  border: 1px solid $grey-4;
  border-radius: 4px;
  background: white;
}

.item-detail__card-title {
  margin-bottom: 6px;
  font-size: 0.875rem;
  font-weight: 500;
  color: $grey-10;
}

.item-detail__card-fields {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(0, 1fr);
  gap: 4px 12px;
  margin: 0;
}

// lighter than the tab table around it: no uppercase, no dark rule under the header
.item-detail__table {
  border-color: $grey-4;
  font-variant-numeric: tabular-nums;

  thead th {
    padding-top: 6px;
    padding-bottom: 6px;
    font-size: 0.75rem;
    font-weight: 400;
    letter-spacing: normal;
    text-transform: none;
    color: $grey-7;
    border-bottom: 1px solid $grey-4;
  }

  tbody td {
    font-size: 0.8125rem;
    color: $grey-9;
    border-color: $grey-3;
  }

  // a long variable name breaks inside its cell: the table fits the panel and never scrolls sideways
  th,
  td {
    overflow-wrap: anywhere;
  }

  tbody tr:last-child td {
    border-bottom: 0;
  }
}

.item-detail__none {
  margin: 0;
  font-size: 0.875rem;
  color: $grey-6;
}
</style>
