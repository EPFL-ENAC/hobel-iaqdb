/**
 * The reload of a figure after the filters are applied. A figure in a chapter
 * that is out of view does not reload at once: it marks itself stale and
 * reloads when its chapter comes back near the view. So one click on Apply
 * loads the chapter in view only, not every chapter mounted so far
 * (docs/199-explore-filter-change-latency.md).
 */
import type { InjectionKey, Ref } from 'vue';

/** whether the chapter around a figure is within one screen of the view; provided by ExploreChapter */
export const CHAPTER_VISIBLE: InjectionKey<Readonly<Ref<boolean>>> = Symbol('chapter-visible');

/**
 * Run `reload` after each `notifyUpdate` of the filters store. Outside a
 * chapter (the hero, the filter bar) it runs at once. Call it in setup: the
 * listener goes with the component.
 */
export function onFiltersApplied(reload: () => void): void {
  const filtersStore = useFiltersStore();
  const visible = inject(CHAPTER_VISIBLE, null);
  let stale = false;
  filtersStore.$onAction(({ name, after }) => {
    if (name !== 'notifyUpdate') return;
    after(() => {
      if (visible && !visible.value) {
        stale = true;
        return;
      }
      reload();
    });
  });
  if (!visible) return;
  watch(visible, (now) => {
    if (!now || !stale) return;
    stale = false;
    reload();
  });
}

/**
 * Runs of a refresh that sends its requests in rounds. `begin()` starts a run
 * and gives a check that stays true while no newer run started. After each
 * await, a run that a newer one replaced stops: it writes no state and sends
 * no next round.
 */
export function useLatestRun(): () => () => boolean {
  let generation = 0;
  return () => {
    const own = ++generation;
    return () => own === generation;
  };
}
