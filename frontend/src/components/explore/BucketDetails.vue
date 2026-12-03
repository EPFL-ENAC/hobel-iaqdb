<template>
  <FigureDialog
    v-model="open"
    :eyebrow="target?.eyebrow"
    :title="target?.title"
    :note="t('explore_figures.details.note')"
    :loading="loading"
    :width="480"
  >
    <p v-if="error" class="bucket-details__error">{{ t('explore_figures.details.error') }}</p>
    <dl v-else class="bucket-details__facts">
      <template v-for="fact in facts" :key="fact.key">
        <dt>{{ fact.label }}</dt>
        <dd>{{ fact.value ?? '…' }}</dd>
      </template>
    </dl>
    <template #footer>
      <q-btn flat no-caps :label="action" @click="emit('open')" />
    </template>
  </FigureDialog>
</template>

<script setup lang="ts">
/**
 * The details of one bar before its datasets (#228): the studies, datasets,
 * buildings, spaces and records in it, the period, the parameters with their
 * units and the main countries. Its button opens the datasets.
 */
import FigureDialog from '@/components/explore/FigureDialog.vue';
import { isUnknownKey, keyLabel } from '@/components/plots/charts';
import { useExploreRequest } from '@/composables/useExploreQuery';
import type { ExploreDimension, ExploreParams } from '@/models';

export interface BucketDetailsTarget {
  /** the bar, e.g. a study name */
  title: string;
  /** the levels of the drill above the bar, e.g. "PM2.5 · United Kingdom · London" */
  eyebrow: string;
  /** the dimension of the bar */
  dimension: ExploreDimension;
  /** the request of the bar: the filters of the chart, refined to the bar */
  scope: ExploreParams;
}

interface Fact {
  key: string;
  label: string;
  /** null while it loads */
  value: string | null;
}

/** the main countries: the first ones, by datasets */
const MAIN_COUNTRIES = 3;
/** the parameters named: the first ones, by records */
const NAMED_PARAMETERS = 4;

const props = defineProps<{ target: BucketDetailsTarget | null }>();
const emit = defineEmits<{ close: []; open: [] }>();
const { t, locale } = useI18n();
const exploreStore = useExploreStore();

const open = computed({
  get: () => props.target !== null,
  set: (value: boolean) => {
    if (!value) emit('close');
  },
});

const studiesRequest = useExploreRequest('metadata');
const buildingsRequest = useExploreRequest('metadata');
const spacesRequest = useExploreRequest('metadata');
const countriesRequest = useExploreRequest('metadata');
const recordsRequest = useExploreRequest('measurements');
const requests = [studiesRequest, buildingsRequest, spacesRequest, countriesRequest, recordsRequest];

watch(
  () => props.target,
  (target) => {
    if (!target) return;
    const scope: ExploreParams = { filter: target.scope.filter ?? {} };
    if (target.scope.parameters?.length) scope.parameters = [...target.scope.parameters];
    if (target.scope.from) scope.from = target.scope.from;
    if (target.scope.to) scope.to = target.scope.to;
    // a building and a space lie in one study: the study buckets add up to the distinct ones
    void studiesRequest.load({ ...scope, entity: 'datasets', by: ['study'] });
    void buildingsRequest.load({ ...scope, entity: 'buildings', by: ['study'] });
    void spacesRequest.load({ ...scope, entity: 'spaces', by: ['study'] });
    void countriesRequest.load({ ...scope, entity: 'datasets', by: ['country'] });
    // the measured days, not the coverage of whole datasets: a dataset can
    // span buildings and spaces outside the bar, and readings outside the years
    void recordsRequest.load({ ...scope, agg: 'count', by: ['parameter', 'month'] });
  },
  { immediate: true },
);

const loading = computed(() => requests.some((request) => request.loading.value));
const error = computed(() => requests.some((request) => request.error.value));

function count(value: number | undefined): string | null {
  return value === undefined ? null : value.toLocaleString(locale.value);
}

const studies = computed(() => {
  const result = studiesRequest.result.value;
  return result ? result.buckets.filter((bucket) => !isUnknownKey(bucket.key[0])).length : undefined;
});

