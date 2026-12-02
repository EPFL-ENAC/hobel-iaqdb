<template>
  <div>
    <div v-if="catalogStore.study && props.showMap">
      <maplibre-map
        position
        :zoom="2"
        :max-zoom="8"
        height="400px"
        width="100%"
        @map:loaded="onMapLoaded"
      />
    </div>
    <q-table
      ref="tableRef"
      flat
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
        <q-tr :props="props">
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
            <span v-else-if="col.name === 'city'" :title="`${props.row.long}, ${props.row.lat}`">
              {{ [props.row.city, countryLabel(props.row.country)].filter(Boolean).join(', ') }}
            </span>
            <template v-else>{{ col.value }}</template>
          </q-td>
        </q-tr>
        <q-tr v-show="props.expand" :props="props">
          <q-td colspan="100%">
            <pre class="data-table__detail">{{ props.row.spaces }}</pre>
          </q-td>
        </q-tr>
      </template>

    </q-table>
  </div>
</template>

<script setup lang="ts">
import MaplibreMap from '@/components/MaplibreMap.vue';
import GlossaryTip from '@/components/GlossaryTip.vue';
import type { Map } from 'maplibre-gl';
import type { Building, Space } from '@/models';
import { countryLabel, outdoorEnvOptions, type OptionItem } from '@/utils/options';
import { formatClimateZone } from '@/utils/glossary';
import { useStudyItemsTable } from '@/composables/useStudyItemsTable';

interface Props {
  showMap?: boolean;
}
const props = withDefaults(defineProps<Props>(), {
  showMap: false,
});

const catalogStore = useCatalogStore();
const mapStore = useMapStore();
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
    {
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
      format: (v: string) => {
        return outdoorEnvOptions.find((option: OptionItem) => option.value === v)?.label || v;
      },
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

function onMapLoaded(map: Map) {
  void mapStore.initLayers(map).then(() => {
    const identifier = catalogStore.study?.identifier;
    if (identifier) mapStore.applyFilters((building) => building?.study_id === identifier);
  });
}

</script>
