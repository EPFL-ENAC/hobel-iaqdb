/**
 * The drill of a metadata count chart, whatever draws it: the request per
 * level, the drill stack, what a click on a bucket does, and the level shown
 * with its result, set together once a level has loaded.
 */
import type { ShallowRef } from 'vue';
import { exploreFilter, exploreRange } from '@/api/explore';
import type { BucketDetailsTarget } from '@/components/explore/BucketDetails.vue';
import type { DrillStep } from '@/components/explore/DrillPath.vue';
import type { RankedRow } from '@/components/explore/ranked';
import {
  appliesUnder,
  hasGlobalFilter,
  isUnknownKey,
  keyLabel,
  onBucketClick,
  refine,
  selectedFilterKeys,
} from '@/components/plots/charts';
import { useDrillStack } from '@/composables/useDrillStack';
import { useExploreRequest } from '@/composables/useExploreQuery';
import type {
  ExploreBucket,
  ExploreDimension,
  ExploreEntity,
  ExploreParams,
  ExploreResult,
} from '@/models';

export interface MetadataDrillProps {
  /** catalog entity counted per key; a change restarts the drill */
  entity: ExploreEntity;
  /**
   * Dimension keys from /stats/schema, the levels a click goes down through:
   * the chart opens on the first, a click on the last one opens the bucket's
   * catalog view (a study opens its page).
   */
  path: string[];
  /**
   * `drill`: a click goes down the path, level by level; `filter`: a click
   * pushes the bucket key into the global filters, so the map, the lists and
   * every chart re-query. The keys already selected in the global filters
   * are highlighted; `none`: the chart is read-only.
   */
  click: 'drill' | 'filter' | 'none';
  /** count only entities that contain the selected parameters */
  withParameters: boolean;
  /**
   * The figure draws the first level from requests of its own, e.g. the
   * pollutants of "What is measured": the drill loads only the levels below
   * it, and nothing is `shown` while the first level is the current one.
   */
  ownFirst?: boolean;
}

export interface DrillLevel {
  params: ExploreParams;
  dimension: ExploreDimension;
  label: string;
}

export interface DrillShown {
  level: DrillLevel;
  result: ExploreResult;
}

/** A bar of the last level, its details shown before its datasets. */
interface DrillDetails extends BucketDetailsTarget {
  level: DrillLevel;
  bucket: ExploreBucket;
}

/**
 * The entities that each counted one lies within: a key of theirs is one per
 * entity counted. A key of another entity can be several, e.g. the countries
 * of a dataset's study.
 */
const WITHIN: Record<ExploreEntity, ExploreDimension['entity'][]> = {
  studies: ['study'],
  datasets: ['dataset', 'study'],
  buildings: ['building', 'study'],
  spaces: ['space', 'building', 'study'],
  instruments: ['instrument', 'study'],
};

