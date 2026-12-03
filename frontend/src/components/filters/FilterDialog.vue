<template>
  <q-dialog
    :model-value="modelValue"
    :maximized="small"
    :transition-show="small ? 'slide-up' : 'scale'"
    :transition-hide="small ? 'slide-down' : 'scale'"
    @update:model-value="(value) => emit('update:modelValue', value)"
    @before-show="open"
    @show="revealTab"
  >
    <q-card class="filter-dialog">
      <nav ref="nav" class="filter-dialog__nav" :aria-label="t('filter_dialog.sections_label')">
        <button
          v-for="key in FILTER_SECTIONS"
          :key="key"
          type="button"
          class="filter-dialog__tab"
          :class="{ 'filter-dialog__tab--current': key === current }"
          :aria-current="key === current ? 'true' : undefined"
          @click="current = key"
        >
          <span class="filter-dialog__tab-title">
            {{ t(`filter_dialog.sections.${key}.title`) }}
            <span v-if="activeCount(draft, key)" class="filter-dialog__badge">{{ activeCount(draft, key) }}</span>
          </span>
          <span class="filter-dialog__tab-summary">{{ summaryOf(key) }}</span>
        </button>
        <q-space />
        <q-btn outline no-caps color="grey-8" class="filter-dialog__clear-all" :label="t('filter_dialog.clear_all')" @click="clearAll" />
      </nav>
      <section class="filter-dialog__main">
        <header class="filter-dialog__header">
          <!-- full screen, the tabs name the section: the title names the dialog -->
          <h2 class="filter-dialog__title">{{ small ? t('filters') : t(`filter_dialog.sections.${current}.title`) }}</h2>
          <q-btn v-close-popup flat round dense icon="close" :aria-label="t('ranked_bars.close')" />
        </header>
        <div class="filter-dialog__body">
          <component :is="SECTIONS[current]" :key="current" />
        </div>
        <footer class="filter-dialog__footer">
          <q-btn
            outline
            no-caps
            color="grey-8"
            :label="small ? t('filter_dialog.clear') : t('filter_dialog.clear_section', { section: t(`filter_dialog.sections.${current}.title`) })"
            @click="clearSection(draft, current)"
          />
          <q-btn
            unelevated
            no-caps
            color="grey-10"
            :loading="total.loading.value"
            :label="t('filter_dialog.show', total.count.value ?? 0)"
            @click="apply"
          />
        </footer>
      </section>
    </q-card>
  </q-dialog>
</template>

<script setup lang="ts">
/**
 * The explore filters in one dialog, a section at a time. It edits a draft
 * of the applied filters: the counts follow the draft as it changes, and
 * "Show N datasets" applies it at once; closing drops it.
 */
import BuildingsSection from '@/components/filters/BuildingsSection.vue';
import MeasurementSection from '@/components/filters/MeasurementSection.vue';
import PeopleSection from '@/components/filters/PeopleSection.vue';
import PollutantsSection from '@/components/filters/PollutantsSection.vue';
import SpacesSection from '@/components/filters/SpacesSection.vue';
import WhereSection from '@/components/filters/WhereSection.vue';
import YearsSection from '@/components/filters/YearsSection.vue';
import { exploreFilter, exploreRange } from '@/api/explore';
import {
  FILTER_DRAFT,
  FILTER_SECTIONS,
  activeCount,
  appliedDraft,
  applyDraft,
  clearSection,
  defaultDraft,
  type FilterSection,
} from '@/composables/useFilterDraft';
import { useExploreQuery } from '@/composables/useExploreQuery';
import { useFilterSummary } from '@/composables/useFilterSummary';
import { DEFAULT_MEASUREMENT_YEARS, rebound } from '@/stores/filters';
import type { ExploreParams } from '@/models';
import { debounce, useQuasar } from 'quasar';

interface Props {
  modelValue: boolean;
  /** the section the dialog opens on */
  section?: FilterSection;
}

const props = withDefaults(defineProps<Props>(), { section: 'pollutants' });
const emit = defineEmits<{ 'update:modelValue': [value: boolean] }>();
const { t } = useI18n();
const summary = useFilterSummary();
const $q = useQuasar();

/** a phone or tablet: the dialog takes the whole screen, its buttons at the bottom */
const small = computed(() => $q.screen.lt.md);

const SECTIONS: Record<FilterSection, Component> = {
  pollutants: PollutantsSection,
  years: YearsSection,
  where: WhereSection,
  buildings: BuildingsSection,
  spaces: SpacesSection,
  people: PeopleSection,
  measurement: MeasurementSection,
};

const draft = reactive(appliedDraft());
provide(FILTER_DRAFT, draft);
const current = ref<FilterSection>(props.section);
const nav = ref<HTMLElement | null>(null);

/** Scroll the current tab into view: the tabs scroll sideways on a small screen. */
function revealTab(): void {
  void nextTick(() => {
    nav.value?.querySelector('.filter-dialog__tab--current')?.scrollIntoView({ block: 'nearest', inline: 'center' });
  });
}
watch(current, revealTab);

// the years holding records may load after the draft was copied: it moves with them
watch(
  () => ({ ...DEFAULT_MEASUREMENT_YEARS }),
  (next, previous) => {
    draft.measurement_years = rebound(draft.measurement_years, previous, next);
  },
);

/** Start from the applied filters, on the section asked for. */
function open(): void {
  Object.assign(draft, appliedDraft());
  current.value = props.section;
  // the applied filters count at once; the edits that follow wait for a pause
  recount.cancel();
  counted.value = countParams();
}

