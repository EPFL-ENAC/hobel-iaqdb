<template>
  <section ref="top" class="study-list page-column">
    <!-- the list's caption, over its header: the count as its title on the left, the search on the right -->
    <div class="study-list__toolbar">
      <!-- none when nothing matches: the message under it says so -->
      <h2 v-if="ready && sorted.length" class="study-list__count" aria-live="polite">{{ countLabel }}</h2>
      <!-- the studies the filters and the search keep, measured on Explore (#238) -->
      <button
        v-if="ready && sorted.length"
        type="button"
        class="study-list__explore"
        @click="exploreStudies"
      >
        {{ t('study_list.explore') }}
        <q-icon name="arrow_forward" size="16px" />
      </button>
      <q-input
        v-model="query"
        class="study-list__search"
        outlined
        dense
        clearable
        color="grey-10"
        :debounce="150"
        :placeholder="t('study_list.search')"
        :aria-label="t('study_list.search')"
      >
        <template #prepend>
          <q-icon name="search" />
        </template>
      </q-input>
      <!-- in a narrow list the column headers are hidden: the sort is a menu -->
      <q-select
        v-model="sortChoice"
        class="study-list__sort"
        outlined
        dense
        emit-value
        map-options
        :options="sortOptions"
        :label="t('study_list.sort_by')"
      />
    </div>

    <q-linear-progress v-if="loading && ready" indeterminate color="grey-8" size="2px" />

    <div v-if="failed" class="study-list__state">
      <p>{{ t('study_list.error') }}</p>
      <q-btn flat no-caps color="grey-10" :label="t('study_list.retry')" @click="load" />
    </div>
    <div v-else-if="!ready" class="study-list__state">
      <q-spinner-dots color="grey-6" size="40px" />
      <p>{{ t('study_list.loading') }}</p>
    </div>
    <div v-else-if="!sorted.length" class="study-list__state" role="status">
      <template v-if="query">
        <p>{{ t('study_list.none_found', { query }) }}</p>
        <q-btn flat no-caps color="grey-10" :label="t('study_list.clear_search')" @click="query = ''" />
      </template>
      <p v-else>{{ t('study_list.none_filtered') }}</p>
    </div>

    <template v-else>
      <div class="study-list__head">
        <button
          v-for="column in columns"
          :key="column.area"
          type="button"
          class="study-list__th"
          :class="[`study-list__th--${column.area}`, { 'study-list__th--active': column.key === sort.key }]"
          :disabled="!column.key"
          @click="column.key && sortBy(column.key)"
        >
          {{ column.label }}
          <q-icon v-if="column.key" :name="arrow(column.key)" size="14px" class="study-list__arrow" />
        </button>
      </div>

      <ul class="study-list__rows">
        <li v-for="study in pageRows" :key="study.identifier" class="study-row" @click="onRowClick($event, study)">
          <router-link :to="studyLink(study)" class="study-row__name">{{ studyTitle(study) }}</router-link>
          <div class="study-row__facts">
            <div class="study-row__location" :title="placesTitle(study)">
              <span>{{ countriesText(study) }}</span>
              <span v-if="study.cities.length" class="study-row__cities">{{ citiesText(study) }}</span>
            </div>
            <div class="study-row__years">{{ yearsText(study) }}</div>
            <div class="study-row__count study-row__count--buildings">
              <span class="study-row__number">{{ study.buildings_count }}</span>
              <span class="study-row__counted">{{ t('buildings_with_count', study.buildings_count) }}</span>
            </div>
            <div class="study-row__count study-row__count--datasets">
              <span class="study-row__number">{{ study.datasets_count }}</span>
              <span class="study-row__counted">{{ t('datasets_with_count', study.datasets_count) }}</span>
            </div>
          </div>
          <div v-if="study.description" class="study-row__about">
            <p
              class="study-row__description"
              :class="{ 'study-row__description--open': expanded.has(study.identifier) }"
            >
              {{ study.description }}
            </p>
            <button
              v-if="study.description.length > LONG_DESCRIPTION"
              type="button"
              class="study-row__toggle"
              :aria-expanded="expanded.has(study.identifier)"
              @click="toggle(study)"
            >
              {{ expanded.has(study.identifier) ? t('study_list.less') : t('study_list.more') }}
            </button>
          </div>
          <q-icon name="chevron_right" size="20px" class="study-row__go" />
        </li>
      </ul>

      <div v-if="pages > 1" class="study-list__pages">
        <q-pagination
          v-model="page"
          :max="pages"
          :max-pages="7"
          direction-links
          boundary-numbers
          flat
          color="grey-8"
          active-design="unelevated"
          active-color="primary"
          active-text-color="white"
          :ripple="false"
          @update:model-value="toTop"
        />
      </div>
    </template>
  </section>
</template>

<script setup lang="ts">
/**
 * The studies the applied filters keep, as a list to search, sort and page:
 * each row gives the study's place, years and counts, and opens the study.
 */
import type { StudySummary } from '@/models';
import { exploreFilter, exploreRange } from '@/api/explore';
import { useExploreRequest } from '@/composables/useExploreQuery';
import { notifyError } from '@/utils/notify';
import { countryLabel } from '@/utils/options';
import { foldText, yearsRange } from '@/utils/strings';

type SortKey = 'name' | 'years' | 'buildings' | 'datasets';

const PER_PAGE = 20;
/** longer descriptions are cut at two lines, with a button to read them whole */
const LONG_DESCRIPTION = 180;
const SHOWN_COUNTRIES = 2;

const { t } = useI18n();
const catalogStore = useCatalogStore();
const filtersStore = useFiltersStore();
const exploreStore = useExploreStore();
const studiesRequest = useExploreRequest('metadata');
const router = useRouter();

const top = useTemplateRef<HTMLElement>('top');
const studies = ref<StudySummary[]>([]);
const studiesLoaded = ref(false);
const loadingStudies = ref(false);
const studiesFailed = ref(false);
/** the identifiers of the studies the filters keep, null until known */
const kept = ref<Set<string> | null>(null);

const query = ref<string | null>('');
const sort = ref<{ key: SortKey; desc: boolean }>({ key: 'name', desc: false });
const page = ref(1);
const expanded = ref(new Set<string>());

const ready = computed(() => studiesLoaded.value && kept.value !== null);
const loading = computed(() => loadingStudies.value || studiesRequest.loading.value);
const failed = computed(() => studiesFailed.value || !!studiesRequest.error.value);

const columns = computed<{ area: string; key: SortKey | null; label: string }[]>(() => [
  { area: 'name', key: 'name', label: t('study_list.study') },
  { area: 'location', key: null, label: t('study_list.location') },
  { area: 'years', key: 'years', label: t('study_list.years') },
  { area: 'buildings', key: 'buildings', label: t('study_list.buildings') },
  { area: 'datasets', key: 'datasets', label: t('study_list.datasets') },
]);

const sortOptions = computed(() => [
  { value: 'name:asc', label: t('study_list.sort_name') },
  { value: 'years:desc', label: t('study_list.sort_newest') },
  { value: 'years:asc', label: t('study_list.sort_oldest') },
  { value: 'buildings:desc', label: t('study_list.sort_buildings') },
  { value: 'datasets:desc', label: t('study_list.sort_datasets') },
]);

const sortChoice = computed({
  get: () => `${sort.value.key}:${sort.value.desc ? 'desc' : 'asc'}`,
  set: (value: string) => {
    const [key, direction] = value.split(':');
    sort.value = { key: key as SortKey, desc: direction === 'desc' };
  },
});

/** each study with its searchable text, folded once */
const indexed = computed(() => studies.value.map((study) => ({ study, text: searchText(study) })));

const filtered = computed(() => indexed.value.filter(({ study }) => kept.value?.has(study.identifier)));

/** the filtered studies holding every word of the search */
const matched = computed(() => {
  const words = foldText(query.value ?? '')
    .split(/\s+/)
    .filter(Boolean);
  return filtered.value.filter(({ text }) => words.every((word) => text.includes(word))).map(({ study }) => study);
});

const sorted = computed(() => {
  const { key, desc } = sort.value;
  const sign = desc ? -1 : 1;
  return [...matched.value].sort((a, b) => {
    if (key === 'name') return sign * byName(a, b);
    const [x, y] = [sortValue(a, key), sortValue(b, key)];
    // a study without years goes last, whatever the direction
    if (x === null || y === null) return x === y ? byName(a, b) : x === null ? 1 : -1;
    return sign * (x - y) || byName(a, b);
  });
});

const pages = computed(() => Math.ceil(sorted.value.length / PER_PAGE));
const pageRows = computed(() => sorted.value.slice((page.value - 1) * PER_PAGE, page.value * PER_PAGE));

/** the list's title: how many studies it shows, and what keeps them, the filters or the search */
const countLabel = computed(() => {
  const count = matched.value.length;
  const search = query.value?.trim();
  const narrowed = filtered.value.length < studies.value.length;
  if (search) return t(narrowed ? 'study_list.found_filtered' : 'study_list.found', { query: search, count }, count);
  return t(narrowed ? 'study_list.filtered' : 'study_list.all', count);
});

onMounted(load);
watch(() => filtersStore.updates, applyFilters);
watch([query, sort, kept], () => (page.value = 1));

function load() {
  void loadStudies();
  void applyFilters();
}

async function loadStudies() {
  studiesFailed.value = false;
  loadingStudies.value = true;
  try {
    studies.value = (await catalogStore.loadStudySummaries(0, 1000)).data;
    studiesLoaded.value = true;
  } catch (err: unknown) {
    studiesFailed.value = true;
    notifyError(err);
  } finally {
    loadingStudies.value = false;
  }
}

/** Keep the studies the applied filters keep: the ones the filter bar and the charts count. */
async function applyFilters() {
  const parameters = exploreStore.parameters.length ? { parameters: [...exploreStore.parameters] } : {};
  const result = await studiesRequest.load({
    entity: 'studies',
    by: ['study'],
    filter: exploreFilter(),
    ...exploreRange(),
    ...parameters,
  });
  // null: a later load took over, or the request failed and shows as an error
  if (!result) return;
  kept.value = new Set(result.buckets.flatMap((bucket) => (bucket.key[0] ? [bucket.key[0]] : [])));
}

/** what a search looks through: the name, the description and the places */
function searchText(study: StudySummary) {
  const places = [...study.countries.map(countryLabel), ...study.cities];
  return foldText([study.name, study.description, study.identifier, ...places].join(' '));
}

/** the study's name, or its identifier when it has none: a study may be published without a name */
function studyTitle(study: StudySummary) {
  return study.name || study.identifier;
}

function byName(a: StudySummary, b: StudySummary) {
  return studyTitle(a).localeCompare(studyTitle(b), undefined, { sensitivity: 'base' });
}

function sortValue(study: StudySummary, key: Exclude<SortKey, 'name'>): number | null {
  if (key === 'years') return study.start_year ?? study.end_year;
  return key === 'buildings' ? study.buildings_count : study.datasets_count;
}

/** the order a first click on a column gives: names A to Z, years and counts largest first */
function startsDesc(key: SortKey) {
  return key !== 'name';
}

/** A click on a column header sorts by it; a second click turns the order around. */
function sortBy(key: SortKey) {
  const desc = sort.value.key === key ? !sort.value.desc : startsDesc(key);
  sort.value = { key, desc };
}

/** a column's arrow: the order of the list when sorted by it, else the order a click gives */
function arrow(key: SortKey) {
  const desc = sort.value.key === key ? sort.value.desc : startsDesc(key);
  return desc ? 'arrow_downward' : 'arrow_upward';
}

function yearsText(study: StudySummary) {
  return yearsRange(study.start_year, study.end_year) ?? t('study_list.no_years');
}

function countriesText(study: StudySummary) {
  const names = study.countries.map(countryLabel).sort();
  const more = names.length - SHOWN_COUNTRIES;
  return more > 0 ? `${names.slice(0, SHOWN_COUNTRIES).join(', ')} +${more}` : names.join(', ');
}

/** the city names alone: the summary gives them as "city, country code" */
function cityNames(study: StudySummary) {
  return [...new Set(study.cities.map((city) => city.slice(0, city.lastIndexOf(', '))))].sort();
}

function citiesText(study: StudySummary) {
  return cityNames(study).join(', ');
}

function placesTitle(study: StudySummary) {
  return [study.countries.map(countryLabel).sort().join(', '), citiesText(study)].filter(Boolean).join('\n');
}

function studyLink(study: StudySummary) {
  return { path: '/study', query: { id: study.identifier } };
}

function toggle(study: StudySummary) {
  if (expanded.value.has(study.identifier)) expanded.value.delete(study.identifier);
  else expanded.value.add(study.identifier);
}

/** The whole row opens the study, unless the click was on its link or button, or selected text. */
function onRowClick(event: MouseEvent, study: StudySummary) {
  if ((event.target as HTMLElement).closest('a, button')) return;
  if (window.getSelection()?.toString()) return;
  void router.push(studyLink(study));
}

/**
 * Explore the studies the list shows (#238): the applied filters, and the
 * ones the local search keeps when it narrows the list further. Without a
 * search the filters already say what the list holds, so the pills stay as
 * they are and only the data moves.
 */
function exploreStudies(): void {
  if (query.value?.trim()) {
    filtersStore.study_ids = sorted.value.map((study) => study.identifier);
    filtersStore.notifyUpdate();
  }
  void router.push('/explore');
}

function toTop() {
  top.value?.scrollIntoView({ block: 'start', behavior: 'smooth' });
}
</script>

<style scoped lang="scss">
.study-list {
  // the layout follows the width the list has, not the screen's: the drawers take their share
  container-type: inline-size;
  padding-top: 32px;
  padding-bottom: 48px;
}

// the caption sits on the list: its title over the names, the search's right edge on the end of the header's rule
.study-list__toolbar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 12px 24px;
  margin-bottom: 20px;
}

