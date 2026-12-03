/**
 * Opening the data hub on a selection (#238): the filter store is shared, so
 * a chart, a bar or a list only writes what it stands for — see
 * `api/explore.ts::applyExploreParams()` — then navigates.
 */
import type { ExploreParams } from '@/models';
import { applyExploreParams } from '@/api/explore';

export type HubNavigationTarget = Pick<ExploreParams, 'filter' | 'parameters' | 'from' | 'to'> & {
  studyIds?: string[] | undefined;
};

/** The data hub's navigation: open it on the studies a selection keeps. */
export function useHubNavigation() {
  const router = useRouter();
  const mapStore = useMapStore();

  /** Apply the selection, then open the data hub on its list of studies: the view that names the datasets. */
  function openInDataHub(target?: HubNavigationTarget): void {
    if (target) {
      const filter = target.studyIds?.length ? { ...target.filter, identifier: target.studyIds } : target.filter;
      applyExploreParams({ ...target, ...(filter ? { filter } : {}) });
    }
    mapStore.showMap = false;
    void router.push('/data-hub');
  }

  return { openInDataHub };
}
