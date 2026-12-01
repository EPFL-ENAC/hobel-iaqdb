import { defineStore } from 'pinia';
import { api } from '@/boot/api';
import type { Dataset, Study, StudiesResult, StudySummariesResult } from '@/models';

export const useCatalogStore = defineStore('catalog', () => {
  const authStore = useAuthStore();

  const study = ref<Study>();
  const showStudyDetails = ref(false);
  
  /** The summaries of all the studies, whatever the filters. */
  async function loadStudySummaries(skip: number, limit: number): Promise<StudySummariesResult> {
    return api
      .get('/catalog/study-summaries', {
        params: {
          range: JSON.stringify([skip, limit + skip - 1]),
        },
        paramsSerializer: {
          indexes: null, // no brackets at all
        },
      })
      .then((response) => response.data);
  }

  /** The datasets with these ids, whatever the filters. */
  async function loadDatasetsByIds(ids: number[]): Promise<Dataset[]> {
    if (!ids.length) return [];
    return api
      .get('/catalog/datasets', {
        params: {
          filter: JSON.stringify({ id: ids }),
          range: JSON.stringify([0, ids.length - 1]),
        },
      })
      .then((response) => (response.data as { data: Dataset[] }).data);
  }

  /** A page of the studies with these identifiers: the ones the filters keep. */
  async function loadStudies(skip: number, limit: number, identifiers: string[]): Promise<StudiesResult> {
    return api
      .get('/catalog/studies', {
        params: {
          range: JSON.stringify([skip, limit + skip - 1]),
          filter: JSON.stringify({ identifier: identifiers }),
        },
        paramsSerializer: {
          indexes: null, // no brackets at all
        },
      })
      .then((response) => response.data);
  }

  async function deleteStudy(id: string) {
    if (!authStore.isAuthenticated) return Promise.reject(new Error('Not authenticated'));
    return authStore.updateToken().then(() => 
      api.delete(`/catalog/study/${id}`, {
        headers: {
          Authorization: `Bearer ${authStore.accessToken}`,
        },
      }));
  }

  async function loadStudy(id: string) {
    study.value = undefined;
    return api.get(`/catalog/study/${id}`).then((response) => {
      study.value = response.data;
    });
  }

  async function loadStudyItems<T>(
    items: 'buildings' | 'spaces' | 'instruments' | 'datasets',
    skip: number,
    limit: number,
    sortBy?: string,
    descending = false,
  ): Promise<{ total: number; data: T[] }> {
    return api
      .get(`/catalog/study/${study.value?.id}/${items}`, {
        params: {
          range: JSON.stringify([skip, limit + skip - 1]),
          sort: sortBy ? JSON.stringify([sortBy, descending ? 'DESC' : 'ASC']) : undefined,
        },
      })
      .then((response) => response.data);
  }

  return {
    loadStudySummaries,
    loadDatasetsByIds,
    deleteStudy,
    loadStudies,
    loadStudy,
    loadStudyItems,
    study,
    showStudyDetails,
  };
});
