<template>
  <div class="overview">
    <q-select
      v-model="choice"
      outlined
      dense
      emit-value
      map-options
      :options="choices"
      :label="t('data_hub_overview.show')"
      class="overview__select"
    />
    <!-- all of them load, one shows: the drawer opens once they are there, and another choice shows at once -->
    <metadata-breakdown
      v-for="chart in CHARTS"
      v-show="choice === chart.key"
      :key="chart.key"
      :entity="chart.entity"
      :by="chart.by"
      :options="chart.options"
      @update:ready="(ready) => onChartReady(chart.key, ready)"
    />
  </div>
</template>

<script setup lang="ts">
/** The data hub drawer's overview: how the buildings or the spaces the filters keep split, one dimension at a time. */
import MetadataBreakdown from '@/components/plots/MetadataBreakdown.vue';
import type { ExploreEntity } from '@/models';
import {
  buildingTypeOptions,
  countryOptions,
  mechanicalVentilationTypeOptions,
  spaceTypeOptions,
  yesNoOptions,
  type OptionItem,
} from '@/utils/options';

interface Chart {
  key: string;
  entity: ExploreEntity;
  /** dimension key from /stats/schema */
  by: string;
  /** i18n key of its name in the menu */
  title: string;
  options: OptionItem[];
}

const CHARTS: Chart[] = [
  {
    key: 'buildings.building_type',
    entity: 'buildings',
    by: 'building_type',
    title: 'data_hub_overview.buildings_by_type',
    options: buildingTypeOptions,
  },
  {
    key: 'buildings.country',
    entity: 'buildings',
    by: 'country',
    title: 'data_hub_overview.buildings_by_country',
    options: countryOptions,
  },
  {
    key: 'buildings.ventilation',
    entity: 'buildings',
    by: 'ventilation',
    title: 'data_hub_overview.buildings_by_ventilation',
    options: yesNoOptions,
  },
  {
    key: 'spaces.space_type',
    entity: 'spaces',
    by: 'space_type',
    title: 'data_hub_overview.spaces_by_type',
    options: spaceTypeOptions,
  },
  {
    key: 'spaces.ventilation_type',
    entity: 'spaces',
    by: 'ventilation_type',
    title: 'data_hub_overview.spaces_by_ventilation_type',
    options: mechanicalVentilationTypeOptions,
  },
];

const emit = defineEmits<{
  /** whether every list shows something: the drawer opens only then, never as empty frames */
  'update:ready': [ready: boolean];
}>();

const { t } = useI18n();

const choice = ref(CHARTS[0]!.key);
const choices = computed(() => CHARTS.map((chart) => ({ value: chart.key, label: t(chart.title) })));

/** the lists that show something: their data, "no data" or an error */
const readyCharts = reactive(new Set<string>());

function onChartReady(key: string, ready: boolean) {
  if (ready) readyCharts.add(key);
  else readyCharts.delete(key);
}

watch(
  () => readyCharts.size === CHARTS.length,
  (ready) => emit('update:ready', ready),
);
// the drawer goes with the page: it starts empty again on the next visit
onBeforeUnmount(() => emit('update:ready', false));
</script>

<style scoped lang="scss">
.overview {
  padding: 4px 20px 32px;
}

.overview__select {
  margin-bottom: 12px;
}
</style>
