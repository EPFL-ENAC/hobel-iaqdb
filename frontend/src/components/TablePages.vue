<template>
  <div class="table-pages">
    <span class="table-pages__range">{{ range }}</span>
    <page-numbers
      v-if="scope.pagesNumber > 1"
      class="table-pages__numbers"
      :model-value="scope.pagination.page"
      :max="scope.pagesNumber"
      @update:model-value="(page: number) => table?.setPagination({ page })"
    />
  </div>
</template>

<script setup lang="ts">
/**
 * The bottom of a q-table in the study list's manner, for its `pagination` slot: the rows shown on
 * the left, the numbered pages in the middle, the rows per page on the right.
 * <q-table ref="tableRef" ...><template #pagination="scope"><table-pages :scope :table="tableRef" />
 */
import { useQuasar, type QTable } from 'quasar';
import PageNumbers from '@/components/PageNumbers.vue';

const props = defineProps<{
  scope: {
    pagination: { page: number; rowsPerPage: number; rowsNumber?: number };
    pagesNumber: number;
  };
  table: QTable | null | undefined;
}>();

const $q = useQuasar();

const range = computed(() => {
  const { page, rowsPerPage, rowsNumber } = props.scope.pagination;
  const total = rowsNumber ?? props.table?.rows.length ?? 0;
  if (total === 0) return '';
  const first = rowsPerPage ? (page - 1) * rowsPerPage + 1 : 1;
  const last = rowsPerPage ? Math.min(page * rowsPerPage, total) : total;
  return $q.lang.table.pagination(first, last, total);
});
</script>
