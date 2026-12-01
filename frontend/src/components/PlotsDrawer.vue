<template>
  <div>
    <template v-for="(section, sectionIndex) in SECTIONS" :key="section.entity">
      <q-list>
        <q-item-label header :class="{ 'q-pt-none': sectionIndex === 0 }">
          <span class="text-h6">
            <q-icon :name="section.icon" class="q-pb-xs" />
            <span class="q-ml-sm">{{ t(section.title) }}</span>
          </span>
        </q-item-label>
      </q-list>
      <template v-for="(chart, chartIndex) in section.charts" :key="chart.by">
        <div class="text-caption text-bold q-ml-md" :class="{ 'q-mt-sm': sectionIndex > 0 || chartIndex > 0 }">
          {{ t(chart.title) }}
        </div>
        <MetadataTreemapChart
          :entity="section.entity"
          :by="chart.by"
          :options="chart.options"
          :colors="chart.colors"
          @update:ready="(ready) => onChartReady(`${section.entity}.${chart.by}`, ready)"
        />
      </template>
    </template>
  </div>
</template>

<script setup lang="ts">
import MetadataTreemapChart from '@/components/plots/MetadataTreemapChart.vue';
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
  /** dimension key from /stats/schema */
  by: string;
  /** i18n key of the chart title */
  title: string;
  options: OptionItem[];
  /** gradient ends */
  colors: [string, string];
}

interface Section {
  entity: ExploreEntity;
  /** i18n key of the section title */
  title: string;
  icon: string;
  charts: Chart[];
}

const SECTIONS: Section[] = [
  {
    entity: 'buildings',
    title: 'plots.buildings_overview',
    icon: 'domain',
    charts: [
      {
        by: 'building_type',
        title: 'plots.building_type',
        options: buildingTypeOptions,
        colors: ['#00441b', '#b7e2b1'],
      },
      { by: 'country', title: 'plots.building_country', options: countryOptions, colors: ['#08306b', '#93c3df'] },
      { by: 'ventilation', title: 'plots.building_ventilation', options: yesNoOptions, colors: ['#3f007d', '#bcbddc'] },
    ],
  },
  {
    entity: 'spaces',
    title: 'plots.spaces_overview',
    icon: 'living',
    charts: [
      { by: 'space_type', title: 'plots.space_type', options: spaceTypeOptions, colors: ['#800026', '#ffefa5'] },
      {
        by: 'ventilation_type',
        title: 'plots.space_ventilation_type',
        options: mechanicalVentilationTypeOptions,
        colors: ['#7f2704', '#fdd0a2'],
      },
    ],
  },
];
const CHART_COUNT = SECTIONS.reduce((count, section) => count + section.charts.length, 0);

const emit = defineEmits<{
  /** whether every chart shows something: the drawer opens only then, never as empty frames */
  'update:ready': [ready: boolean];
}>();

const { t } = useI18n();

/** the charts that show something: their data, "no data" or an error */
const readyCharts = reactive(new Set<string>());

function onChartReady(key: string, ready: boolean) {
  if (ready) readyCharts.add(key);
  else readyCharts.delete(key);
}

watch(
  () => readyCharts.size === CHART_COUNT,
  (ready) => emit('update:ready', ready),
);
// the drawer goes with the page: it starts empty again on the next visit
onBeforeUnmount(() => emit('update:ready', false));
</script>