.study-list__count {
  margin: 0;
  padding-left: 12px;
  font-size: 1.25rem;
  font-weight: 500;
  line-height: 1.3;
  letter-spacing: normal;
  color: $grey-10;
}

// as the selects: a square grey hairline, darker under the pointer, a dark hairline when focused, never a red frame
.study-list__search {
  flex: 0 1 400px;
  margin-left: auto;

  :deep(.q-field__control) {
    border-radius: 2px;

    &:before {
      border-color: $grey-5;
    }

    &:hover:before {
      border-color: $grey-8;
    }
  }

  &.q-field--highlighted :deep(.q-field__control:after) {
    border-width: 1px;
  }
}

.study-list__sort {
  display: none;
  width: 200px;
}

// beside the count, as the row's "More": the same quiet link, a step larger than it
.study-list__explore {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 0 0 1px;
  border: none;
  border-bottom: 1.5px solid $primary;
  background: none;
  font: inherit;
  font-size: 0.875rem;
  font-weight: 500;
  color: $grey-10;
  white-space: nowrap;
  cursor: pointer;
  transition: color 0.15s ease-in-out, border-color 0.15s ease-in-out;

  &:hover {
    color: $primary;
    border-bottom-color: $grey-10;
  }

  &:focus-visible {
    outline: 2px solid $grey-8;
    outline-offset: 2px;
  }
}