/** the datasets the draft leaves, with a selected pollutant when there are some */
function countParams(): ExploreParams | null {
  return props.modelValue
    ? {
        entity: 'datasets',
        by: ['study'],
        filter: exploreFilter(draft),
        ...exploreRange(draft),
        ...(draft.parameters.length ? { parameters: [...draft.parameters] } : {}),
      }
    : null;
}

/**
 * The count follows the draft 300 ms after its last edit: a slider drag or a
 * run of clicks sends one request, not one for each step. A closed dialog
 * stops counting at once.
 */
const counted = shallowRef<ExploreParams | null>(countParams());
const recount = debounce(() => (counted.value = countParams()), 300);
watch(
  countParams,
  (next) => {
    if (next) return recount();
    recount.cancel();
    counted.value = null;
  },
  { deep: true },
);
onBeforeUnmount(() => recount.cancel());
const totalQuery = useExploreQuery('metadata', () => counted.value);
const total = {
  count: computed(() => totalQuery.result.value?.meta.n ?? null),
  loading: totalQuery.loading,
};

function summaryOf(section: FilterSection): string {
  const values = summary.values(draft, section);
  return values.length ? values.join(' · ') : t(`filter_dialog.sections.${section}.subtitle`);
}

function clearAll(): void {
  Object.assign(draft, defaultDraft());
}

function apply(): void {
  applyDraft(draft);
  emit('update:modelValue', false);
}
</script>

<style scoped lang="scss">
.filter-dialog {
  display: grid;
  grid-template-columns: 240px minmax(0, 1fr);
  width: 1180px;
  max-width: 96vw;
  // seven sections: the tabs scroll when the screen is shorter
  height: 640px;
  max-height: 92vh;
  border-radius: 4px;
  overflow: hidden;

  // full screen: the title and close on top, then the sections, the filters
  // scrolling in between, and the buttons kept at the bottom
  @media (max-width: $breakpoint-sm-max) {
    grid-template-columns: minmax(0, 1fr);
    grid-template-rows: auto auto minmax(0, 1fr) auto;
    grid-template-areas: 'header' 'nav' 'body' 'footer';
    width: 100%;
    max-width: 100vw;
    height: 100%;
    max-height: 100dvh;
    border-radius: 0;
  }
}

.filter-dialog__nav {
  display: flex;
  flex-direction: column;
  overflow-y: auto;
  background: $grey-3;

  @media (max-width: $breakpoint-sm-max) {
    grid-area: nav;
    flex-direction: row;
    overflow-x: auto;
    overflow-y: hidden;
    scrollbar-width: none;
    border-bottom: 1px solid $grey-4;
  }
}

.filter-dialog__tab {
  display: flex;
  flex-direction: column;
  gap: 4px;
  padding: 14px 12px;
  border: 0;
  background: none;
  font: inherit;
  text-align: left;
  cursor: pointer;
  touch-action: manipulation;
  -webkit-tap-highlight-color: transparent;

  @media (hover: hover) {
    &:hover {
      background: $grey-2;
    }
  }

  @media (max-width: $breakpoint-sm-max) {
    flex-shrink: 0;
    justify-content: center;
    min-height: 48px;
    padding: 0 16px;
    white-space: nowrap;
  }
}

.filter-dialog__tab--current {
  background: white;

  &:hover {
    background: white;
  }
}

.filter-dialog__tab-title {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  font-size: 0.875rem;
  color: $grey-10;
}

.filter-dialog__badge {
  min-width: 18px;
  height: 18px;
  padding: 0 5px;
  border-radius: 9px;
  background: $grey-10;
  font-size: 0.6875rem;
  line-height: 18px;
  text-align: center;
  color: white;
}

.filter-dialog__tab-summary {
  font-size: 0.8125rem;
  line-height: 1.4;
  color: $grey-7;
  // two lines at most, however many values
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;

  @media (max-width: $breakpoint-sm-max) {
    display: none;
  }
}

.filter-dialog__clear-all {
  margin: 12px;

  @media (max-width: $breakpoint-sm-max) {
    display: none;
  }
}

.filter-dialog__main {
  display: flex;
  flex-direction: column;
  min-width: 0;
  min-height: 0;

  // its header, body and footer take their own rows of the dialog grid
  @media (max-width: $breakpoint-sm-max) {
    display: contents;
  }
}

.filter-dialog__header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 20px 24px 8px 32px;

  @media (max-width: $breakpoint-sm-max) {
    grid-area: header;
    padding: 8px 8px 8px 16px;
    padding-top: calc(8px + env(safe-area-inset-top));
    border-bottom: 1px solid $grey-4;
  }
}

.filter-dialog__title {
  margin: 0;
  font-size: 1.5rem;
  font-weight: 400;
  line-height: 1.3;
  color: $grey-10;

  @media (max-width: $breakpoint-sm-max) {
    font-size: 1.125rem;
  }
}

.filter-dialog__body {
  flex: 1;
  min-height: 0;
  padding: 16px 32px 24px;
  overflow-y: auto;

  @media (max-width: $breakpoint-sm-max) {
    grid-area: body;
    padding: 16px;
    overscroll-behavior: contain;
  }
}

.filter-dialog__footer {
  display: flex;
  justify-content: flex-end;
  gap: 12px;
  padding: 16px 32px;
  border-top: 1px solid $grey-4;

  @media (max-width: $breakpoint-sm-max) {
    grid-area: footer;
    gap: 8px;
    padding: 12px 16px;
    padding-bottom: calc(12px + env(safe-area-inset-bottom));
    background: white;

    // two buttons side by side, big enough for a thumb; "Show" gets more room
    :deep(.q-btn) {
      flex: 1 1 0;
      min-width: 0;
      min-height: 48px;
    }

    :deep(.q-btn:last-child) {
      flex-grow: 1.4;
    }
  }
}
</style>
