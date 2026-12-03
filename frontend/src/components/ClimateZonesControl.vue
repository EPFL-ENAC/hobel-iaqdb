<template>
  <!-- over the map: the climate zones layer, and its legend while it shows -->
  <q-card flat bordered class="climate-zones-control">
    <div class="row items-center no-wrap q-pl-sm">
      <q-checkbox dense v-model="visible" :label="t('layer.show_climate-zones')" @update:model-value="onToggle" />
      <q-space />
      <q-btn
        flat
        round
        dense
        size="sm"
        icon="help_outline"
        class="q-ml-sm"
        @click="helpStore.toggleHelp('climate-zones')"
      />
    </div>
    <div v-if="visible" class="climate-zones-control__legend q-px-sm q-pb-sm">
      <div v-for="zone in climateZonesColors" :key="zone.color" class="row items-center no-wrap q-py-xs">
        <q-icon name="square" :style="`color: ${zone.color}`" size="xs" class="q-mr-sm" />
        <span class="ellipsis">{{ formatClimateZone(zone.label) }}</span>
        <GlossaryTip :term="zone.label" class="q-ml-xs" />
      </div>
    </div>
  </q-card>
</template>

<script setup lang="ts">
import { formatClimateZone } from '@/utils/glossary';
import GlossaryTip from '@/components/GlossaryTip.vue';

const { t } = useI18n();
const mapStore = useMapStore();
const helpStore = useHelpStore();

const visible = ref(mapStore.findLayer('climate-zones')?.visible ?? false);

/** The colors of the Köppen-Geiger tiles, by zone. */
const climateZonesColors = [
  { color: '#0000fe', label: 'Af' },
  { color: '#0077fe', label: 'Am' },
  { color: '#46aafa', label: 'Aw' },
  { color: '#ff0000', label: 'BWh' },
  { color: '#ff9696', label: 'BWk' },
  { color: '#f4a400', label: 'BSh' },
  { color: '#fedb63', label: 'BSk' },
  {
    color: '#ffff00',
    label: 'Csa',
  },
  {
    color: '#c8c800',
    label: 'Csb',
  },
  {
    color: '#959500',
    label: 'Csc',
  },
  {
    color: '#96ff96',
    label: 'Cwa',
  },
  {
    color: '#63c763',
    label: 'Cwb',
  },
  {
    color: '#319531',
    label: 'Cwc',
  },
  {
    color: '#c8ff50',
    label: 'Cfa',
  },
  {
    color: '#63fe31',
    label: 'Cfb',
  },
  {
    color: '#32c800',
    label: 'Cfc',
  },
  { color: '#fe00fe', label: 'Dsa' },
  { color: '#c800c8', label: 'Dsb' },
  { color: '#963196', label: 'Dsc' },
  {
    color: '#966496',
    label: 'Dsd',
  },
  { color: '#aaafff', label: 'Dwa' },
  { color: '#5977db', label: 'Dwb' },
  { color: '#4b50b4', label: 'Dwc' },
  {
    color: '#320087',
    label: 'Dwd',
  },
  { color: '#00ffff', label: 'Dfa' },
  { color: '#37c8ff', label: 'Dfb' },
  { color: '#007d7d', label: 'Dfc' },
  {
    color: '#00455e',
    label: 'Dfd',
  },
  { color: '#b3b3b3', label: 'ET' },
  { color: '#656565', label: 'EF' },
];

function onToggle() {
  const layer = mapStore.findLayer('climate-zones');
  if (!layer) return;
  layer.visible = visible.value;
  mapStore.applyLayerVisibility('climate-zones');
}
</script>

<style scoped>
.climate-zones-control {
  position: absolute;
  bottom: 30px;
  right: 10px;
  z-index: 1;
  max-width: 260px;
}
.climate-zones-control__legend {
  max-height: 40vh;
  overflow-y: auto;
}
</style>
