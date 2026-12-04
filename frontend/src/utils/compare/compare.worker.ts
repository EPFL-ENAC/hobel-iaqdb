/**
 * Reads a reader's own CSV file off the main thread, in steps, for "Compare
 * my data" (#234). It keeps only the hourly sums and counts of each space and
 * pollutant and posts them back. Nothing leaves the browser.
 */
import Papa from 'papaparse';
import {
  FileError,
  HourSummer,
  headerName,
  missingColumns,
  type FileProblem,
  type ParameterUnits,
  type SeriesData,
} from './parse';

export interface ReadRequest {
  file: File;
  parameters: ParameterUnits[];
  maxParameters: number;
}

export type ReadMessage =
  | { kind: 'progress'; bytes: number }
  | { kind: 'done'; series: SeriesData[] }
  | { kind: 'problem'; problem: FileProblem }
  | { kind: 'error'; message: string };

const post = (message: ReadMessage) => self.postMessage(message);

self.onmessage = (event: MessageEvent<ReadRequest>) => {
  const { file, parameters, maxParameters } = event.data;
  const summer = new HourSummer(parameters, maxParameters);
  // the header is row 1; blank lines count, as in a spreadsheet
  let row = 1;
  let stopped = false;
  Papa.parse<Record<string, string>>(file, {
    header: true,
    transformHeader: headerName,
    skipEmptyLines: false,
    chunk: (results, parser) => {
      try {
        if (row === 1) {
          const missing = missingColumns(results.meta.fields ?? []);
          if (missing.length) throw new FileError({ code: 'columns', missing });
        }
        for (const cells of results.data) {
          row += 1;
          summer.add(cells, row);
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
