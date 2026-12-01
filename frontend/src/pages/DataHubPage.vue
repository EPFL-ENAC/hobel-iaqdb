<template>
  <q-page>
    <div class="grid">
      <div>
        <q-tabs
          v-model="tab"
          inline-label
          dense
          class="text-grey"
          active-color="secondary"
          indicator-color="secondary"
          align="justify"
          @update:model-value="onTabChange"
        >
          <q-tab name="map" icon="map" :label="t('buildings')" />
          <q-tab name="list" icon="list" :label="t('studies')" />
        </q-tabs>
        <q-separator />
      </div>
      <div>
        <maplibre-map
          v-show="mapStore.showMap"
          position
          :zoom="2"
          :max-zoom="8"
          @map:loaded="onMapLoaded"
          class="map"
        />
        <climate-zones-control v-if="mapStore.showMap" />
        <study-list v-show="!mapStore.showMap" />
      </div>
    </div>
  </q-page>
</template>

<script setup lang="ts">
import ClimateZonesControl from '@/components/ClimateZonesControl.vue';
import MaplibreMap from '@/components/MaplibreMap.vue';
import StudyList from '@/components/StudyList.vue';
import { exploreFilter, exploreRange } from '@/api/explore';
import { useExploreRequest } from '@/composables/useExploreQuery';
import { notifyError } from '@/utils/notify';
import { createMapSearch } from '@/utils/map-search';
import type { Map } from 'maplibre-gl';

const tab = ref('map');

const { t } = useI18n();
const mapStore = useMapStore();
const filtersStore = useFiltersStore();
const exploreStore = useExploreStore();
const buildingsRequest = useExploreRequest('metadata');

onMounted(() => {
  if (!mapStore.showMap) {
    tab.value = 'list';
  } else {
    tab.value = 'map';
    // delay showing the map until the map store is initialized
    // this is necessary to avoid flickering when the map is loaded
    setTimeout(() => {
        mapStore.showMap = true;
    }, 100);
  }
});

/** Show on the map the buildings the applied filters keep: the ones the filter bar and the charts count. */
async function filterMap() {
  const parameters = exploreStore.parameters.length ? { parameters: [...exploreStore.parameters] } : {};
  const result = await buildingsRequest.load({
    entity: 'buildings',
    by: ['building'],
    filter: exploreFilter(),
    ...exploreRange(),
    ...parameters,
  });
  if (!result) {
    // null: a later load took over, or the request failed. A failure shows, the map keeps its buildings.
    if (buildingsRequest.error.value) notifyError(new Error(buildingsRequest.error.value));
    return;
  }
  const ids = new Set(result.buckets.map((bucket) => bucket.key[0]));
  mapStore.applyFilters((building) => ids.has(building?.id));
}

watch(
  () => filtersStore.updates,
  () => void filterMap(),
);

function onMapLoaded(map: Map) {
  // a study it finds also opens its details, a city or a country only moves the map
  const search = createMapSearch(mapStore.shownBuildings, (hit) => {
    if (hit.studyId) mapStore.openStudy(hit.studyId);
  });
  map.addControl(search, 'top-left');
  void mapStore.initLayers(map).then(filterMap);
}

function onTabChange(newTab: string) {
  mapStore.showMap = newTab === 'map';
}
</script>

<style scoped>
.grid {
  display: grid;
  grid-template-rows: auto 1fr;
  height: 100%;
}
.map {
  position: absolute;
  top: 37px;
  bottom: 0;
  width: 100%;
  z-index: 0;
}
</style>
