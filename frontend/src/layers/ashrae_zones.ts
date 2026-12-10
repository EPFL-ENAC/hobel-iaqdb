import type { ExpressionSpecification, Map } from 'maplibre-gl';
import { LayerManager } from '@/layers/models';
import { baseUrl } from '@/boot/api';

const GEOJSON_URL = `${baseUrl}/map/ashrae-zones`;
const LAYER = 'ashrae-zones';
const OPACITY = 0.55;
/** the other zones while one is singled out */
const DIMMED_OPACITY = 0.12;
/** the buildings stay over the zones */
const BELOW = 'buildings-clusters-shadow';

/**
 * The colors of the ASHRAE 169 zones (#235): one hue per thermal number, from red (0, extremely hot) to purple
 * (8, subarctic); the dry zones (B) lighter, the marine ones (C) greener.
 */
export const ASHRAE_ZONE_COLORS: readonly { code: string; color: string }[] = [
  { code: '0A', color: '#b2182b' },
  { code: '0B', color: '#e58e95' },
  { code: '1A', color: '#d6452b' },
  { code: '1B', color: '#f0a896' },
  { code: '2A', color: '#ec8a1f' },
  { code: '2B', color: '#f7c78f' },
  { code: '3A', color: '#e0bb22' },
  { code: '3B', color: '#f2df9a' },
  { code: '3C', color: '#a6c64c' },
  { code: '4A', color: '#6aaf4f' },
  { code: '4B', color: '#bedcb0' },
  { code: '4C', color: '#2e8b57' },
  { code: '5A', color: '#3f9fc7' },
  { code: '5B', color: '#acd5e6' },
  { code: '5C', color: '#2a9d8f' },
  { code: '6A', color: '#2c6fb6' },
  { code: '6B', color: '#9bbbe0' },
  { code: '7', color: '#3b4cc0' },
  { code: '8', color: '#5e3c99' },
];

/** one color per thermal number, 0 to 8: the humid zone's, or the zone's own for 7 and 8 */
export const ASHRAE_GROUP_COLORS: readonly string[] = ['0A', '1A', '2A', '3A', '4A', '5A', '6A', '7', '8'].map(
  (code) => ASHRAE_ZONE_COLORS.find((zone) => zone.code === code)?.color ?? '#b3b3b3',
);

const FILL_COLOR = [
  'match',
  ['get', 'zone'],
  ...ASHRAE_ZONE_COLORS.flatMap(({ code, color }) => [code, color]),
  '#b3b3b3',
] as unknown as ExpressionSpecification;

/** The ASHRAE 169 zones as polygons from the backend, one feature per zone, colored by its code. */
export class AshraeZonesLayerManager extends LayerManager {
  getId(): string {
    return LAYER;
  }

  isDefaultVisible(): boolean {
    return false;
  }

  append(map: Map): Promise<void> {
    map.addSource(LAYER, { type: 'geojson', data: GEOJSON_URL });
    map.addLayer(
      {
        id: LAYER,
        type: 'fill',
        source: LAYER,
        paint: {
          'fill-color': FILL_COLOR,
          'fill-opacity': OPACITY,
          'fill-antialias': false,
        },
        layout: { visibility: 'none' },
      },
      map.getLayer(BELOW) ? BELOW : undefined,
    );
    return Promise.resolve();
  }

  setVisible(map: Map, visible: boolean): void {
    if (!map.getLayer(LAYER)) return;
    map.setLayoutProperty(LAYER, 'visibility', visible ? 'visible' : 'none');
    if (!visible) this.highlight(map, null);
  }

  /**
   * Single out one zone on the map: the zone in full color, the others faint. No zone shows them all again.
   * @param zone the ASHRAE code of the zone, as 4A
   */
  highlight(map: Map, zone: string | null): void {
    if (!map.getLayer(LAYER)) return;
    map.setPaintProperty(
      LAYER,
      'fill-opacity',
      zone ? ['case', ['==', ['get', 'zone'], zone], 0.85, DIMMED_OPACITY] : OPACITY,
    );
  }

  /** The zones cover the world: no filter applies. */
  filter(): void {
    return;
  }
}
