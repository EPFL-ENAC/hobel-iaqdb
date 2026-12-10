<template>
  <div>
    <q-table
      ref="tableRef"
      flat
      wrap-cells
      class="data-table"
      responsive
      :rows="rows"
      :columns="columms"
      v-model:pagination="pagination"
      :rows-per-page-options="[10, 25, 50, 100]"
      :loading="loading"
      row-key="id"
      @request="onRequest"
    >
      <template v-slot:pagination="scope">
        <table-pages :scope="scope" :table="tableRef" />
      </template>
      <template v-slot:header="props">
        <q-tr :props="props">
          <q-th auto-width />
          <q-th
            v-for="col in props.cols"
            :key="col.name"
            :props="props"
          >
            {{ col.label }}
          </q-th>
        </q-tr>
      </template>

      <template v-slot:body="props">
        <q-tr :props="props" :class="{ 'data-table__row--open': props.expand }">
          <q-td auto-width>
            <q-btn
              flat
              round
              dense
              size="sm"
              color="grey-8"
              :icon="props.expand ? 'expand_less' : 'expand_more'"
              :aria-expanded="props.expand"
              :aria-label="props.expand ? t('study.hide_details') : t('study.show_details')"
              @click="props.expand = !props.expand"
            />
          </q-td>
          <q-td
            v-for="col in props.cols"
            :key="col.name"
            :props="props"
          >
            {{ col.value }}
          </q-td>
        </q-tr>
        <q-tr v-show="props.expand" :props="props" no-hover>
          <q-td colspan="100%" class="data-table__drawer">
            <study-item-detail
              :text="props.row.description"
              :title="t('study.dataset.variables')"
              :columns="variableColumns"
              :rows="props.row.variables ?? []"
            />
          </q-td>
        </q-tr>
      </template>
    </q-table>
  </div>
</template>

<script setup lang="ts">
import StudyItemDetail from '@/components/study/StudyItemDetail.vue';
import TablePages from '@/components/TablePages.vue';
import type { DetailColumn } from '@/components/models';
import type { Dataset, Variable } from '@/models';
import { optionLabel, referenceOptions } from '@/utils/options';
import { truncateString } from '@/utils/strings';
import { useStudyItemsTable } from '@/composables/useStudyItemsTable';

const { t } = useI18n();

const { tableRef, rows, loading, pagination, onRequest } = useStudyItemsTable<Dataset>('datasets', 'id');

const columms = computed(() => {
  return [
    {
      name: 'name',
      label: t('study.dataset.name'),
      align: 'left' as const,
      sortable: true,
      field: 'name',
    },
    {
      name: 'description',
      label: t('study.dataset.description'),
      align: 'left' as const,
      sortable: true,
      field: 'description',
      format: (v: string) => {
        return truncateString(v, 100);
      },
    },
    {
      name: 'variables',
      label: t('study.dataset.variables'),
      align: 'right' as const,
      field: 'variables',
      format: (v: Variable[]) => {
        return v?.length || 0;
      },
    },
  ];
});

const variableColumns = computed((): DetailColumn<Variable>[] => [
  { name: 'name', label: t('study.variable.name'), value: (variable) => variable.name },
  { name: 'type', label: t('study.variable.type'), value: (variable) => variable.type },
  { name: 'unit', label: t('study.variable.unit'), value: (variable) => variable.unit },
  { name: 'format', label: t('study.variable.format'), value: (variable) => variable.format },
  {
    name: 'reference',
    label: t('study.variable.reference'),
    value: (variable) => optionLabel(referenceOptions, variable.reference),
  },
]);
</script>
