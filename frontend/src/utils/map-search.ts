import '@maplibre/maplibre-gl-geocoder/dist/maplibre-gl-geocoder.css';
import MaplibreGeocoder, {
  type CarmenGeojsonFeature,
  type MaplibreGeocoderFeatureResults,
} from '@maplibre/maplibre-gl-geocoder';
import type { Feature } from 'geojson';
import type { FitBoundsOptions } from 'maplibre-gl';
import { t } from '@/boot/i18n';
import { escapeHtml, foldText } from '@/utils/strings';
import { countryLabel } from '@/utils/options';

/** What a map search result stands for. */
export type MapSearchKind = 'study' | 'city' | 'country';

/** The properties of a map search result. */
export interface MapSearchHit {
  kind: MapSearchKind;
  /** the study identifier, for a study */
  studyId?: string;
  /** the second line of the result, under its name */
  details: string;
}

interface Group {
  kind: MapSearchKind;
  label: string;
  studyId?: string;
  /** the country name, for a city: none when its buildings have no country */
  country?: string | undefined;
  studies: Set<string>;
  countries: Set<string>;
  buildings: number;
  bbox: [number, number, number, number];
}

const KIND_ORDER: MapSearchKind[] = ['country', 'city', 'study'];

/** 0 when the name starts with the query, 1 when a word does, 2 when it holds it, null when it does not. */
function matchRank(label: string, needle: string): number | null {
  const folded = foldText(label);
  if (folded.startsWith(needle)) return 0;
  const at = folded.indexOf(needle);
  if (at < 0) return null;
  return /[\s\-_(/,.']/.test(folded.charAt(at - 1)) ? 1 : 2;
}

function details(group: Group): string {
  const studies = t('studies_with_count', group.studies.size);
  const buildings = t('buildings_with_count', group.buildings);
  if (group.kind === 'study') {
    const countries = [...group.countries].sort();
    const shown = countries.length > 3 ? [...countries.slice(0, 3), `+${countries.length - 3}`] : countries;
    return [t('map_search.study'), shown.join(', '), buildings].filter(Boolean).join(' · ');
  }
  if (group.kind === 'city')
    return [t('map_search.city'), group.country, studies, buildings].filter(Boolean).join(' · ');
  return [t('map_search.country'), studies, buildings].join(' · ');
}

/**
 * Find the studies, cities and countries of the buildings whose name holds the query.
 * @param features the building features the map shows
 * @param query the text the user typed
 * @param limit the most results to return
 * @returns the results, best match first, each with the bounding box of its buildings
 */
export function searchBuildings(features: Feature[], query: string, limit: number): CarmenGeojsonFeature[] {
  const needle = foldText(query.trim());
  if (!needle) return [];

  const groups = new Map<string, Group>();
  const add = (
    key: string,
    init: Omit<Group, 'studies' | 'countries' | 'buildings' | 'bbox'>,
    lng: number,
    lat: number,
    studyId: string,
    country: string | undefined,
  ) => {
    let group = groups.get(key);
    if (!group) {
      group = { ...init, studies: new Set(), countries: new Set(), buildings: 0, bbox: [lng, lat, lng, lat] };
      groups.set(key, group);
    }
    group.studies.add(studyId);
    if (country) group.countries.add(country);
    group.buildings += 1;
    group.bbox = [
      Math.min(group.bbox[0], lng),
      Math.min(group.bbox[1], lat),
      Math.max(group.bbox[2], lng),
      Math.max(group.bbox[3], lat),
    ];
  };

  for (const feature of features) {
    if (feature.geometry?.type !== 'Point' || !feature.properties) continue;
    const [lng, lat] = feature.geometry.coordinates as [number, number];
    const { study_id: studyId, study_name: studyName, city, country: code } = feature.properties;
    // a building may have no country: it then adds none to its study's or its city's details
    const country = code ? countryLabel(code) : undefined;
    add(`study:${studyId}`, { kind: 'study', label: studyName || studyId, studyId }, lng, lat, studyId, country);
    if (city) add(`city:${code}:${foldText(city)}`, { kind: 'city', label: city, country }, lng, lat, studyId, country);
    if (country) add(`country:${code}`, { kind: 'country', label: country }, lng, lat, studyId, country);
  }

  const matches: { group: Group; rank: number }[] = [];
  for (const group of groups.values()) {
    // a study also answers to its identifier, as the catalog lists it
    const rank =
      matchRank(group.label, needle) ?? (group.studyId && foldText(group.studyId).includes(needle) ? 3 : null);
    if (rank !== null) matches.push({ group, rank });
  }
  matches.sort(
    (a, b) =>
      a.rank - b.rank ||
      KIND_ORDER.indexOf(a.group.kind) - KIND_ORDER.indexOf(b.group.kind) ||
      b.group.buildings - a.group.buildings ||
      a.group.label.localeCompare(b.group.label),
  );

  return matches.slice(0, limit).map(({ group }) => {
    const [west, south, east, north] = group.bbox;
    const center: [number, number] = [(west + east) / 2, (south + north) / 2];
    const hit: MapSearchHit = {
      kind: group.kind,
      details: details(group),
      ...(group.studyId ? { studyId: group.studyId } : {}),
    };
    return {
      type: 'Feature',
      id: `${group.kind}:${group.studyId ?? group.label}:${group.country ?? ''}`,
      geometry: { type: 'Point', coordinates: center },
      properties: hit,
      text: group.label,
      place_name: group.label,
      place_type: [group.kind],
      bbox: group.bbox,
      center,
    };
  });
}

const LIMIT = 8;

/**
 * How the map moves to a result. Each result has a bounding box, so the geocoder hands these options to the map's
 * fitBounds, though it types them as flyTo's. A result of one building, or of buildings at one point (geocoded from
 * their city), has a box of no area: the map would zoom in as far as it goes. It stops at 15, a street's scale, where
 * the buildings still cluster.
 */
const FIT_RESULT: FitBoundsOptions = { padding: 40, maxZoom: 15 };

/** The study, city or country a result names, and what it holds, on two lines. */
function renderResult(item: CarmenGeojsonFeature | { text: string }): string {
  const hit = 'properties' in item ? (item.properties as MapSearchHit | null) : null;
  return (
    '<div class="maplibregl-ctrl-geocoder--result"><div style="min-width: 0">' +
    `<div class="maplibregl-ctrl-geocoder--result-title">${escapeHtml(item.text)}</div>` +
    `<div class="maplibregl-ctrl-geocoder--result-address">${escapeHtml(hit?.details ?? '')}</div>` +
    '</div></div>'
  );
}

/**
 * A map search box over the buildings the map shows: it finds studies, cities and countries,
 * and choosing one fits the map to its buildings.
 * @param shownBuildings the building features the map shows now
 * @param onResult what to do once the map moved to a result
 * @returns the control, to add to the map
 */
export function createMapSearch(
  shownBuildings: () => Feature[],
  onResult: (hit: MapSearchHit) => void,
): MaplibreGeocoder {
  const noRemoteSearch = {
    forwardGeocode: () =>
      Promise.resolve({ type: 'FeatureCollection', features: [] } as MaplibreGeocoderFeatureResults),
  };
  const control = new MaplibreGeocoder(noRemoteSearch, {
    localGeocoder: (query) => searchBuildings(shownBuildings(), query, LIMIT),
    localGeocoderOnly: true,
    showResultsWhileTyping: true,
    limit: LIMIT,
    placeholder: t('map_search.placeholder'),
    render: renderResult,
    flyTo: FIT_RESULT,
    marker: false,
    showResultMarkers: false,
    enableEventLogging: false,
  });
  control.on('result', ({ result }) => {
    const hit = result.properties as MapSearchHit | null;
    if (hit) onResult(hit);
  });
  return control;
}
