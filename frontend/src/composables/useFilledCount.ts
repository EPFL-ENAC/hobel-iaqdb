/**
 * How many entities have a field filled in, for a heading of the filter
 * dialog: "filled in for 1,234 of 5,175 buildings". It is the count of the
 * completeness card, under the draft with the facet's own criteria left out,
 * as the facet counts are. Reloads as the draft changes.
 */
import { exploreFilter, exploreRange } from '@/api/explore';
import { useChartFormat } from '@/composables/useChartFormat';
import { without, type FilterDraft } from '@/composables/useFilterDraft';
import { useExploreQuery } from '@/composables/useExploreQuery';
import type { ExploreEntity, ExploreParams } from '@/models';

export interface FilledOptions {
  /** the entity that holds the field */
  entity: ExploreEntity;
  /** its column, as the availability count names it */
  field: string;
  /** the draft fields the facet sets, left out of the count */
  own: (keyof FilterDraft)[];
}

export function filledParams(draft: FilterDraft, { entity, field, own }: FilledOptions): ExploreParams {
  const scope = without(draft, own);
  const parameters = scope.parameters.length ? { parameters: [...scope.parameters] } : {};
  return {
    entity,
    agg: 'availability',
    fields: [field],
    filter: exploreFilter(scope),
    ...exploreRange(scope),
    ...parameters,
  };
}

export function useFilledCount(draft: FilterDraft, options: FilledOptions) {
  const { t } = useI18n();
  const { formatCount } = useChartFormat();
  const query = useExploreQuery('metadata', () => filledParams(draft, options));

  /** "filled in for 1,234 of 5,175 buildings"; blank until it loads */
  const caption = computed(() => {
    const availability = query.result.value?.buckets[0]?.availability;
    if (!availability) return '';
    return t('filter_dialog.filled', {
      present: formatCount(availability.present),
      total: formatCount(availability.total),
      entities: t(`explore_figures.entity_names.${options.entity}`, availability.total),
    });
  });

  return { caption, loading: query.loading, error: query.error };
}
