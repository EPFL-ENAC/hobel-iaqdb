/**
 * The README of a published study: Markdown that the backend builds from the catalog.
 */
import { api } from '@/boot/api';

export async function getStudyReadme(id: number | string): Promise<string> {
  return api.get(`/catalog/study/${id}/readme`, { responseType: 'text' }).then((response) => response.data as string);
}
