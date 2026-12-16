/**
 * Reads a reader's own CSV file off the main thread, in steps, for "Compare
 * my data" (#234). It reads each row under the mapping of the dialog, keeps
 * only the hourly sums and counts of each space and pollutant and posts them
 * back. Nothing leaves the browser.
 */
import Papa from 'papaparse';
import { FileError, HourSummer, MappedReader, type FileProblem, type Mapping, type SeriesData } from './parse';
import type { ParameterUnits } from './names';

export interface ReadRequest {
  file: File;
  parameters: ParameterUnits[];
  maxParameters: number;
  mapping: Mapping;
}

export type ReadMessage =
  | { kind: 'progress'; bytes: number }
  | { kind: 'done'; series: SeriesData[] }
  | { kind: 'problem'; problem: FileProblem }
  | { kind: 'error'; message: string };

const post = (message: ReadMessage) => self.postMessage(message);

self.onmessage = (event: MessageEvent<ReadRequest>) => {
  const { file, parameters, maxParameters, mapping } = event.data;
  const reader = new MappedReader(new HourSummer(parameters, maxParameters), mapping);
  const summer = reader.summer;
  // the header is row 1; blank lines count, as in a spreadsheet
  let row = 0;
  let stopped = false;
  Papa.parse<string[]>(file, {
    header: false,
    skipEmptyLines: false,
    chunk: (results, parser) => {
      try {
        for (const cells of results.data) {
          row += 1;
          if (row > 1) reader.add(cells, row);
        }
        post({ kind: 'progress', bytes: results.meta.cursor });
      } catch (error) {
        if (!(error instanceof FileError)) throw error;
        stopped = true;
        parser.abort();
        post({ kind: 'problem', problem: error.problem });
      }
    },
    complete: () => {
      if (!stopped) post({ kind: 'done', series: summer.result() });
    },
    error: (error) => post({ kind: 'error', message: error.message }),
  });
};
