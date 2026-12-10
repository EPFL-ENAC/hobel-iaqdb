<template>
  <FigureToggle v-model="settingsStore.climateScheme" :options="options" />
</template>

<script setup lang="ts">
/** Köppen-Geiger | ASHRAE 169: the climate classification of the filters, charts and map (#235). */
import FigureToggle from '@/components/explore/FigureToggle.vue';
import type { ClimateScheme } from '@/stores/settings';

const { t } = useI18n();
const settingsStore = useSettingsStore();

const options = computed(() =>
  (['koppen', 'ashrae'] as ClimateScheme[]).map((value) => ({ value, label: t(`climate_scheme.${value}`) })),
);
</script>