/** the first and the last month with readings; naive timestamps, read as text */
const period = computed<string | null>(() => {
  const result = recordsRequest.result.value;
  if (!result) return null;
  const months = result.buckets.flatMap((bucket) => (bucket.key[1] ? [bucket.key[1]] : [])).sort();
  const [first, last] = [months[0], months[months.length - 1]];
  if (!first || !last) return t('explore_figures.details.no_period');
  const [from, to] = [month(first), month(last)];
  return from === to ? from : t('explore_figures.details.range', { from, to });
});

/** "May 2019" from "2019-05-01T00:00:00" */
function month(text: string): string {
  const date = new Date(Date.UTC(Number(text.slice(0, 4)), Number(text.slice(5, 7)) - 1, 1));
  return new Intl.DateTimeFormat(locale.value, { month: 'short', year: 'numeric', timeZone: 'UTC' }).format(date);
}

/** the parameters measured, the most records first, each with the unit of its stored values */
const parameters = computed<string | null>(() => {
  const result = recordsRequest.result.value;
  if (!result) return null;
  const records = new Map<string, number>();
  for (const bucket of result.buckets) {
    const slug = bucket.key[0];
    if (slug) records.set(slug, (records.get(slug) ?? 0) + (bucket.n_records ?? 0));
  }
  const slugs = [...records.keys()].sort((a, b) => (records.get(b) ?? 0) - (records.get(a) ?? 0));
  if (!slugs.length) return t('explore_figures.details.none');
  return listed(slugs.map(withUnit), NAMED_PARAMETERS);
});

function withUnit(slug: string): string {
  const parameter = exploreStore.schema?.parameters.find((p) => p.slug === slug);
  if (!parameter) return slug;
  // some labels already end with their unit, e.g. "Biocontaminants (sequence reads)"
  return parameter.unit && !parameter.label.endsWith(`(${parameter.unit})`)
    ? `${parameter.label} (${parameter.unit})`
    : parameter.label;
}

/** the countries with the most datasets, with their count */
const countries = computed<string | null>(() => {
  const result = countriesRequest.result.value;
  if (!result) return null;
  const known = result.buckets.filter((bucket) => !isUnknownKey(bucket.key[0]));
  if (!known.length) return t('plots.unknown');
  const names = [...known]
    .sort((a, b) => b.n - a.n)
    .map((bucket) => `${keyLabel('country', bucket.key[0] as string)} (${count(bucket.n)})`);
  return listed(names, MAIN_COUNTRIES);
});

/** "a, b, c and 4 more" */
function listed(names: string[], limit: number): string {
  if (names.length <= limit) return names.join(', ');
  return t('explore_figures.details.more', { list: names.slice(0, limit).join(', '), count: names.length - limit });
}

const facts = computed<Fact[]>(() => {
  const dimension = props.target?.dimension.key;
  const records = recordsRequest.result.value;
  const all: (Fact & { own?: string })[] = [
    // the row of the bar itself says nothing: one study, one country
    { key: 'studies', own: 'study', label: t('explore_figures.entities.studies'), value: count(studies.value) },
    {
      key: 'datasets',
      label: t('explore_figures.entities.datasets'),
      value: count(studiesRequest.result.value?.meta.n),
    },
    {
      key: 'buildings',
      label: t('explore_figures.entities.buildings'),
      value: count(buildingsRequest.result.value?.meta.n),
    },
    { key: 'spaces', label: t('explore_figures.entities.spaces'), value: count(spacesRequest.result.value?.meta.n) },
    {
      key: 'records',
      label: t('explore_figures.records'),
      value: records ? count(records.meta.n_records ?? 0) : null,
    },
    { key: 'period', label: t('explore_figures.details.period'), value: period.value },
    { key: 'parameters', label: t('explore_figures.details.parameters'), value: parameters.value },
    { key: 'countries', own: 'country', label: t('explore_figures.details.countries'), value: countries.value },
  ];
  return all.filter((fact) => fact.own !== dimension);
});

const action = computed(() =>
  props.target?.dimension.key === 'study' ? t('explore_figures.details.open_study') : t('explore_figures.details.open'),
);
</script>

<style scoped lang="scss">
.bucket-details__facts {
  display: grid;
  grid-template-columns: max-content 1fr;
  gap: 6px 16px;
  margin: 0;
  font-size: 0.875rem;
  font-variant-numeric: tabular-nums;

  dt {
    color: $grey-8;
  }

  dd {
    margin: 0;
    color: $grey-10;
  }
}

.bucket-details__error {
  margin: 0;
  color: $negative;
}
</style>
