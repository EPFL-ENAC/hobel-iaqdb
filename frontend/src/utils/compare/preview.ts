/**
 * The first rows of a reader's own file, read in the browser for the
 * "Match your columns" step of "Compare my data" (#234). PapaParse finds the
 * delimiter, a comma or a semicolon.
 */
import Papa from 'papaparse';

/** the rows the guess reads after the header */
export const PREVIEW_ROWS = 50;

export interface FilePreview {
  header: string[];
  rows: string[][];
}

export function previewFile(file: File): Promise<FilePreview> {
  return new Promise((resolve, reject) => {
    Papa.parse<string[]>(file, {
      header: false,
      preview: PREVIEW_ROWS + 1,
      skipEmptyLines: 'greedy',
      complete: ({ data }) => {
        const [header = [], ...rows] = data;
        resolve({ header: header.map((h) => h.replace(/^\uFEFF/, '').trim()), rows });
      },
      error: (error) => reject(error),
    });
  });
}