export function useMetadataDrill(props: MetadataDrillProps) {
  const i18n = useI18n();
  const { t } = i18n;
  const router = useRouter();
  const filtersStore = useFiltersStore();
  const exploreStore = useExploreStore();

  const { result, loading, error, empty, load } = useExploreRequest('metadata');
  const shown: ShallowRef<DrillShown | null> = shallowRef(null);
  /** the bar of the last level whose details are open */
  const details: ShallowRef<DrillDetails | null> = shallowRef(null);
  /** `stack[0]` is the chart as mounted */
  const { stack, current, show, popTo } = useDrillStack<DrillLevel, ExploreResult>({
    // a first level that the figure draws loads nothing: the empty load clears `shown`
    fetch: (level) => load(level && !isOwn(level) ? level.params : null),
    paint: (level, value) => (shown.value = { level, result: value }),
    clear: () => (shown.value = null),
  });

  /** whether the figure draws this level itself: only the first one, a drill never comes back to it */
  function isOwn(level: DrillLevel): boolean {
    return !!props.ownFirst && level.dimension.key === props.path[0];
  }

  /** the level that the rows are of: the one shown, or the first one while the figure draws it */
  const active = computed<DrillLevel | null>(() => {
    if (shown.value) return shown.value.level;
    const level = current.value;
    return level && isOwn(level) ? level : null;
  });

  /** whether a click on the current level does anything */
  const clickable = computed(() => {
    const dimension = current.value?.dimension;
    if (!dimension || props.click === 'none') return false;
    if (props.click === 'filter') return hasGlobalFilter(dimension.filter_path);
    return !!dimension.filter_path;
  });

  /** The index of a level's dimension in the path: a drill can skip levels, so not its depth in the stack. */
  function pathIndex(level: DrillLevel): number {
    return props.path.indexOf(level.dimension.key);
  }

  /** whether a click on the current level drills, rather than navigates */
  const drills = computed(
    () =>
      props.click === 'drill' &&
      !!current.value &&
      pathIndex(current.value) + 1 < props.path.length,
  );

  /** In `filter` mode, the keys of this dimension already in the global filters. */
  const selectedKeys = computed<Set<string>>(() => {
    void filtersStore.updates;
    if (props.click !== 'filter') return new Set();
    return new Set(selectedFilterKeys(current.value?.dimension.filter_path));
  });

  /**
   * The dimensions of the path, those a click cannot reach left out: the
   * levels gone through, then those below the current one. A level the drill
   * skipped is not in it, so the index of a step is its depth in the stack.
   */
  const chain = computed<ExploreDimension[]>(() => {
    if (props.click !== 'drill') return props.path.slice(0, 1).flatMap(dimensionOf);
    const level = current.value;
    if (!level) return props.path.flatMap(dimensionOf);
    return [
      ...stack.value.map((visited) => visited.dimension),
      ...props.path.slice(pathIndex(level) + 1).flatMap(dimensionOf),
    ];
  });

  function dimensionOf(key: string): ExploreDimension[] {
    const dimension = exploreStore.dimension(key);
    return dimension ? [dimension] : [];
  }

  onMounted(() => void restart());
  // applying the filters (or the parameters) restarts the drill from the top
  filtersStore.$onAction(({ name, after }) => {
    if (name === 'notifyUpdate') after(() => void restart());
  });
  // so does another entity to count: the levels gone through count the old one
  watch(
    () => props.entity,
    () => void restart(),
  );

  /** Rebuild the first level from the current filters and load it. */
  function restart(): Promise<void> {
    const first = props.path[0];
    const dimension = first ? exploreStore.dimension(first) : undefined;
    if (!first || !dimension) return show([]);
    const params: ExploreParams = {
      entity: props.entity,
      by: [first],
      filter: exploreFilter(),
      ...exploreRange(),
    };
    if (props.withParameters && exploreStore.parameters.length)
      params.parameters = [...exploreStore.parameters];
    return show([{ params, dimension, label: dimension.label }]);
  }

  function label(
    dimension: ExploreDimension,
    key: string | null | undefined,
  ): string {
    if (key === null || key === undefined) return t('plots.unknown');
    return keyLabel(dimension.key, key);
  }

  /** "country" (1) or "countries" (2), the dimension label when not translated */
  function levelName(dimension: ExploreDimension, count: number): string {
    const key = `explore_figures.level_names.${dimension.key}`;
    return i18n.te(key) ? t(key, count) : dimension.label.toLowerCase();
  }

  /** what one bar of the level shown is; an entity counts in several bars when the level is not one of its own */
  const reading = computed(() => {
    const level = shown.value?.level;
    if (!level) return '';
    const entity = level.params.entity ?? props.entity;
    const entityName = (count: number) => t(`explore_figures.entity_names.${entity}`, count);
    const parts = [
      t('explore_figures.counted_reading', { level: levelName(level.dimension, 1), entities: entityName(2) }),
    ];
    if (!WITHIN[entity].includes(level.dimension.entity)) {
      parts.push(
        t('explore_figures.counted_overlap', { entity: entityName(1), levels: levelName(level.dimension, 2) }),
      );
    }
    return parts.join(' ');
  });

  /** the drill path: the levels gone through, the one shown, those below */
  const steps = computed<DrillStep[]>(() =>
    chain.value.map((dimension, i) => ({
      label: capitalized(levelName(dimension, 2)),
      state: i < stack.value.length - 1 ? 'past' : i === stack.value.length - 1 ? 'current' : 'next',
    })),
  );

  /**
   * One row per known key of the level shown, in the order received; missing
   * and 'unknown' keys summed into a last "Unknown" row, which drills into all
   * of them; it opens nothing and sets no global filter, those take a single key.
   */
  const rows = computed<RankedRow<ExploreBucket>[]>(() => {
    const value = shown.value;
    if (!value) return [];
    const dimension = value.level.dimension;
    const known = value.result.buckets.filter((bucket) => !isUnknownKey(bucket.key[0]));
    const unknown = value.result.buckets.filter((bucket) => isUnknownKey(bucket.key[0]));
    const out: RankedRow<ExploreBucket>[] = known.map((bucket) => ({
      key: bucket.key[0] as string,
      label: label(dimension, bucket.key[0]),
      value: bucket.n,
      clickable: clickable.value,
      data: bucket,
    }));
    if (unknown.length) {
      const n = unknown.reduce((sum, bucket) => sum + bucket.n, 0);
      out.push({
        key: 'unknown',
        label: label(dimension, null),
        value: n,
        clickable: clickable.value && drills.value,
        data: { key: [null], n },
      });
    }
    return out;
  });

  /** what a click on a row does, said under the chart; the header says which level is next */
  const hint = computed(() => {
    const level = active.value;
    if (!level || !clickable.value) return '';
    if (props.click === 'filter') return t('explore_figures.hint_filter');
    // the level shown, not the one loading: the stack moves first; a drill can
    // skip a level, so where the level stands in the path, not in the stack
    return pathIndex(level) + 1 < props.path.length
      ? t('explore_figures.hint_drill')
      : t('explore_figures.hint_details');
  });

  /** Click a bucket of the current level, labelled `name` in the next one. */
  function select(bucket: ExploreBucket, name: string): void {
    const level = active.value;
    if (!clickable.value || !level || level !== current.value) return;
    if (props.click === 'filter') {
      // the filters store bumps `updates`, which restarts the chart from the root
      onBucketClick(
        { kind: 'filter', dimension: level.dimension, params: level.params },
        bucket,
      );
      return;
    }
    const key = bucket.key[0] ?? null;
    // the next level of the path that means something under this key
    const nextKey = drills.value
      ? props.path
          .slice(pathIndex(level) + 1)
          .find((next) => appliesUnder(level.dimension.key, key, next))
      : undefined;
    if (!nextKey) {
      // the last level: the details of the bar first, then its datasets
      if (key === null) return;
      details.value = {
        level,
        bucket,
        title: name,
        eyebrow: stack.value
          .slice(1)
          .map((visited) => visited.label)
          .join(' · '),
        dimension: level.dimension,
        scope: refine(level.params, level.dimension, key),
      };
      return;
    }
    const dimension = exploreStore.dimension(nextKey);
    if (!dimension) return;
    // an unknown key stands for every unknown key of the level, summed into one row
    const keys =
      key === null || isUnknownKey(key)
        ? (shown.value?.result.buckets || []).map((b) => b.key[0] ?? null).filter(isUnknownKey)
        : key;
    const next = refine(level.params, level.dimension, keys);
    next.by = [dimension.key];
    void show([...stack.value, { params: next, dimension, label: name }]);
  }

  /** Open the datasets of the bar whose details are open: a study opens its page. */
  function openDatasets(): void {
    const value = details.value;
    if (!value) return;
    details.value = null;
    onBucketClick(
      { kind: 'navigate', dimension: value.level.dimension, params: value.level.params, router },
      value.bucket,
    );
  }

  function closeDetails(): void {
    details.value = null;
  }

  return {
    result,
    loading,
    error,
    empty,
    stack,
    current,
    shown,
    chain,
    clickable,
    drills,
    selectedKeys,
    popTo,
    label,
    levelName,
    reading,
    steps,
    rows,
    hint,
    select,
    details,
    openDatasets,
    closeDetails,
  };
}

function capitalized(text: string): string {
  return text.charAt(0).toUpperCase() + text.slice(1);
}
