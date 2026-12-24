import { defineStore } from 'pinia';
import { BuildingsLayerManager } from '@/layers/buildings';
import { ClimateZonesLayerManager } from '@/layers/climate_zones';
import { AshraeZonesLayerManager } from '@/layers/ashrae_zones';
import type { Map } from 'maplibre-gl';
import type { FeatureFilter } from '@/layers/models';

export type LayerSelection = {
  id: string;
  visible: boolean;
};

export const useMapStore = defineStore('map', () => {
  const router = useRouter();

  const map = ref<Map>();
  const showMap = ref(true);

  const buildingsLayer = new BuildingsLayerManager((id) => router.resolve(studyRoute(id)).href, openStudy);
  const climateZonesLayer = new ClimateZonesLayerManager();
  const ashraeZonesLayer = new AshraeZonesLayerManager();
  const layerManagers = [buildingsLayer, climateZonesLayer, ashraeZonesLayer];

  const layerSelections: LayerSelection[] = layerManagers.map((lm) => ({
    id: lm.getId(),
    visible: lm.isDefaultVisible(),
  }));

  /** The page of a study, as the study list and the Explore charts open it. */
  function studyRoute(id: string) {
    return { path: '/study', query: { id } };
  }

  /**
   * Go to the page of a study.
   * @param id the study identifier
   */
  function openStudy(id: string) {
    void router.push(studyRoute(id));
  }

  /** The building features the map shows now, after the filters. */
  function shownBuildings() {
    return buildingsLayer.shownFeatures();
  }

  /** The box of what the map shows now, null when it shows nothing. */
  function shownBounds() {
    return buildingsLayer.shownBounds();
  }

  /**
   * Find a layer selection state by its identifier.
   * @param id the layer selection state
   * @returns
   */
  function findLayer(id: string) {
    return layerSelections.find((l) => l.id === id);
  }

  /**
   * Toggle the visibility of a layer.
   * @param id the layer identifier
   */
  function applyLayerVisibility(id: string) {
    if (!map.value) return;
    const manager = getLayerManager(id);
    const layer = findLayer(id);
    if (manager && layer) {
      manager.setVisible(map.value, layer.visible);
    }
  }

  /**
   * Show only the features that pass the filter, on the visible layers.
   * @param keep whether a feature shows, from its properties
   */
  function applyFilters(keep: FeatureFilter) {
    if (!map.value) return;
    layerSelections.map((layer) => {
      if (map.value && layer.visible) {
        const manager = getLayerManager(layer.id);
        if (manager) {
          manager.filter(map.value, keep);
        }
      }
    });
  }

  /** Start to download the layers' data before the map loads: `initLayers` uses it. */
  function prefetchLayers() {
    buildingsLayer.prefetch();
  }

  /**
   * Register the current map and initialize the layers for that map.
   * @param mapInstance the map instance
   * @param byCountry whether the map counts the buildings by country when it is zoomed out
   * @returns
   */
  async function initLayers(mapInstance: Map, byCountry = true) {
    map.value = mapInstance;
    buildingsLayer.byCountry = byCountry;
    return Promise.all(
      layerSelections.map((layer) => {
        const manager = getLayerManager(layer.id);
        if (!manager) return Promise.resolve();
        return manager
          .append(mapInstance)
          .then(() => applyLayerVisibility(layer.id));
      }),
    );
  }

  /**
   * Single out one climate zone on the map, or show them all again.
   * @param zone the code of the zone in the reader's scheme, as Cfb or 4A, or null
   */
  function highlightClimateZone(zone: string | null) {
    if (!map.value) return;
    const ashrae = useSettingsStore().climateScheme === 'ashrae';
    (ashrae ? ashraeZonesLayer : climateZonesLayer).highlight(map.value, zone);
  }

  /**
   * Get the layer manager by its identifier.
   * @param id the layer identifier
   * @returns
   */
  function getLayerManager(id: string) {
    return layerManagers.find((lm) => lm.getId() === id);
  }

  return {
    showMap,
    map,
    layerSelections,
    applyFilters,
    applyLayerVisibility,
    initLayers,
    prefetchLayers,
    getLayerManager,
    highlightClimateZone,
    findLayer,
    openStudy,
    shownBuildings,
    shownBounds,
  };
});
