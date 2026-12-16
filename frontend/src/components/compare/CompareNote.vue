<template>
  <span v-if="parameter && compareStore.active && !compareStore.has(parameter)" class="text-help">
    {{ t('compare.not_in_file', { pollutant: shortParameterName(parameter) }) }}
  </span>
</template>

<script setup lang="ts">
/**
 * The footer note of a figure that can show the reader's data (#234): said
 * when a file is loaded but has no reading of the figure's pollutant. The
 * upload itself lives only in the Explore hero.
 */
import { shortParameterName } from '@/components/plots/charts';

defineProps<{ parameter: string | null | undefined }>();

const { t } = useI18n();
const compareStore = useCompareStore();
</script>
