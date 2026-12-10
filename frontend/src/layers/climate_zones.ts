import { addProtocol, type Map, type RasterTileSource } from 'maplibre-gl';
import { LayerManager } from '@/layers/models';

const VERSION = '2024-07-01T14:54';
const CDN_URL = `https://enacit4r-cdn.epfl.ch/iaq/${VERSION}/koppen_geiger/1991_2020`;
//const CDN_URL = 'https://enacit4r-cdn.epfl.ch/iaqdb/tiles/koppen_geiger/1991_2020';

/**
 * The colors of the Köppen-Geiger tiles, by zone: the palette of Beck et al. (2023), the source of the tiles. The
 * legend shows these colors, and a zone of the legend is found on a tile by its color.
 */
export const CLIMATE_ZONE_COLORS: readonly { code: string; rgb: readonly [number, number, number] }[] = [
  { code: 'Af', rgb: [0, 0, 255] },
  { code: 'Am', rgb: [0, 120, 255] },
  { code: 'Aw', rgb: [70, 170, 250] },
  { code: 'BWh', rgb: [255, 0, 0] },
  { code: 'BWk', rgb: [255, 150, 150] },
  { code: 'BSh', rgb: [245, 165, 0] },
  { code: 'BSk', rgb: [255, 220, 100] },
  { code: 'Csa', rgb: [255, 255, 0] },
  { code: 'Csb', rgb: [200, 200, 0] },
  { code: 'Csc', rgb: [150, 150, 0] },
  { code: 'Cwa', rgb: [150, 255, 150] },
  { code: 'Cwb', rgb: [100, 200, 100] },
  { code: 'Cwc', rgb: [50, 150, 50] },
  { code: 'Cfa', rgb: [200, 255, 80] },
  { code: 'Cfb', rgb: [100, 255, 80] },
  { code: 'Cfc', rgb: [50, 200, 0] },
  { code: 'Dsa', rgb: [255, 0, 255] },
  { code: 'Dsb', rgb: [200, 0, 200] },
  { code: 'Dsc', rgb: [150, 50, 150] },
  { code: 'Dsd', rgb: [150, 100, 150] },
  { code: 'Dwa', rgb: [170, 175, 255] },
  { code: 'Dwb', rgb: [90, 120, 220] },
  { code: 'Dwc', rgb: [75, 80, 180] },
  { code: 'Dwd', rgb: [50, 0, 135] },
  { code: 'Dfa', rgb: [0, 255, 255] },
  { code: 'Dfb', rgb: [55, 200, 255] },
  { code: 'Dfc', rgb: [0, 125, 125] },
  { code: 'Dfd', rgb: [0, 70, 95] },
  { code: 'ET', rgb: [178, 178, 178] },
  { code: 'EF', rgb: [102, 102, 102] },
];

const OPACITY = 0.7;
/** The other zones, while one zone is singled out: faint, so the place of the zone on the globe still reads. */
const DIMMED_OPACITY = 0.15;
const HIGHLIGHT = 'climate-zones-highlight';
const PROTOCOL = 'climate-zone';

/** The zone of each color met on the tiles: the palette color nearest to it, as tiles carry a few blended pixels. */
const zoneOfColor = new globalThis.Map<number, string>();

function zoneOf(r: number, g: number, b: number): string {
  const key = (r << 16) | (g << 8) | b;
  let zone = zoneOfColor.get(key);
  if (zone === undefined) {
    let best = Infinity;
    for (const { code, rgb } of CLIMATE_ZONE_COLORS) {
      const distance = (r - rgb[0]) ** 2 + (g - rgb[1]) ** 2 + (b - rgb[2]) ** 2;
      if (distance < best) {
        best = distance;
        zone = code;
      }
    }
    zoneOfColor.set(key, zone ?? '');
  }
  return zone ?? '';
}

/**
 * The tiles of one zone: climate-zone://<zone>/<z>/<x>/<y> loads the tile from the CDN and keeps only the pixels of
 * that zone, the others made transparent.
 */
addProtocol(PROTOCOL, async (params, abortController) => {
  const [zone, ...tile] = params.url.slice(`${PROTOCOL}://`.length).split('/');
  const response = await fetch(`${CDN_URL}/${tile.join('/')}.png`, { signal: abortController.signal });
  if (!response.ok) throw new Error(`Climate zones tile: ${response.status} ${response.statusText}`);
  const image = await createImageBitmap(await response.blob());
  const canvas = new OffscreenCanvas(image.width, image.height);
  const context = canvas.getContext('2d', { willReadFrequently: true });
  if (!context) throw new Error('Climate zones tile: no 2D canvas');
  context.drawImage(image, 0, 0);
  image.close();
  const pixels = context.getImageData(0, 0, canvas.width, canvas.height);
  const data = pixels.data;
  for (let i = 0; i < data.length; i += 4) {
    if (data[i + 3] && zoneOf(data[i] ?? 0, data[i + 1] ?? 0, data[i + 2] ?? 0) !== zone) data[i + 3] = 0;
  }
  return { data: await createImageBitmap(pixels) };
});