.study-list__state {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 8px;
  padding: 64px 16px;
  color: $grey-8;
  text-align: center;
}

// the columns of the header and of the rows
.study-list__head,
.study-row {
  display: grid;
  grid-template-columns: minmax(0, 1fr) 10rem 6rem 6rem 6rem 20px;
  column-gap: 16px;
  padding: 0 12px;
}

.study-list__arrow {
  visibility: hidden;
}

// the names of the columns over a dark rule, as in the other tables of records (.data-table)
.study-list__head {
  grid-template-areas: 'name location years buildings datasets .';
  border-bottom: 1px solid $grey-10;
}

.study-list__th {
  display: flex;
  align-items: center;
  gap: 4px;
  padding: 10px 0;
  border: none;
  background: none;
  font: inherit;
  font-size: 0.75rem;
  font-weight: 500;
  letter-spacing: 0.04em;
  text-transform: uppercase;
  color: $grey-7;
  cursor: pointer;

  &:hover:enabled,
  &--active {
    color: $grey-10;
  }

  // the arrow of the order a click gives, under the pointer: lighter than the arrow of the order shown
  &:hover:enabled .study-list__arrow {
    visibility: visible;
    color: $grey-6;
  }

  &--active .study-list__arrow,
  &--active:hover:enabled .study-list__arrow {
    visibility: visible;
    color: inherit;
  }

  &:disabled {
    cursor: default;
  }

  &--name {
    grid-area: name;
  }
  &--location {
    grid-area: location;
  }
  &--years {
    grid-area: years;
  }
  &--buildings {
    grid-area: buildings;
    justify-content: flex-end;
  }
  &--datasets {
    grid-area: datasets;
    justify-content: flex-end;
  }
}

