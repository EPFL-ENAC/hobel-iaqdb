<template>
  <ChartCard :eyebrow="eyebrow" :title="title" :note="note" note-tip>
    <template #controls>
      <FigureMenu
        :label="t('explore_figures.count_by')"
        :model-value="mode"
        :options="modeOptions"
        @update:model-value="(value) => (mode = value)"
      />
    </template>
    <RankedBars
      :rows="drilled ? levelRows : rows"
      :limit="limit"
      :label-header="t('explore_figures.parameters')"
      :bar-header="barHeader"
      :columns="drilled ? [] : columns"
      :layout="layout"
      :format-value="mode === 'records' && !drilled ? formatCompact : formatCount"
      :dialog-eyebrow="eyebrow"
      :dialog-title="title"
      :dialog-note="note"
      :loading="loading"
      @select="(row) => select(row.data, row.label)"
    >
      <template v-if="error" #message>
        <span class="text-negative text-caption">{{ t('plots.error') }}: {{ error }}</span>
      </template>
      <template v-else-if="empty" #message>
        <span class="text-grey-7 text-caption">{{ t('plots.no_data') }}</span>
      </template>
      <!-- in the card and in the full list alike: one search for both, the drill path below the pollutants -->
      <template #label-header>
        <DrillPath v-if="drilled" :steps="steps" @pop="popTo" />
        <q-input
          v-else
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
        <span v-else-if="hint" class="q-mr-md">
          <q-icon name="ads_click" size="16px" class="q-mr-xs" />{{ hint }}
        </span>
        <TimeNoteLink />
      </template>
    </RankedBars>
    <BucketDetails :target="details" @close="closeDetails" @open="openDatasets" />
  </ChartCard>
</template>

<script setup lang="ts">
/**
 * What is measured: per pollutant, the datasets that measured it, the spaces
 * with readings of it, or its records, as the menu picks, ranked. Columns
 * count its studies and spaces (or datasets, when the bars are spaces), and
 * a row's tooltip gives its share of the datasets or spaces in scope. Only the
 * selected pollutants are shown, or every one when none is selected; a search
 * narrows the list. A click on a pollutant drills down the path below it, as
 * the other overview charts do: the bars then count its datasets, or its
 * spaces in the spaces mode.
 */
import BucketDetails from '@/components/explore/BucketDetails.vue';
import ChartCard from '@/components/explore/ChartCard.vue';
import DrillPath from '@/components/explore/DrillPath.vue';
import FigureMenu from '@/components/explore/FigureMenu.vue';
import RankedBars from '@/components/explore/RankedBars.vue';
import TimeNoteLink from '@/components/explore/TimeNoteLink.vue';
import type { RankedColumn, RankedRow } from '@/components/explore/ranked';
import { exploreFilter, exploreRange } from '@/api/explore';
import { useChartFormat } from '@/composables/useChartFormat';
import { useExploreRequest } from '@/composables/useExploreQuery';
import { useMetadataDrill } from '@/composables/useMetadataDrill';
import type { ExploreBucket, ExploreEntity } from '@/models';

type Mode = 'datasets' | 'spaces' | 'records';
const MODES: Mode[] = ['datasets', 'spaces', 'records'];

interface Props {
  /** dimension keys from /stats/schema, the levels a click on a pollutant goes down through */
  path: string[];
  /** rows shown before the rest are summed into "Other" */
  limit?: number;
  /** how a row is laid out: `stacked` for narrow figures */
  layout?: 'inline' | 'stacked';
}

const props = withDefaults(defineProps<Props>(), { limit: 10, layout: 'inline' });
const { t } = useI18n();
const { formatCount, formatCompact, formatShare, withPollutants } = useChartFormat();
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

/**
 * The drill below the pollutants, which this figure draws itself: the bars
 * count datasets per country, city and study, or spaces in the spaces mode.
 * The metadata count of datasets per pollutant is the coverage count of the
 * bars above, so the two levels agree. Records are not an entity: in that
 * mode the levels below count datasets, and the headers say so.
 */
const levelEntity = computed<ExploreEntity>(() => (mode.value === 'spaces' ? 'spaces' : 'datasets'));
const {
  stack,
  shown,
  rows: levelRows,
  loading: levelLoading,
  error: levelError,
  empty: levelEmpty,
  clickable,
  steps,
  hint,
  reading,
  levelName,
  popTo,
  select,
  details,
  openDatasets,
  closeDetails,
} = useMetadataDrill(
  reactive({
    entity: levelEntity,
    path: computed(() => ['parameter', ...props.path]),
    click: 'drill' as const,
    withParameters: false,
    ownFirst: true,
  }),
);
/** whether a pollutant was clicked: the stack holds the pollutants and a level below them */
const drilled = computed(() => stack.value.length > 1);
// another count in the menu goes back to the pollutants, as in the other overview charts
watch(mode, () => popTo(0));

// the same requests as the explore hero: they share the cache
const coverage = useExploreRequest('measurements');
const datasetsRequest = useExploreRequest('metadata');
// the spaces with readings of each pollutant, and the spaces in scope
const spacesRequest = useExploreRequest('metadata');
const spacesTotal = useExploreRequest('metadata');
// the studies with data of each pollutant
const studiesRequest = useExploreRequest('metadata');

