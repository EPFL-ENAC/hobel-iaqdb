import type { Feature } from 'geojson';
import { foldText } from './strings';

export type Position = [number, number];

/** What a mark of the map stands for: a country, a place, or a country's buildings without a more precise location. */
export type MarkKind = 'country' | 'place' | 'gap';

/** One mark of the map and the buildings it counts. */
export interface Mark {
  id: string;
  kind: MarkKind;
  /** the country's name, or the city's: null for a place whose buildings give no city */
  name: string | null;
  /** the country code, '' when the buildings give none */
  country: string;
  position: Position;
  buildings: Feature[];
}

/** Where the map counts a building: its place, or null when only its country is known. */
export interface Location {
  country: string;
  place: Place | null;
}

interface Place {
  id: string;
  name: string | null;
  country: string;
  position: Position;
}

/** A building without a city joins the nearest place of its country within this distance on the ground, in km. */
export const MERGE_DISTANCE_KM = 25;

/**
 * Points of one city name in one country that are farther apart than this, in km, are two cities, as Portland in Oregon
 * and in Maine. Nearer ones are stray points of one city.
 */
export const SAME_CITY_KM = 200;

/** Values of the city field that name no city. The name of the building's own country is one too, but for CITY_STATES. */
const NO_CITY = new Set(['', 'unknown', 'not reported', 'na', 'n/a', 'none']);

/** The countries with a city of the same name: Djibouti, Gibraltar, Luxembourg, Monaco, San Marino, Singapore. */
const CITY_STATES = new Set(['DJ', 'GI', 'LU', 'MC', 'SM', 'SG']);

const EARTH_RADIUS_KM = 6371;

export function distanceKm([lng1, lat1]: Position, [lng2, lat2]: Position): number {
  const rad = Math.PI / 180;
  const a =
    Math.sin(((lat2 - lat1) * rad) / 2) ** 2 +
    Math.cos(lat1 * rad) * Math.cos(lat2 * rad) * Math.sin(((lng2 - lng1) * rad) / 2) ** 2;
  return 2 * EARTH_RADIUS_KM * Math.asin(Math.min(1, Math.sqrt(a)));
}

function pointOf(feature: Feature): Position | null {
  return feature.geometry?.type === 'Point' ? (feature.geometry.coordinates as Position) : null;
}

/**
 * The positions of the cities that share a name, the one with the most buildings first. Each is the point that most of
 * its buildings share: a city keeps its place when one of its buildings is far off.
 */
function cityPositions(points: Position[]): Position[] {
  const counts = new Map<string, { point: Position; count: number }>();
  for (const point of points) {
    const entry = counts.get(point.join()) ?? { point, count: 0 };
    entry.count += 1;
    counts.set(point.join(), entry);
  }
  const cities: { position: Position; count: number }[] = [];
  for (const { point, count } of [...counts.values()].sort((a, b) => b.count - a.count)) {
    const city = cities.find(({ position }) => distanceKm(point, position) <= SAME_CITY_KM);
    if (city) city.count += count;
    else cities.push({ position: point, count });
  }
  return cities.sort((a, b) => b.count - a.count).map(({ position }) => position);
}

/** The place nearest to a point, null when none is within the distance, in km. */
function nearestPlace(point: Position, places: Place[], within = Infinity): Place | null {
  let nearest: Place | null = null;
  let nearestDistance = within;
  for (const place of places) {
    const distance = distanceKm(point, place.position);
    if (distance <= nearestDistance) {
      nearest = place;
      nearestDistance = distance;
    }
  }
  return nearest;
}

/**
 * Find the place of each building. The buildings of one city are one place, also those without coordinates when another
 * building locates the city (the largest one, when several cities share the name). A building with coordinates and no
 * city joins the nearest place of its country, or makes a place without a name. The others have only their country.
 * @param features all the buildings, so that a filter does not move the places
 * @param countryName the name of a country, from its code
 */
export function locateBuildings(features: Feature[], countryName: (code: string) => string): Map<Feature, Location> {
  const locations = new Map<Feature, Location>();
  const cities = new Map<string, { name: string; country: string; points: Position[]; buildings: Feature[] }>();
  const unnamed: Feature[] = [];

  for (const feature of features) {
    const country: string = feature.properties?.['country'] ?? '';
    const city = String(feature.properties?.['city'] ?? '').trim();
    const folded = foldText(city);
    const point = pointOf(feature);
    locations.set(feature, { country, place: null });
    if (NO_CITY.has(folded)) {
      if (point) unnamed.push(feature);
    } else if (country && !CITY_STATES.has(country) && folded === foldText(countryName(country))) {
      // "Switzerland" as a city comes with the middle of the country: this is no location
    } else {
      const key = `${country}:${folded}`;
      let entry = cities.get(key);
      if (!entry) cities.set(key, (entry = { name: city, country, points: [], buildings: [] }));
      if (point) entry.points.push(point);
      entry.buildings.push(feature);
    }
  }

  const places: Place[] = [];
  for (const [key, { name, country, points, buildings }] of cities) {
    if (!points.length) continue;
    const cityPlaces = cityPositions(points).map((position, index): Place => ({
      id: index ? `place:${key}@${position.join()}` : `place:${key}`,
      name,
      country,
      position,
    }));
    places.push(...cityPlaces);
    for (const feature of buildings) {
      const point = pointOf(feature);
      const place = (point && nearestPlace(point, cityPlaces)) ?? cityPlaces[0]!;
      locations.set(feature, { country, place });
    }
  }

  for (const feature of unnamed) {
    const { country } = locations.get(feature)!;
    const point = pointOf(feature)!;
    let nearest = nearestPlace(
      point,
      places.filter((place) => place.country === country),
      MERGE_DISTANCE_KM,
    );
    if (!nearest) {
      nearest = { id: `place:${country}:@${point.join()}`, name: null, country, position: point };
      places.push(nearest);
    }
    locations.set(feature, { country, place: nearest });
  }
  return locations;
}

/**
 * Group buildings into the marks of the map. The places and the gap of a country add up to its country mark. A building
 * without a place and without a known country has no mark.
 * @param buildings the buildings to show
 * @param locations the place of each building, from `locateBuildings`
 * @param centers the middle of each country, by code
 * @param countryName the name of a country, from its code
 */
export function groupBuildings(
  buildings: Feature[],
  locations: Map<Feature, Location>,
  centers: Readonly<Record<string, Position>>,
  countryName: (code: string) => string,
): Mark[] {
  const marks = new Map<string, Mark>();
  const add = (mark: Omit<Mark, 'buildings'>, building: Feature) => {
    let entry = marks.get(mark.id);
    if (!entry) marks.set(mark.id, (entry = { ...mark, buildings: [] }));
    entry.buildings.push(building);
  };
  for (const building of buildings) {
    const location = locations.get(building);
    if (!location) continue;
    const { country, place } = location;
    if (place) add({ ...place, kind: 'place' }, building);
    const position = centers[country];
    if (!position) continue;
    const name = countryName(country);
    add({ id: `country:${country}`, kind: 'country', name, country, position }, building);
    if (!place) add({ id: `gap:${country}`, kind: 'gap', name, country, position }, building);
  }
  return [...marks.values()];
}
