<template>
  <ChartCard :eyebrow="eyebrow" :title="title" :note="note">
    <template #actions>
      <FigureMenu
        :label="t('explore_figures.count_by')"
        :model-value="mode"
        :options="modeOptions"
        @update:model-value="(value) => (mode = value)"
      />
    </template>
    <RankedBars
      :rows="rows"
      :limit="limit"
      :label-header="t('explore_figures.parameters')"
      :bar-header="barHeader"
      :columns="columns"
      :layout="layout"
      :format-value="mode === 'records' ? formatCompact : formatCount"
      :dialog-eyebrow="eyebrow"
      :dialog-title="title"
      :dialog-note="note"
      :loading="loading"
    >
      <template v-if="error" #message>
        <span class="text-negative text-caption">{{ t('plots.error') }}: {{ error }}</span>
      </template>
      <template v-else-if="empty" #message>
        <span class="text-grey-7 text-caption">{{ t('plots.no_data') }}</span>
      </template>
      <!-- in the card and in the full list alike: one search for both -->
      <template #label-header>
        <q-input
          v-model="search"
          dense
          outlined
          clearable
          :placeholder="t('explore_figures.by_pollutant.search')"
          :aria-label="t('explore_figures.by_pollutant.search')"
          class="coverage-figure__search"
        >
          <template #prepend>
            <q-icon name="search" size="16px" />
          </template>
        </q-input>
      </template>
      <!-- the ranked bars draw this card's footer: the link to the note on time steps goes in it -->
      <template #hint>
        <span v-if="noMatch" class="q-mr-md">{{ t('explore_figures.by_pollutant.no_match') }}</span>
        <TimeNoteLink />
      </template>
    </RankedBars>
  </ChartCard>
</template>

<script setup lang="ts">
/**
 * What is measured: per pollutant, the datasets that measured it, the spaces
 * with readings of it, or its records, as the menu picks, ranked, with the
 * share of the datasets or spaces in scope. Only the selected pollutants are
 * shown, or every one when none is selected; a search narrows the list.
 */
import ChartCard from '@/components/explore/ChartCard.vue';
import FigureMenu from '@/components/explore/FigureMenu.vue';
import RankedBars from '@/components/explore/RankedBars.vue';
import TimeNoteLink from '@/components/explore/TimeNoteLink.vue';
import type { RankedColumn, RankedRow } from '@/components/explore/ranked';
import { exploreFilter, exploreRange } from '@/api/explore';
import { useChartFormat } from '@/composables/useChartFormat';
import { useExploreRequest } from '@/composables/useExploreQuery';
import type { ExploreBucket } from '@/models';

type Mode = 'datasets' | 'spaces' | 'records';
const MODES: Mode[] = ['datasets', 'spaces', 'records'];

interface Props {
  /** rows shown before the rest are summed into "Other" */
  limit?: number;
  /** how a row is laid out: `stacked` for narrow figures */
  layout?: 'inline' | 'stacked';
}

withDefaults(defineProps<Props>(), { limit: 10, layout: 'inline' });
const { t } = useI18n();
const { formatCount, formatCompact, formatShare } = useChartFormat();
const filtersStore = useFiltersStore();
const exploreStore = useExploreStore();

/** what one bar counts */
const mode = ref<Mode>('datasets');
const modeOptions = computed(() =>
  MODES.map((value) => ({
    value,
    label: value === 'records' ? t('explore_figures.records') : t(`explore_figures.entities.${value}`),
  })),
);

// the same requests as the explore hero: they share the cache
const coverage = useExploreRequest('measurements');
const datasetsRequest = useExploreRequest('metadata');
// the spaces with readings of each pollutant, and the spaces in scope
const spacesRequest = useExploreRequest('metadata');
const spacesTotal = useExploreRequest('metadata');

/** Load the chart: on mount, when the filters are applied and when the menu picks another count. */
function reload(): void {
  const filter = exploreFilter();
  const range = exploreRange();
  if (mode.value === 'spaces') {
    void spacesRequest.load({ entity: 'spaces', by: ['parameter'], filter, ...range });
    // the spaces in scope, whatever they measured: the share's denominator
    void spacesTotal.load({ entity: 'spaces', by: ['study'], filter, ...range });
    return;
  }
  void coverage.load({ agg: 'coverage', by: ['parameter'], filter, ...range });
  // the datasets in scope, whatever they measured: the share's denominator
  void datasetsRequest.load({ entity: 'datasets', by: ['study'], filter, ...range });
}