/** Load the chart: on mount and when the filters are applied. Every mode shows every count. */
function reload(): void {
  const filter = exploreFilter();
  const range = exploreRange();
  void coverage.load({ agg: 'coverage', by: ['parameter'], filter, ...range });
  void spacesRequest.load({ entity: 'spaces', by: ['parameter'], filter, ...range });
  void studiesRequest.load({ entity: 'studies', by: ['parameter'], filter, ...range });
  // the datasets and spaces in scope, whatever they measured: the shares' denominators
  void datasetsRequest.load({ entity: 'datasets', by: ['study'], filter, ...range });
  void spacesTotal.load({ entity: 'spaces', by: ['study'], filter, ...range });
}

onMounted(reload);
filtersStore.$onAction(({ name, after }) => {
  if (name === 'notifyUpdate') after(reload);
});

/**
 * The rows name the selected pollutants: the eyebrow does not. Below the
 * pollutants, the eyebrow names the level shown and the pollutant clicked.
 */
const eyebrow = computed(() => {
  const level = shown.value?.level;
  if (drilled.value && level) {
    const text = t('explore_figures.counted_by', {
      entities: t(`explore_figures.entities.${levelEntity.value}`),
      aspect: levelName(level.dimension, 1),
    });
    return withPollutants(text, level.params.parameters ?? []);
  }
  return t('explore_figures.counted_by', {
    entities: modeOptions.value.find((option) => option.value === mode.value)?.label ?? '',
    aspect: t('explore_figures.by_pollutant.aspect'),
  });
});
const title = computed(() => t(`explore_figures.by_pollutant.title.${mode.value}`));
const note = computed(() => (drilled.value ? reading.value : t(`explore_figures.by_pollutant.reading.${mode.value}`)));
const barHeader = computed(() => {
  if (drilled.value) return t(`explore_figures.entities.${levelEntity.value}`);
  return mode.value === 'records' ? t('explore_figures.records') : t(`explore_figures.entities.${mode.value}`);
});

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

/** pollutant → count, from a count by pollutant */
function byPollutant(request: typeof studiesRequest, count: (bucket: ExploreBucket) => number): Map<string, number> {
  const map = new Map<string, number>();
  for (const bucket of request.result.value?.buckets || []) {
    const slug = bucket.key[0];
    if (slug) map.set(slug, count(bucket));
  }
  return map;
}

const studiesOf = computed(() => byPollutant(studiesRequest, (bucket) => bucket.n));
const spacesOf = computed(() => byPollutant(spacesRequest, (bucket) => bucket.n));
const datasetsOf = computed(() => byPollutant(coverage, (bucket) => bucket.coverage?.n_datasets ?? 0));

/**
 * "Measured in 120 of 235 datasets in scope (51 %)": the pollutant's share,
 * which the columns give as counts. Blank until the counts load.
 */
function shareTitle(slug: string): string | undefined {
  const spaces = mode.value === 'spaces';
  const part = (spaces ? spacesOf : datasetsOf).value.get(slug);
  const total = (spaces ? spacesTotal : datasetsRequest).result.value?.meta.n;
  if (part === undefined || !total) return undefined;
  return t(`explore_figures.by_pollutant.share.${spaces ? 'spaces' : 'datasets'}`, {
    part: formatCount(part),
    total: formatCount(total),
    share: formatShare(Math.min(part / total, 1)),
  });
}

/** every pollutant in scope, before the search */
const ranked = computed<RankedRow<ExploreBucket>[]>(() => {
  const selected = new Set(exploreStore.parameters);
  const source = mode.value === 'spaces' ? spacesRequest : coverage;
  return (source.result.value?.buckets || [])
    .flatMap((bucket) => {
      const slug = bucket.key[0];
      if (!slug || (selected.size && !selected.has(slug))) return [];
      const title = shareTitle(slug);
      return [
        {
          key: slug,
          label: exploreStore.parameterLabel(slug),
          value: valueOf(bucket),
          ...(title ? { title } : {}),
          clickable: clickable.value,
          data: bucket,
        },
      ];
    })
    .sort((a, b) => b.value - a.value);
});
const rows = computed(() => (words.value.length ? ranked.value.filter(matches) : ranked.value));
const noMatch = computed(() => !drilled.value && !!words.value.length && !!ranked.value.length && !rows.value.length);

/** the requests the pollutants show, in every mode */
const requests = [coverage, datasetsRequest, spacesRequest, spacesTotal, studiesRequest];
const loading = computed(() =>
  drilled.value ? levelLoading.value : requests.some((request) => request.loading.value),
);
const error = computed(() =>
  drilled.value ? levelError.value : (requests.map((request) => request.error.value).find(Boolean) ?? null),
);
const empty = computed(() => {
  if (drilled.value) return levelEmpty.value;
  return mode.value === 'spaces' ? spacesRequest.empty.value : coverage.empty.value;
});

/**
 * A column of counts per pollutant. "Other" gets none: a study or a space
 * with several of its pollutants is in each of their counts, so their sum
 * is not a count.
 */
function countColumn(key: 'studies' | 'spaces' | 'datasets', counts: Map<string, number>): RankedColumn<ExploreBucket> {
  return {
    key,
    header: t(`explore_figures.entities.${key}`),
    format: (rows) => {
      const n = rows.length === 1 && rows[0] ? counts.get(rows[0].key) : undefined;
      return n === undefined ? '–' : formatCount(n);
    },
  };
}

/** the studies, and the spaces or the datasets: whichever the bars do not count */
const columns = computed<RankedColumn<ExploreBucket>[]>(() => [
  countColumn('studies', studiesOf.value),
  mode.value === 'spaces' ? countColumn('datasets', datasetsOf.value) : countColumn('spaces', spacesOf.value),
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
