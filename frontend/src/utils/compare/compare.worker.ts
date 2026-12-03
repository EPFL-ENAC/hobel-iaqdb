/**
 * Reads a reader's own CSV file off the main thread, in steps, for "Compare
 * my data" (#234). It keeps only the hourly sums and counts of each mapped
 * column and posts them back. Nothing leaves the browser.
 */
import Papa from 'papaparse';
import { HourSummer, type FileMapping, type SeriesData } from './parse';

export interface ReadRequest {
  file: File;
  mapping: FileMapping;
}

export type ReadMessage =
  | { kind: 'progress'; bytes: number }
  | { kind: 'done'; rows: number; series: SeriesData[] }
  | { kind: 'error'; message: string };

const post = (message: ReadMessage) => self.postMessage(message);

self.onmessage = (event: MessageEvent<ReadRequest>) => {
  const { file, mapping } = event.data;
  const summer = new HourSummer(mapping);
  let rows = 0;
  Papa.parse<Record<string, string>>(file, {
    header: true,
    skipEmptyLines: 'greedy',
    chunk: (results) => {
      for (const row of results.data) summer.add(row);
      rows += results.data.length;
      post({ kind: 'progress', bytes: results.meta.cursor });
    },
    complete: () => post({ kind: 'done', rows, series: summer.result() }),
    error: (error) => post({ kind: 'error', message: error.message }),
  });
};
