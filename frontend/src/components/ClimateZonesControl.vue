<template>
  <!-- over the map: the climate zones layer, and its legend while it shows -->
  <q-card flat bordered class="climate-zones-control">
    <div class="climate-zones-control__header row items-center no-wrap">
      <q-checkbox
        dense
        v-model="visible"
        :label="t('layer.show_climate-zones')"
        @update:model-value="applyVisibility"
      />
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
    <div v-if="visible" class="climate-zones-control__scheme">
      <ClimateSchemeToggle />
    </div>
    <!-- the zones by main Köppen group or ASHRAE thermal number: a swatch, the code, the name. A row's
         tooltip says what the zone is, and the map shows that zone alone while the pointer is on its row -->
    <div v-if="visible" class="climate-zones-control__legend" @mouseleave="hover(null)">
      <section v-for="group in groups" :key="group.code" class="climate-zones-control__group">
        <div class="climate-zones-control__group-title">{{ group.code }} · {{ group.name }}</div>
        <div
          v-for="zone in group.zones"
          :key="zone.code"
          class="climate-zones-control__zone"
          :class="{ 'climate-zones-control__zone--hovered': hovered === zone.code }"
          @mouseenter="hover(zone.code)"
        >
          <span class="climate-zones-control__swatch" :style="{ background: zone.color }" />
          <span class="climate-zones-control__code">{{ zone.code }}</span>
          <span class="climate-zones-control__name">{{ zone.name }}</span>
          <q-tooltip v-if="zone.detail" max-width="260px" anchor="center left" self="center right" :offset="[8, 0]">
            {{ zone.detail }}
          </q-tooltip>
        </div>
      </section>
    </div>
  </q-card>
</template>

<script setup lang="ts">
import ClimateSchemeToggle from '@/components/ClimateSchemeToggle.vue';
import { ASHRAE_GROUPS, ASHRAE_ZONES, KOPPEN_CLIMATES, KOPPEN_GROUPS, lookupGlossary } from '@/utils/glossary';
import { CLIMATE_ZONE_COLORS } from '@/layers/climate_zones';
import { ASHRAE_ZONE_COLORS } from '@/layers/ashrae_zones';

const { t } = useI18n();
const mapStore = useMapStore();
const helpStore = useHelpStore();
const settingsStore = useSettingsStore();

/** the layer of each scheme: one shows at a time */
const LAYERS = { koppen: 'climate-zones', ashrae: 'ashrae-zones' } as const;

const visible = ref(Object.values(LAYERS).some((id) => mapStore.findLayer(id)?.visible));

/** The Köppen legend: the zones under their main group (the first letter of the code), in the order of the colors. */
const koppenGroups = KOPPEN_GROUPS.map((group) => ({
  code: group.code,
  name: group.name,
  zones: CLIMATE_ZONE_COLORS.filter((zone) => zone.code.startsWith(group.code)).map((zone) => {
    const climate = KOPPEN_CLIMATES.find((c) => c.code === zone.code);
    return {
      code: zone.code,
      color: `rgb(${zone.rgb.join(', ')})`,
      name: climate?.name ?? '',
      detail: lookupGlossary(zone.code)?.definition ?? climate?.detail,
    };
  }),
})).filter((group) => group.zones.length);

/** The ASHRAE legend: the zones under their thermal number, 0 to 8. */
const ashraeGroups = ASHRAE_GROUPS.map((group) => ({
  code: group.code,
  name: group.name,
  zones: ASHRAE_ZONE_COLORS.filter((zone) => zone.code.startsWith(group.code)).map((zone) => {
    const climate = ASHRAE_ZONES.find((c) => c.code === zone.code);
    return { code: zone.code, color: zone.color, name: climate?.name ?? '', detail: climate?.detail };
  }),
}));

const groups = computed(() => (settingsStore.climateScheme === 'ashrae' ? ashraeGroups : koppenGroups));

/** The zone singled out on the map, while the pointer is on its row. */
const hovered = ref<string | null>(null);
let hoverTimer: ReturnType<typeof setTimeout> | undefined;

/** Single out a zone, a moment after the pointer stops on its row: a pass over the list loads no tiles. */
function hover(zone: string | null) {
  clearTimeout(hoverTimer);
  hovered.value = zone;
  hoverTimer = setTimeout(() => mapStore.highlightClimateZone(zone), zone ? 80 : 0);
}

onBeforeUnmount(() => {
  clearTimeout(hoverTimer);
  mapStore.highlightClimateZone(null);
});

/** Show the layer of the scheme when the box is ticked, and never the other one. */
function applyVisibility() {
  for (const [scheme, id] of Object.entries(LAYERS)) {
    const layer = mapStore.findLayer(id);
    if (!layer) continue;
    layer.visible = visible.value && scheme === settingsStore.climateScheme;
    mapStore.applyLayerVisibility(id);
  }
}

// another scheme: its layer instead, nothing singled out
watch(
  () => settingsStore.climateScheme,
  () => {
    hover(null);
    applyVisibility();
  },
);
</script>

<style scoped lang="scss">
.climate-zones-control {
  position: absolute;
  // over the attribution of the map (10px from the corner, 24px high), with room between the two
  bottom: 50px;
  right: 10px;
  z-index: 1;
  width: 280px;
  max-width: calc(100% - 20px);
}

// room around the checkbox and the help button, as around the rows below
.climate-zones-control__header {
  padding: 8px 8px 8px 12px;
}

.climate-zones-control__scheme {
  padding: 0 8px 8px 12px;
}

.climate-zones-control__legend {
  max-height: 50vh;
  overflow-y: auto;
  padding: 4px 8px 12px;
  border-top: 1px solid $grey-3;
}

.climate-zones-control__group + .climate-zones-control__group {
  margin-top: 10px;
}

.climate-zones-control__group-title {
  margin: 6px 4px 4px;
  font-size: 0.6875rem;
  font-weight: 500;
  letter-spacing: 0.04em;
  text-transform: uppercase;
  color: $grey-7;
}

// swatch, code and name in three columns: the codes line up, a long name wraps under itself
.climate-zones-control__zone {
  display: grid;
  grid-template-columns: 14px 2.5rem minmax(0, 1fr);
  align-items: start;
  column-gap: 8px;
  padding: 3px 4px;
  border-radius: 4px;
  font-size: 0.8125rem;
  line-height: 1.3;
  cursor: help;

  &--hovered {
    background: $grey-2;
  }
}

// a thin dark outline: the pale yellows and greens stay visible on the white card
.climate-zones-control__swatch {
  width: 14px;
  height: 14px;
  margin-top: 1px;
  border-radius: 3px;
  box-shadow: inset 0 0 0 1px rgba(0, 0, 0, 0.2);
}

.climate-zones-control__code {
  font-weight: 600;
  color: $grey-10;
}

.climate-zones-control__name {
  color: $grey-8;
}
</style>
