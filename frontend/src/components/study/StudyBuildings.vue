<template>
  <div>
    <div v-if="catalogStore.study">
      <maplibre-map
        position
        :zoom="2"
        :max-zoom="8"
        :bounds="studyBounds"
        height="400px"
        width="100%"
        @map:loaded="onMapLoaded"
      />
    </div>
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
            <span v-if="col.name === 'climate_zone' && props.row.climate_zone" class="row items-center no-wrap q-gutter-x-xs">
              <span>{{ col.value }}</span>
              <GlossaryTip :term="props.row.climate_zone" />
            </span>
            <span v-else-if="col.name === 'ashrae_zone' && props.row.ashrae_zone" class="row items-center no-wrap q-gutter-x-xs">
              <span>{{ col.value }}</span>
              <GlossaryTip :term="`ashrae_${props.row.ashrae_zone}`" />
            </span>
            <span v-else-if="col.name === 'city'" :title="`${props.row.long}, ${props.row.lat}`">
              {{ [props.row.city, countryLabel(props.row.country)].filter(Boolean).join(', ') }}
            </span>
            <template v-else>{{ col.value }}</template>
          </q-td>
        </q-tr>
        <q-tr v-show="props.expand" :props="props" no-hover>
          <q-td colspan="100%" class="data-table__drawer">
            <study-item-detail
              :fields="buildingFields(props.row)"
              :title="t('spaces')"
              :columns="spaceColumns"
              :rows="props.row.spaces ?? []"
              layout="cards"
            />
          </q-td>
        </q-tr>
      </template>

    </q-table>
  </div>
</template>

<script setup lang="ts">
import MaplibreMap from '@/components/MaplibreMap.vue';
import TablePages from '@/components/TablePages.vue';
import GlossaryTip from '@/components/GlossaryTip.vue';
import StudyItemDetail from '@/components/study/StudyItemDetail.vue';
import type { LngLatBoundsLike, Map } from 'maplibre-gl';
import type { Building, Space } from '@/models';
import type { DetailColumn, DetailField } from '@/components/models';
import {
  ageGroupOptions,
  buildingTypeOptions,
  coolingTypeOptions,
  countryLabel,
  heatingTypeOptions,
  majorCombustionSourcesOptions,
  mechanicalVentilationTypeOptions,
  minorCombustionSourcesOptions,
  occupancyOptions,
  optionLabel,
  outdoorEnvOptions,
  socioeconomicStatusOptions,
  spaceTypeOptions,
  yesNoOptions,
} from '@/utils/options';
import { formatAshraeZone, formatClimateZone } from '@/utils/glossary';
import { useStudyItemsTable } from '@/composables/useStudyItemsTable';

const catalogStore = useCatalogStore();
const settingsStore = useSettingsStore();
const mapStore = useMapStore();
// the buildings download while the map loads its style and its tiles
mapStore.prefetchLayers();
const { t } = useI18n();

const { tableRef, rows, loading, pagination, onRequest } = useStudyItemsTable<Building>('buildings');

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
      name: 'city',
      label: t('study.building.city'),
      align: 'left' as const,
      sortable: true,
      field: 'city',
    },
    // the zone of the reader's climate scheme (#235)
    settingsStore.climateScheme === 'ashrae'
      ? {
          name: 'ashrae_zone',
          label: t('study.building.ashrae_zone'),
          align: 'left' as const,
          sortable: true,
          field: 'ashrae_zone',
          format: (v: string) => formatAshraeZone(v),
        }
      : {
          name: 'climate_zone',
          label: t('study.building.climate_zone'),
          align: 'left' as const,
          sortable: true,
          field: 'climate_zone',
          format: (v: string) => formatClimateZone(v),
        },
    {
      name: 'outdoor_env',
      label: t('study.building.outdoor_env'),
      align: 'left' as const,
      sortable: true,
      field: 'outdoor_env',
      format: (v: string) => optionLabel(outdoorEnvOptions, v),
    },
    {
      name: 'construction_year',
      label: t('study.building.construction_renovation_years'),
      align: 'left' as const,
      sortable: true,
      field: (row: Building) => {
        return `${row.construction_year || '?'} ${row.renovation_year ? ' / ' + row.renovation_year : ''}`;
      },
    },
    {
      name: 'spaces',
      label: t('spaces'),
      align: 'right' as const,
      field: 'spaces',
      format: (v: Space[]) => {
        return v?.length || 0;
      },
    },
  ];
});

// the building fields that are not table columns
function buildingFields(building: Building): DetailField[] {
  return [
    { label: t('study.building.type'), value: optionLabel(buildingTypeOptions, building.type) },
    { label: t('study.building.other_type'), value: building.other_type },
    { label: t('study.building.other_outdoor_env'), value: building.other_outdoor_env },
    { label: `${t('study.building.altitude')} (m)`, value: building.altitude },
    { label: t('study.building.timezone'), value: building.timezone },
    { label: t('study.building.renovation'), value: optionLabel(yesNoOptions, building.renovation) },
    { label: t('study.building.renovation_details'), value: building.renovation_details },
    { label: t('study.building.green_certified'), value: optionLabel(yesNoOptions, building.green_certified) },
    {
      label: t('study.building.certification_program'),
      value: building.certifications
        ?.map((cert) => [cert.program, cert.level].filter(Boolean).join(', '))
        .join(' · '),
    },
    {
      label: t('study.building.mechanical_ventilation'),
      value: optionLabel(yesNoOptions, building.mechanical_ventilation),
    },
    { label: t('study.building.particle_filtration_system'), value: building.particle_filtration_system },
    { label: t('study.building.particle_filtration_rating'), value: building.particle_filtration_rating },
    { label: t('study.building.operable_windows'), value: optionLabel(yesNoOptions, building.operable_windows) },
    { label: t('study.building.airtightness'), value: building.airtightness },
    { label: t('study.building.smoking'), value: optionLabel(yesNoOptions, building.smoking) },
    { label: t('study.building.age_group'), value: optionLabel(ageGroupOptions, building.age_group) },
    {
      label: t('study.building.socioeconomic_status'),
      value: optionLabel(socioeconomicStatusOptions, building.socioeconomic_status),
    },
  ];
}

