<template>
  <!-- the spinner covers the map, in its center, until the map has loaded: Quasar classes, the app has no Tailwind -->
  <div class="relative-position">
    <div v-if="loading" class="maplibre-map__loading absolute-full flex flex-center">
      <q-spinner-dots color="primary" size="100px" />
    </div>
    <div id="maplibre-map" :style="`height: ${height}; width: ${width};`" />
  </div>
</template>

<script setup lang="ts">
import 'maplibre-gl/dist/maplibre-gl.css';
import {
  AttributionControl,
  FullscreenControl,
  GeolocateControl,
  type LngLatBoundsLike,
  Map,
  type MapMouseEvent,
  NavigationControl,
  ScaleControl,
  setWorkerUrl,
  type StyleSpecification,
} from 'maplibre-gl';
import maplibreWorkerUrl from 'maplibre-gl/dist/maplibre-gl-worker.mjs?worker&url';
import { DivControl } from '@/utils/control';

interface Props {
  styleSpec?: string | StyleSpecification | undefined;
  center?: [number, number];
  zoom?: number;
  // a box to open the map on, in place of the center and the zoom
  bounds?: LngLatBoundsLike | undefined;
  minZoom?: number;
  maxZoom?: number;
  position?: boolean | string | undefined;
  attribution?: string;
  height?: string;
  width?: string;
  navigation?: boolean;
}
const props = withDefaults(defineProps<Props>(), {
  styleSpec: '/style.json',
  center: () => [6.5667, 46.5197], // Default to EPFL location
  zoom: 12,
  bounds: undefined,
  minZoom: 0,
  maxZoom: 22,
  position: false,
  height: '100%',
  width: '100%',
});

const emit = defineEmits(['map:loaded', 'map:click']);

// maplibre-gl v6 ships its worker as a separate ESM file; under a bundler the
// URL cannot be inferred from import.meta.url, so it must be set explicitly.
// https://maplibre.org/maplibre-gl-js/docs/#installation
setWorkerUrl(maplibreWorkerUrl);

const DEFAULT_ATTRIBUTION =
  '&copy; <a href="https://www.openstreetmap.org/copyright" target="_blank">OpenStreetMap</a>, <a href="https://www.epfl.ch/" target="_blank">EPFL</a>';

const loading = ref(true);

let map: Map | undefined = undefined;

onMounted(() => {
  map = new Map({
    container: 'maplibre-map',
    style: props.styleSpec || '/style.json',
    center: props.center,
    zoom: props.zoom,
    ...(props.bounds ? { bounds: props.bounds, fitBoundsOptions: { padding: 40 } } : {}),
    minZoom: props.minZoom,
    maxZoom: props.maxZoom,
    attributionControl: false,
  });

  map.addControl(new NavigationControl());
  map.addControl(new GeolocateControl({}));
  map.addControl(new ScaleControl());
  map.addControl(new FullscreenControl());

  map.addControl(
    new AttributionControl({
      compact: true,
      customAttribution: props.attribution || DEFAULT_ATTRIBUTION,
    }),
  );

  map.on('click', (event: MapMouseEvent) => {
    emit('map:click', event, map);
  });

  if (props.position === true || props.position === 'true') {
    const positionControl = new DivControl({ id: 'map-position' });
    map.addControl(positionControl, 'bottom-left');
    map.on('mousemove', function (event: MapMouseEvent) {
      if (positionControl.container) {
        positionControl.container.innerHTML = `Lat/Lon: (${event.lngLat.lat.toFixed(4)}; ${event.lngLat.lng.toFixed(4)})`;
      }
    });
    map.on('mouseout', function () {
      if (positionControl.container) {
        positionControl.container.innerHTML = '';
      }
    });
  }

  void map.once('load', () => {
    emit('map:loaded', map);
    loading.value = false;
  });
});
</script>

<style scoped>
.maplibre-map__loading {
  z-index: 1;
  background: rgba(255, 255, 255, 0.9);
}
</style>