export class ClimateZonesLayerManager extends LayerManager {
  getId(): string {
    return 'climate-zones';
  }

  isDefaultVisible(): boolean {
    return false;
  }

  append(map: Map): Promise<void> {
    // map.addSource('climate-zones', {
    //   type: 'vector',
    //   url: 'http://localhost:3000/koppen_geiger_0p1'
    // });

    // map.addLayer({
    //   id: 'climate-zones',
    //   type: 'fill',
    //   source: 'climate-zones',
    //   'source-layer': 'koppen_geiger_0p1',
    //   minzoom: 0,
    //   maxzoom: 22,
    //   paint: {
    //     'fill-color': [
    //         'interpolate',
    //         ['linear'],
    //         ['get', 'id'],
    //         1, '#0000fe',
    //         2, '#0077fe',
    //         3, '#46aafa',
    //         4, '#ff0000',
    //         5, '#ff9696',
    //         6, '#f4a400',
    //         7, '#fedb63',
    //         8, '#ffff00',
    //         9, '#c8c800',
    //         10, '#959500',
    //         11, '#96ff96',
    //         12, '#63c763',
    //         13, '#319531',
    //         14, '#c8ff50',
    //         15, '#63fe31',
    //         16, '#32c800',
    //         17, '#fe00fe',
    //         18, '#c800c8',
    //         19, '#963196',
    //         20, '#966496',
    //         21, '#aaafff',
    //         22, '#5977db',
    //         23, '#4b50b4',
    //         24, '#320087',
    //         25, '#00ffff',
    //         26, '#37c8ff',
    //         27, '#007d7d',
    //         28, '#00455e',
    //         29, '#b3b3b3',
    //         30, '#656565',
    //     ],
    //     'fill-outline-color': '#987db7',
    //     'fill-opacity': 0.7
    //   },
    //   layout: {
    //     visibility: 'none'
    //   }
    // });

    map.addSource('climate-zones', {
      type: 'raster',
      tiles: [`${CDN_URL}/{z}/{x}/{y}.png`],
      tileSize: 256,
      minzoom: 0,
      maxzoom: 7,
    });

    map.addLayer({
      id: 'climate-zones',
      type: 'raster',
      source: 'climate-zones',
      minzoom: 0,
      maxzoom: 22,
      paint: {
        'raster-opacity': OPACITY,
      },
      layout: {
        visibility: 'none',
      },
    });

    // the zone singled out, over the others: its tiles come through the protocol above, once a zone is given
    map.addSource(HIGHLIGHT, {
      type: 'raster',
      tiles: [`${PROTOCOL}://none/{z}/{x}/{y}`],
      tileSize: 256,
      minzoom: 0,
      maxzoom: 7,
    });
    map.addLayer({
      id: HIGHLIGHT,
      type: 'raster',
      source: HIGHLIGHT,
      minzoom: 0,
      maxzoom: 22,
      paint: {
        'raster-opacity': 0.9,
        'raster-fade-duration': 0,
      },
      layout: {
        visibility: 'none',
      },
    });
    return Promise.resolve();
  }

  setVisible(map: Map, visible: boolean): void {
    const visibility = visible ? 'visible' : 'none';
    map.setLayoutProperty('climate-zones', 'visibility', visibility);
    if (!visible) this.highlight(map, null);
  }

  /**
   * Single out one zone on the map: the zone in full color, the others faint. No zone shows them all again.
   * @param zone the Köppen-Geiger code of the zone, as Cfb
   */
  highlight(map: Map, zone: string | null): void {
    if (!map.getLayer(HIGHLIGHT)) return;
    if (zone) {
      map.getSource<RasterTileSource>(HIGHLIGHT)?.setTiles([`${PROTOCOL}://${zone}/{z}/{x}/{y}`]);
      map.setLayoutProperty(HIGHLIGHT, 'visibility', 'visible');
      map.setPaintProperty('climate-zones', 'raster-opacity', DIMMED_OPACITY);
    } else {
      map.setLayoutProperty(HIGHLIGHT, 'visibility', 'none');
      map.setPaintProperty('climate-zones', 'raster-opacity', OPACITY);
    }
  }

  /** The zones cover the world: no filter applies. */
  filter(): void {
    return;
  }
}
