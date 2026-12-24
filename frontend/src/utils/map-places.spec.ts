import type { Feature } from 'geojson';
import { describe, expect, it } from 'vitest';
import { COUNTRY_CENTERS } from './country-centers';
import { distanceKm, groupBuildings, locateBuildings, type Position } from './map-places';

const NAMES: Record<string, string> = { CH: 'Switzerland', IE: 'Ireland', SG: 'Singapore' };
const nameOf = (code: string) => NAMES[code] ?? code;
const CENTERS: Record<string, Position> = { CH: [8.2, 46.8], IE: [-8, 53.2] };

function building(country: string | null, city: string | null, point?: Position): Feature {
  return {
    type: 'Feature',
    geometry: point ? { type: 'Point', coordinates: point } : null,
    properties: { country, city },
  } as unknown as Feature;
}

function marksOf(all: Feature[], shown = all) {
  const marks = groupBuildings(shown, locateBuildings(all, nameOf), CENTERS, nameOf);
  return marks.map(({ kind, name, position, buildings }) => ({ kind, name, position, count: buildings.length }));
}

describe('map places', () => {
  it('counts a city once, at the point most of its buildings share', () => {
    const marks = marksOf([
      building('CH', 'Zürich', [8.5, 47.3]),
      building('CH', 'zurich', [8.54, 47.37]),
      building('CH', 'Zürich ', [8.54, 47.37]),
    ]);
    expect(marks.filter((m) => m.kind === 'place')).toEqual([
      { kind: 'place', name: 'Zürich', position: [8.54, 47.37], count: 3 },
    ]);
  });

  it('puts a building without coordinates in its city when another building locates it', () => {
    const marks = marksOf([building('CH', 'Bulle', [7.06, 46.6]), building('CH', 'Bulle')]);
    expect(marks.find((m) => m.kind === 'place')?.count).toBe(2);
    expect(marks.some((m) => m.kind === 'gap')).toBe(false);
  });

  it('counts the rest in the country only, and the parts add up to the country', () => {
    const marks = marksOf([
      building('CH', 'Bulle', [7.06, 46.6]),
      building('CH', 'Switzerland', [8.22, 46.81]),
      building('CH', 'Location withheld'),
      building('CH', null),
    ]);
    const count = (kind: string) => marks.filter((m) => m.kind === kind).reduce((sum, m) => sum + m.count, 0);
    expect([count('country'), count('place'), count('gap')]).toEqual([4, 1, 3]);
  });

  it('takes the name of a city-state as a city', () => {
    const marks = marksOf([building('SG', 'Singapore', [103.85, 1.29]), building('SG', 'Singapore')]);
    expect(marks).toEqual([{ kind: 'place', name: 'Singapore', position: [103.85, 1.29], count: 2 }]);
  });

  it('separates two cities with the same name in one country, and keeps the stray points of one city', () => {
    const marks = marksOf([
      building('US', 'Portland', [-70.26, 43.66]),
      building('US', 'Portland', [-122.68, 45.52]),
      building('US', 'Portland', [-122.68, 45.52]),
      // about 70 km from Portland, Oregon
      building('US', 'Portland', [-123.03, 44.94]),
      building('US', 'Portland'),
    ]);
    expect(marks).toEqual([
      { kind: 'place', name: 'Portland', position: [-70.26, 43.66], count: 1 },
      { kind: 'place', name: 'Portland', position: [-122.68, 45.52], count: 4 },
    ]);
  });

  it('has a center for the territories that the shapes count in another country', () => {
    const territories = ['BQ', 'BV', 'CC', 'CX', 'GF', 'GP', 'MQ', 'RE', 'SJ', 'YT'];
    expect(territories.filter((code) => !COUNTRY_CENTERS[code])).toEqual([]);
  });

  it('merges buildings without a city by distance on the ground', () => {
    const marks = marksOf([
      // about 7 km from Bulle: it joins the city
      building('CH', null, [7.06, 46.66]),
      building('CH', 'Bulle', [7.06, 46.6]),
      // far from every city, and near each other: one place without a name
      building('IE', 'Unknown', [-9.2, 51.5]),
      building('IE', null, [-9.25, 51.52]),
      // too far from them
      building('IE', null, [-6.25, 53.35]),
    ]);
    expect(marks.filter((m) => m.kind === 'place').map((m) => [m.name, m.count])).toEqual([
      ['Bulle', 2],
      [null, 2],
      [null, 1],
    ]);
  });

  it('keeps a place where it is when a filter removes buildings', () => {
    const all = [
      building('CH', 'Bulle', [7, 46.6]),
      building('CH', 'Bulle', [7.06, 46.6]),
      building('CH', 'Bulle', [7.06, 46.6]),
    ];
    expect(marksOf(all, all.slice(0, 1)).find((m) => m.kind === 'place')?.position).toEqual([7.06, 46.6]);
  });

  it('leaves out a building without a place and without a country', () => {
    expect(marksOf([building(null, null)])).toEqual([]);
  });

  it('measures distances on the ground', () => {
    // Lausanne to Geneva
    expect(distanceKm([6.63, 46.52], [6.14, 46.2])).toBeCloseTo(51.7, 0);
  });
});
