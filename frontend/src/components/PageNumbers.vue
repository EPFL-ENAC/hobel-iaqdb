<template>
  <q-pagination
    v-model="page"
    :max="max"
    :max-pages="7"
    direction-links
    boundary-numbers
    flat
    color="grey-8"
    active-design="unelevated"
    active-color="primary"
    active-text-color="white"
    :ripple="false"
    class="page-numbers"
  />
</template>

<script setup lang="ts">
/**
 * The numbered page buttons every paged list shows: the study list and the bottom of each table.
 */
defineProps<{ max: number }>();

const page = defineModel<number>({ required: true });
</script>

<style scoped lang="scss">
// the pages as square as the rest
.page-numbers :deep(.q-btn) {
  border-radius: 2px;
}
</style>
