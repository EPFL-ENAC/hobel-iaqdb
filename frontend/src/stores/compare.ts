/**
 * "Compare my data" (#234, backend/docs/234-compare-my-data.md): the reader's
 * own file, read in the browser. The store lives in memory only. It has no
 * `persist` option, and nothing goes to localStorage, IndexedDB or a cookie:
 * a reload of the page discards the data. No request carries a value of it.
 */
import { defineStore } from 'pinia';
import {
  aboveOf,
  levelsOf,
  patternLevels,
  pooledMeans,
  spaceMean,
  type Above,
  type Grain,
  type Levels,
  type PatternKey,
  type Window,
} from '@/utils/compare/levels';
import type { FileMapping, Hemisphere, SeriesData } from '@/utils/compare/parse';

export const useCompareStore = defineStore('compare', () => {
  /** the file, kept to read it again with other columns */
  const file = shallowRef<File | null>(null);
  const mapping = shallowRef<FileMapping | null>(null);
  /** the hourly sums of each mapped column, with its bins */
  const series = shallowRef<SeriesData[]>([]);
  const hemisphere = ref<Hemisphere>('north');
  /** the dialog is open, on its first step or on the columns */
  const dialog = ref<'file' | 'columns' | null>(null);

  /** the series with at least one reading */
  const loadedSeries = computed(() => series.value.filter((s) => s.hours.length > 0));
  const active = computed(() => loadedSeries.value.length > 0);
  /** the pollutants of the file, in the order of its columns */
  const parameters = computed(() => [...new Set(loadedSeries.value.map((s) => s.parameter))]);

  /** the first and the last hour of the file, in ms, wall clock as UTC */
  const period = computed<[number, number] | null>(() => {
    const hours = loadedSeries.value.flatMap((s) => [s.hours[0]![0], s.hours[s.hours.length - 1]![0]]);
    return hours.length ? [Math.min(...hours), Math.max(...hours)] : null;
  });

  function set(value: { file: File; mapping: FileMapping; series: SeriesData[]; hemisphere: Hemisphere }): void {
    file.value = value.file;
    mapping.value = value.mapping;
    series.value = value.series;
    hemisphere.value = value.hemisphere;
  }

  function clear(): void {
    file.value = null;
    mapping.value = null;
    series.value = [];
    hemisphere.value = 'north';
  }

  function has(parameter: string | null | undefined): boolean {
    return !!parameter && parameters.value.includes(parameter);
  }

  /** the series of a pollutant with readings: the spaces of the file */
  function seriesOf(parameter: string): SeriesData[] {
    return loadedSeries.value.filter((s) => s.parameter === parameter);
  }

  /** agg=stats of the file at a grain */
  function levels(parameter: string, grain: Grain): Levels | null {
    return levelsOf(pooledMeans(loadedSeries.value, parameter, grain));
  }

  /** agg=exceedance of the file at a grain */
  function above(parameter: string, grain: Grain, threshold: number): Above | null {
    return aboveOf(pooledMeans(loadedSeries.value, parameter, grain), threshold);
  }

  /** agg=stats at grain=day by a time dimension, within a window if any */
  function pattern(parameter: string, by: PatternKey, window?: Window): Map<string, Levels> {
    return patternLevels(loadedSeries.value, parameter, by, hemisphere.value, window);
  }

  /** the mean of one series over the file, as grain=space gives it for a database space */
  function meanOf(data: SeriesData): number | null {
    return spaceMean(data.hours)[0]?.mean ?? null;
  }

  return {
    file,
    mapping,
    series,
    hemisphere,
    dialog,
    loadedSeries,
    active,
    parameters,
    period,
    set,
    clear,
    has,
    seriesOf,
    levels,
    above,
    pattern,
    meanOf,
  };
});