.study-list__rows {
  margin: 0;
  padding: 0;
  list-style: none;
}

.study-row {
  grid-template-areas:
    'name location years buildings datasets go'
    'about location years buildings datasets go';
  align-items: start;
  margin: 0;
  padding-top: 16px;
  padding-bottom: 16px;
  border-bottom: 1px solid $grey-3;
  cursor: pointer;

  // the row under the pointer, or whose name has the keyboard's focus: a grey band with a red bar on its left edge,
  // its name and arrow red, as the EPFL links turn. At once, without a fade, and nothing moves
  &:hover,
  &:has(.study-row__name:focus-visible) {
    background: $grey-2;
    box-shadow: inset 3px 0 0 $primary;

    .study-row__name,
    .study-row__go {
      color: $primary;
    }
  }
}

.study-row__name {
  grid-area: name;
  font-size: 1rem;
  font-weight: 500;
  line-height: 1.4;
  color: $grey-10;

  // the row shows the focus
  &:focus-visible {
    outline: none;
  }
}

// the facts are cells of the row's grid, in a narrow list a line under the name
.study-row__facts {
  display: contents;
  font-size: 0.875rem;
  color: $grey-9;
}

.study-row__location {
  grid-area: location;
  display: flex;
  flex-direction: column;
  min-width: 0;
  padding-top: 2px;
}

