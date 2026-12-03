<template>
  <ChartCard :eyebrow="eyebrow" :title="title" :note="t('compare.rank.reading')" time-note>
    <FigureFrame fit="content" :loading="request.loading.value" :error="request.error.value">
      <ul class="rank-figure">
        <li v-for="row in rows" :key="row.key" class="rank-figure__row">
          <span class="rank-figure__text">{{ row.text }}</span>
          <span v-if="row.rank !== null" class="rank-figure__track" aria-hidden="true">
            <span class="rank-figure__fill" :style="{ width: `${row.rank * 100}%` }" />
          </span>
        </li>
      </ul>
    </FigureFrame>
  </ChartCard>
</template>

<script setup lang="ts">
/**
 * "Compare my data" (#234): one row per space of the reader's file, with its
 * mean over the file and its rank among the comparable spaces of the
 * database. The database gives the 101 quantiles of the space means
 * (agg=quantiles); the browser reads the share below the reader's mean
 * between the two quantiles around it. The request carries only the
 * filters and the pollutants of the file: no value of the file.
 */
import ChartCard from '@/components/explore/ChartCard.vue';
import FigureFrame from '@/components/explore/FigureFrame.vue';
import { exploreFilter, exploreRange } from '@/api/explore';
import { shortParameterName } from '@/components/plots/charts';
import { useChartFormat } from '@/composables/useChartFormat';
import { useExploreRequest } from '@/composables/useExploreQuery';
import { onFiltersApplied } from '@/composables/useFilterUpdates';
import { rankOf } from '@/utils/compare/levels';
import type { ExploreBucket } from '@/models';

defineProps<{ eyebrow: string; title: string }>();

const { t } = useI18n();
const { formatValue, formatShare, formatCount } = useChartFormat();
const compareStore = useCompareStore();
const exploreStore = useExploreStore();

const request = useExploreRequest('measurements');

function reload(): void {
  const parameters = compareStore.parameters;
  void request.load(
    parameters.length
      ? {
          agg: 'quantiles',
          by: ['parameter'],
          grain: 'space',
          parameters: [...parameters],
          filter: exploreFilter(),
          ...exploreRange(),
        }
      : null,
  );
}

onMounted(reload);
onFiltersApplied(reload);
// another file, or other columns
watch(() => compareStore.parameters.join(), reload);

const buckets = computed(
  () => new Map<string, ExploreBucket>((request.result.value?.buckets ?? []).map((b) => [b.key[0] ?? '', b])),
);

function withUnit(value: number, slug: string): string {
  const unit = exploreStore.schema?.parameters.find((p) => p.slug === slug)?.unit;
  return unit ? `${formatValue(value)} ${unit}` : formatValue(value);
}

interface Row {
  key: string;
  text: string;
  /** the share of comparable spaces below the reader's mean, or null without enough of them */
  rank: number | null;
}

const rows = computed<Row[]>(() => {
  const min = request.result.value?.meta.min_spaces;
  return compareStore.loadedSeries.flatMap((series): Row[] => {
    const mean = compareStore.meanOf(series);
    if (mean === null) return [];
    const slug = series.parameter;
    const bucket = buckets.value.get(slug);
    const base = { space: series.space, pollutant: shortParameterName(slug), value: withUnit(mean, slug) };
    const key = series.column;
    if (!bucket) return [{ key, text: t('compare.rank.none', { pollutant: base.pollutant }), rank: null }];
    if (!bucket.enough || !bucket.quantiles?.length)
      return [{ key, text: t('compare.rank.too_few', { ...base, count: formatCount(bucket.n), min }), rank: null }];
    const rank = rankOf(mean, bucket.quantiles);
    return [
      { key, text: t('compare.rank.row', { ...base, share: formatShare(rank), count: formatCount(bucket.n) }), rank },
    ];
  });
});
</script>

<style scoped lang="scss">
.rank-figure {
  margin: 0;
  padding: 0;
  list-style: none;
}

.rank-figure__row {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(120px, 220px);
  gap: 16px;
  align-items: center;
  padding: 10px 0;
  border-bottom: 1px solid $grey-3;
}

.rank-figure__track {
  height: 10px;
  border-radius: 5px;
  background: $figure-mine-tint;
  overflow: hidden;
}

.rank-figure__fill {
  display: block;
  height: 100%;
  background: $figure-mine;
}
</style>