type YesNoField = 'air_filtration' | 'combustion_sources' | 'printers' | 'carpets' | 'pets' | 'dampness' | 'mold' | 'detergents';

function yesNoColumn(name: YesNoField): DetailColumn<Space> {
  return { name, label: t(`study.space.${name}`), value: (space) => optionLabel(yesNoOptions, space[name]) };
}

const spaceColumns = computed((): DetailColumn<Space>[] => [
  { name: 'identifier', label: 'ID', value: (space) => space.identifier },
  { name: 'type', label: t('study.space.type'), value: (space) => optionLabel(spaceTypeOptions, space.type) },
  {
    name: 'floor_area',
    label: `${t('study.space.floor_area')} (m²)`,
    value: (space) => space.floor_area,
    align: 'right',
  },
  {
    name: 'space_volume',
    label: `${t('study.space.space_volume')} (m³)`,
    value: (space) => space.space_volume,
    align: 'right',
  },
  {
    name: 'occupancy',
    label: t('study.space.occupancy'),
    value: (space) => optionLabel(occupancyOptions, space.occupancy),
  },
  {
    name: 'occupancy_density',
    label: `${t('study.space.occupancy_density')} (/m²)`,
    value: (space) => space.occupancy_density,
    align: 'right',
  },
  {
    name: 'occupancy_number',
    label: t('study.space.occupancy_number'),
    value: (space) => space.occupancy_number,
    align: 'right',
  },
  {
    name: 'mechanical_ventilation_type',
    label: t('study.space.mechanical_ventilation_type'),
    value: (space) => optionLabel(mechanicalVentilationTypeOptions, space.mechanical_ventilation_type),
  },
  {
    name: 'other_mechanical_ventilation_type',
    label: t('study.space.other_mechanical_ventilation_type'),
    value: (space) => space.other_mechanical_ventilation_type,
  },
  {
    name: 'cooling_type',
    label: t('study.space.cooling_type'),
    value: (space) => optionLabel(coolingTypeOptions, space.cooling_type),
  },
  {
    name: 'other_cooling_type',
    label: t('study.space.other_cooling_type'),
    value: (space) => space.other_cooling_type,
  },
  {
    name: 'heating_type',
    label: t('study.space.heating_type'),
    value: (space) => optionLabel(heatingTypeOptions, space.heating_type),
  },
  {
    name: 'other_heating_type',
    label: t('study.space.other_heating_type'),
    value: (space) => space.other_heating_type,
  },
  yesNoColumn('air_filtration'),
  yesNoColumn('combustion_sources'),
  {
    name: 'major_combustion_sources',
    label: t('study.space.major_combustion_sources'),
    value: (space) => optionLabel(majorCombustionSourcesOptions, space.major_combustion_sources),
  },
  {
    name: 'minor_combustion_sources',
    label: t('study.space.minor_combustion_sources'),
    value: (space) => optionLabel(minorCombustionSourcesOptions, space.minor_combustion_sources),
  },
  yesNoColumn('printers'),
  yesNoColumn('carpets'),
  yesNoColumn('pets'),
  yesNoColumn('dampness'),
  yesNoColumn('mold'),
  yesNoColumn('detergents'),
]);

// The box of the study's buildings, from the study itself: the map opens on them at once, before its layers load.
// Buildings at one point (a study that gave only its city) open the map at its highest zoom.
const studyBounds = computed((): LngLatBoundsLike | undefined => {
  // a building without coordinates (the API gives null) does not count
  const points = (catalogStore.study?.buildings ?? []).flatMap((building) =>
    typeof building.long === 'number' && typeof building.lat === 'number'
      ? [[building.long, building.lat] as const]
      : [],
  );
  if (!points.length) return undefined;
  const longs = points.map(([long]) => long);
  const lats = points.map(([, lat]) => lat);
  return [Math.min(...longs), Math.min(...lats), Math.max(...longs), Math.max(...lats)];
});

function onMapLoaded(map: Map) {
  // one study: its places at every zoom, without the country level
  void mapStore.initLayers(map, false).then(() => {
    const identifier = catalogStore.study?.identifier;
    if (!identifier) return;
    mapStore.applyFilters((building) => building?.study_id === identifier);
    // the first box has only the buildings with coordinates: make room for the others
    const located = (building: Building) => typeof building.long === 'number' && typeof building.lat === 'number';
    const bounds = mapStore.shownBounds();
    if (bounds && !catalogStore.study?.buildings?.every(located))
      map.fitBounds(bounds, { padding: 60, maxZoom: 6, animate: false });
  });
}

</script>