.study-row__cities {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  font-size: 0.8125rem;
  color: $grey-7;
}

.study-row__years {
  grid-area: years;
  padding-top: 2px;
  font-variant-numeric: tabular-nums;
}

.study-row__count {
  padding-top: 2px;
  text-align: right;
  font-variant-numeric: tabular-nums;

  &--buildings {
    grid-area: buildings;
  }
  &--datasets {
    grid-area: datasets;
  }
}

.study-row__counted {
  display: none;
}

.study-row__about {
  grid-area: about;
  margin-top: 4px;
}

.study-row__description {
  display: -webkit-box;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;
  line-clamp: 2;
  overflow: hidden;
  max-width: 75ch;
  margin: 0;
  font-size: 0.875rem;
  line-height: 1.5;
  color: $grey-8;

  &--open {
    display: block;
  }
}

// "More": a link as the app draws them (a.epfl), dark with a red underline, red under the pointer
.study-row__toggle {
  margin-top: 2px;
  padding: 0;
  border: none;
  background: none;
  font: inherit;
  font-size: 0.8125rem;
  font-weight: 500;
  color: $grey-10;
  text-decoration: underline;
  text-decoration-color: $primary;
  text-decoration-thickness: min(0.08em, 0.1rem);
  text-underline-offset: 0.14em;
  cursor: pointer;
  transition: color 0.15s ease-in-out;

  &:hover {
    color: $primary;
    text-decoration-color: $grey-10;
  }

  &:focus-visible {
    outline: 2px solid $grey-8;
    outline-offset: 2px;
  }
}

// on the line of the name, as the other facts
.study-row__go {
  grid-area: go;
  margin-top: 1px;
  color: $grey-6;
}

.study-list__pages {
  display: flex;
  justify-content: center;
  margin-top: 24px;

  // the pages as square as the rest
  :deep(.q-btn) {
    border-radius: 2px;
  }
}

// a narrow list: the facts go on one line under the name, the sort is a menu
@container (max-width: 760px) {
  .study-list__sort {
    display: block;
  }

  // the title on a line of its own, the search and the sort under it
  .study-list__count {
    flex-basis: 100%;
    padding-left: 4px;
  }

  .study-list__search {
    flex: 1 1 200px;
    margin-left: 0;
  }

  .study-list__head {
    display: none;
  }

  .study-row {
    grid-template-columns: minmax(0, 1fr);
    grid-template-areas:
      'name'
      'facts'
      'about';
    padding-left: 4px;
    padding-right: 4px;
  }

  .study-row__facts {
    grid-area: facts;
    display: flex;
    flex-wrap: wrap;
    gap: 2px 0;
    margin-top: 4px;

    > * + *::before {
      content: '·';
      margin: 0 8px;
      color: $grey-6;
    }
  }

  .study-row__location,
  .study-row__years,
  .study-row__count {
    display: block;
    padding-top: 0;
  }

  .study-row__cities,
  .study-row__number,
  .study-row__go {
    display: none;
  }

  .study-row__counted {
    display: inline;
  }
}
</style>
