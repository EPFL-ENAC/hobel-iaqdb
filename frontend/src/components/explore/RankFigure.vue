<template>
  <ChartCard :eyebrow="eyebrow" :title="title" :note="t('compare.rank.reading')" time-note>
    <FigureFrame fit="content" :loading="request.loading.value" :error="request.error.value">
      <div class="rank-figure" role="table" :aria-label="title">
        <div class="rank-figure__row rank-figure__row--head" role="row">
          <span role="columnheader">{{ t('compare.rank.space') }}</span>
          <span role="columnheader">{{ t('compare.rank.mean') }}</span>
          <span role="columnheader" class="rank-figure__rank-head">{{ t('compare.rank.higher') }}</span>
        </div>
        <div v-for="row in rows" :key="row.key" class="rank-figure__row" role="row">
          <span role="cell" class="rank-figure__space"
            >{{ row.space }} <span class="rank-figure__pollutant">{{ row.pollutant }}</span></span
          >
          <span role="cell" class="rank-figure__mean">{{ row.mean }}</span>
          <span role="cell" class="rank-figure__rank">
            <template v-if="row.rank !== null">
              <span class="rank-figure__track" aria-hidden="true">
                <span class="rank-figure__fill" :style="{ width: `${row.rank * 100}%` }" />
              </span>
              <span class="rank-figure__share">{{ row.share }}</span>
            </template>
            <span v-else class="rank-figure__none">{{ row.share }}</span>
          </span>
        </div>
      </div>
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
// another file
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
  space: string;
  pollutant: string;
  mean: string;
  /** the share of comparable spaces below the reader's mean, or null without enough of them */
  rank: number | null;
  /** the rank as text, or why there is none */
  share: string;
}

const rows = computed<Row[]>(() =>
  compareStore.loadedSeries.flatMap((series): Row[] => {
    const mean = compareStore.meanOf(series);
    if (mean === null) return [];
    const slug = series.parameter;
    const bucket = buckets.value.get(slug);
    const base = {
      key: series.key,
      space: series.space,
      pollutant: shortParameterName(slug),
      mean: withUnit(mean, slug),
    };
    if (!bucket) return [{ ...base, rank: null, share: t('compare.rank.none') }];
    if (!bucket.enough || !bucket.quantiles?.length)
      return [{ ...base, rank: null, share: t('compare.rank.too_few', { count: formatCount(bucket.n) }) }];
    const rank = rankOf(mean, bucket.quantiles);
    return [
      { ...base, rank, share: t('compare.rank.share', { share: formatShare(rank), count: formatCount(bucket.n) }) },
    ];
  }),
);
</script>

<style scoped lang="scss">
.rank-figure__row {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 110px minmax(200px, 320px);
  gap: 16px;
  align-items: center;
  padding: 8px 0;
  border-bottom: 1px solid $grey-3;
}

.rank-figure__row--head {
  padding-top: 0;
  color: $grey-8;
  font-size: 12px;
}

.rank-figure__pollutant {
  margin-left: 6px;
  color: $grey-8;
}

.rank-figure__mean {
  text-align: right;
  font-variant-numeric: tabular-nums;
}

.rank-figure__rank {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  gap: 10px;
  align-items: center;
}

.rank-figure__share {
  min-width: 11ch;
  color: $grey-8;
  font-size: 13px;
  font-variant-numeric: tabular-nums;
}

.rank-figure__none {
  grid-column: 1 / -1;
  color: $grey-8;
  font-size: 13px;
}

.rank-figure__track {
  height: 8px;
  border-radius: 4px;
  background: $figure-mine-tint;
  overflow: hidden;
}

.rank-figure__fill {
  display: block;
  height: 100%;
  background: $figure-mine;
}

@media (max-width: $breakpoint-xs-max) {
  .rank-figure__row {
    grid-template-columns: minmax(0, 1fr) auto;
  }

  .rank-figure__rank {
    grid-column: 1 / -1;
  }
}
</style>
