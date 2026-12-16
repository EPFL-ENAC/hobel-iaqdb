/** The CSV template of "Compare my data" (#234), written in the browser: no request. */
import { exportFile } from 'quasar';
import { TEMPLATE_NAME, templateCsv } from '@/utils/compare/template';

export function downloadTemplate(): void {
  exportFile(TEMPLATE_NAME, templateCsv(), { mimeType: 'text/csv;charset=utf-8' });
}
