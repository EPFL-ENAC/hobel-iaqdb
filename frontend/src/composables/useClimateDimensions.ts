/**
 * The Explore dimensions of the climate scheme the reader picked (#235):
 * Köppen-Geiger groups (A to E) and zones, or ASHRAE 169 thermal numbers
 * (0 to 8) and zones. A chart asks for these keys, never for one scheme.
 */
import type { ClimateScheme } from '@/stores/settings';

export const CLIMATE_DIMENSIONS = {
  koppen: { group: 'climate_group', zone: 'climate_zone' },
  ashrae: { group: 'ashrae_group', zone: 'ashrae_zone' },
} as const satisfies Record<ClimateScheme, { group: string; zone: string }>;

/** the same level in the other scheme: climate_group <-> ashrae_group */
const COUNTERPART: Record<string, string> = {
  climate_group: 'ashrae_group',
  ashrae_group: 'climate_group',
  climate_zone: 'ashrae_zone',
  ashrae_zone: 'climate_zone',
};

/** A climate key in the scheme, any other key as it is. */
export function inScheme(key: string, scheme: ClimateScheme): string {
  const other = COUNTERPART[key];
  if (!other) return key;
  const own: readonly string[] = Object.values(CLIMATE_DIMENSIONS[scheme]);
  return own.includes(key) ? key : other;
}

export function useClimateDimensions() {
  const settingsStore = useSettingsStore();
  const scheme = computed(() => settingsStore.climateScheme);
  const dimensions = computed(() => CLIMATE_DIMENSIONS[scheme.value]);
  /** a path or list of keys, its climate keys in the scheme */
  const inActive = (keys: readonly string[]) => keys.map((key) => inScheme(key, scheme.value));
  return { scheme, dimensions, inActive };
}
