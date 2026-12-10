<template>
  <!-- width 0 and min-width 100%: the panel takes the width of the row, but never widens the table around it -->
  <div class="item-detail">
    <p v-if="text" class="item-detail__text">{{ text }}</p>

    <dl v-if="shownFields.length" class="item-detail__fields">
      <div v-for="field in shownFields" :key="field.label">
        <dt class="item-detail__label">{{ field.label }}</dt>
        <dd class="item-detail__value">{{ formatValue(field.value) }}</dd>
      </div>
    </dl>

    <template v-if="rows.length">
      <div class="item-detail__title">{{ title }} ({{ rows.length }})</div>

      <!-- one card per record: the first column names the card, the other columns that have a value follow -->
      <!-- one card: the full width; two: halves; three: thirds; four or more: quarters -->
      <div
        v-if="layout === 'cards'"
        class="item-detail__cards"
        :style="{ '--item-detail-cards': Math.min(rows.length, 4) }"
      >
        <div v-for="(row, index) in rows" :key="index" class="item-detail__card">
          <div class="item-detail__card-title">{{ cardTitle(row) }}</div>
          <dl class="item-detail__card-fields">
            <div v-for="field in cardFields(row)" :key="field.label">
              <dt class="item-detail__label">{{ field.label }}</dt>
              <dd class="item-detail__value">{{ formatValue(field.value) }}</dd>
            </div>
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
              {{ isEmpty(col.value(row)) ? '–' : formatValue(col.value(row)) }}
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

// a number as the database stores it can carry float noise (259.1000061035156): 6 significant digits at most
function formatValue(value: DetailValue) {
  return typeof value === 'number' && !Number.isInteger(value) ? Number(value.toPrecision(6)) : value;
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

// as many columns as the panel holds, of a fixed width: the fields stay close together on a wide screen, and a long
// value wraps in its column
.item-detail__fields {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(10rem, 14rem));
  gap: 16px 32px;
  margin: 0;
}

// the label close over its value
.item-detail__fields,
.item-detail__card-fields {
  dt {
    margin-bottom: 2px;
  }
}

.item-detail__label {
  font-size: 0.75rem;
  line-height: 1.4;
  color: $grey-7;
}

.item-detail__value {
  margin: 0;
  font-size: 0.875rem;
  line-height: 1.4;
  color: $grey-10;
  overflow-wrap: anywhere;
}

// the nested records: a section of their own under a rule, apart from the fields of the row
.item-detail__fields + .item-detail__title,
.item-detail__text + .item-detail__title {
  margin-top: 20px;
  padding-top: 16px;
  border-top: 1px solid $grey-4;
}

.item-detail__title {
  margin-bottom: 12px;
  font-size: 0.8125rem;
  font-weight: 600;
  color: $grey-10;
}

// white cards on the grey panel, side by side in equal columns: as many columns as cards, 4 at most. 2 at most on a
// tablet, 1 on a phone.
.item-detail__cards {
  --item-detail-columns: var(--item-detail-cards, 1);
  display: grid;
  grid-template-columns: repeat(var(--item-detail-columns), minmax(0, 1fr));
  gap: 12px;

  @media (max-width: $breakpoint-sm-max) {
    --item-detail-columns: min(var(--item-detail-cards, 1), 2);
  }

  @media (max-width: $breakpoint-xs-max) {
    --item-detail-columns: 1;
  }
}

.item-detail__card {
  padding: 12px 16px;
  border: 1px solid $grey-4;
  border-radius: 6px;
  background: white;
}

.item-detail__card-title {
  margin-bottom: 10px;
  padding-bottom: 8px;
  border-bottom: 1px solid $grey-3;
  font-size: 0.875rem;
  font-weight: 600;
  color: $grey-10;
  overflow-wrap: anywhere;
}

// each label over its value, so a long label does not push the values aside. A wide card puts its fields in columns,
// 12rem wide at least; a narrow card, one under the other.
.item-detail__card-fields {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(12rem, 1fr));
  gap: 12px 24px;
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
