import type { Map } from 'maplibre-gl';
import type { GeoJsonProperties } from 'geojson';

/** Whether a feature of a layer shows, from its properties. */
export type FeatureFilter = (properties: GeoJsonProperties) => boolean;

export abstract class LayerManager {
  /**
   * Get the identifier of the managed layer.
   */
  abstract getId(): string;

  /**
   * Add the layer to the map.
   */
  abstract append(map: Map): Promise<void>;

  /**
   * Set the visibility of the layer.
   */
  abstract setVisible(map: Map, visible: boolean): void;

  /**
   * Filter the layer.
   */
  abstract filter(map: Map, keep: FeatureFilter): void;
}
