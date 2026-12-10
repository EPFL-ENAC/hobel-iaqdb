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
              :title="t('study.instrument.parameters')"
              :columns="parameterColumns"
              :rows="props.row.parameters ?? []"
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
import type { Instrument, InstrumentParameter } from '@/models';
import { equipmentGradeOptions, optionLabel, physicalParameterOptions, placementOptions } from '@/utils/options';
import { useStudyItemsTable } from '@/composables/useStudyItemsTable';

const { t } = useI18n();

const { tableRef, rows, loading, pagination, onRequest } = useStudyItemsTable<Instrument>('instruments');

const columms = computed(() => {
  return [
    {
      name: 'identifier',
      label: 'ID',
      align: 'left' as const,
      sortable: true,
      field: 'identifier',
    },
    {
      name: 'manufacturer',
      label: t('study.instrument.manufacturer'),
      align: 'left' as const,
      sortable: true,
      field: 'manufacturer',
    },
    {
      name: 'model',
      label: t('study.instrument.model'),
      align: 'left' as const,
      sortable: true,
      field: 'model',
    },
    {
      name: 'equipment_grade_rating',
      label: t('study.instrument.equipment_grade'),
      align: 'left' as const,
      sortable: true,
      field: 'equipment_grade_rating',
      format: (val: string) => optionLabel(equipmentGradeOptions, val),
    },
    {
      name: 'placement',
      label: t('study.instrument.placement'),
      align: 'left' as const,
      sortable: true,
      field: 'placement',
      format: (val: string) => optionLabel(placementOptions, val),
    },
    {
      name: 'parameters',
      label: t('study.instrument.parameters'),
      align: 'right' as const,
      field: 'parameters',
      format: (v: InstrumentParameter[]) => {
        return v?.length || 0;
      },
    },
  ];
});

const parameterColumns = computed((): DetailColumn<InstrumentParameter>[] => [
  {
    name: 'physical_parameter',
    label: t('study.parameter.physical_parameter'),
    value: (param) => optionLabel(physicalParameterOptions, param.physical_parameter),
  },
  { name: 'analysis_method', label: t('study.parameter.analysis_method'), value: (param) => param.analysis_method },
  {
    name: 'measurement_uncertainty',
    label: t('study.parameter.measurement_uncertainty'),
    value: (param) => param.measurement_uncertainty,
  },
  { name: 'note', label: t('study.parameter.note'), value: (param) => param.note },
]);
</script>