onMounted(reload);
filtersStore.$onAction(({ name, after }) => {
  if (name === 'notifyUpdate') after(reload);
});
watch(mode, reload);

// the rows name the selected pollutants: the eyebrow does not
const eyebrow = computed(() =>
  t('explore_figures.counted_by', {
    entities: modeOptions.value.find((option) => option.value === mode.value)?.label ?? '',
    aspect: t('explore_figures.by_pollutant.aspect'),
  }),
);
const title = computed(() => t(`explore_figures.by_pollutant.title.${mode.value}`));
const note = computed(() => t(`explore_figures.by_pollutant.reading.${mode.value}`));
const barHeader = computed(() =>
  mode.value === 'records' ? t('explore_figures.records') : t(`explore_figures.entities.${mode.value}`),
);

/** The query in lower case, accents and signs dropped: "PM2.5" and "pm2_5" both read "pm25". */
function plain(text: string): string {
  return text
    .normalize('NFD')
    .replace(/[̀-ͯ]/g, '')
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '');
}

const search = ref<string | null>('');
const words = computed(() => (search.value ?? '').split(/\s+/).map(plain).filter(Boolean));

/** a row matches when every word of the search is in its label or its slug */
function matches(row: RankedRow<ExploreBucket>): boolean {
  const text = `${plain(row.label)} ${plain(row.key)}`;
  return words.value.every((word) => text.includes(word));
}

function valueOf(bucket: ExploreBucket): number {
  if (mode.value === 'records') return bucket.n_records ?? 0;
  if (mode.value === 'datasets') return bucket.coverage?.n_datasets ?? 0;
  return bucket.n;
}

/** every pollutant in scope, before the search */
const ranked = computed<RankedRow<ExploreBucket>[]>(() => {
  const selected = new Set(exploreStore.parameters);
  const source = mode.value === 'spaces' ? spacesRequest : coverage;
  return (source.result.value?.buckets || [])
    .flatMap((bucket) => {
      const slug = bucket.key[0];
      if (!slug || (selected.size && !selected.has(slug))) return [];
      return [{ key: slug, label: exploreStore.parameterLabel(slug), value: valueOf(bucket), data: bucket }];
    })
    .sort((a, b) => b.value - a.value);
});
const rows = computed(() => (words.value.length ? ranked.value.filter(matches) : ranked.value));
const noMatch = computed(() => !!words.value.length && !!ranked.value.length && !rows.value.length);

/** the requests the mode shows */
const requests = computed(() => (mode.value === 'spaces' ? [spacesRequest, spacesTotal] : [coverage, datasetsRequest]));
const loading = computed(() => requests.value.some((request) => request.loading.value));
const error = computed(() => requests.value.map((request) => request.error.value).find(Boolean) ?? null);
const empty = computed(() => (mode.value === 'spaces' ? spacesRequest.empty.value : coverage.empty.value));

/**
 * The datasets or spaces of the pollutant over those in scope. "Other" gets
 * none: its datasets and spaces overlap, so their sum is not a count.
 */
function share(rows: RankedRow<ExploreBucket>[]): string {
  const total = (mode.value === 'spaces' ? spacesTotal : datasetsRequest).result.value?.meta.n ?? 0;
  const row = rows.length === 1 ? rows[0] : undefined;
  const part = !row ? undefined : mode.value === 'spaces' ? row.data.n : row.data.coverage?.n_datasets;
  return part !== undefined && total ? formatShare(Math.min(part / total, 1)) : '–';
}

const columns = computed<RankedColumn<ExploreBucket>[]>(() => [
  mode.value === 'spaces'
    ? { key: 'spaces', header: t('explore_figures.of_spaces'), format: share }
    : { key: 'datasets', header: t('explore_figures.of_datasets'), format: share },
]);
</script>

<style scoped lang="scss">
// as high as a head row can be: the rows below keep their place
.coverage-figure__search {
  display: inline-block;
  width: 100%;
  max-width: 220px;
  text-transform: none;
  letter-spacing: normal;

  :deep(.q-field__control),
  :deep(.q-field__marginal) {
    height: 28px;
    min-height: 28px;
  }

  :deep(.q-field__native) {
    padding: 0;
    font-size: 0.8125rem;
  }
}
</style>
