<template>
  <div class="filter-section" style="--columns: 3">
    <div>
      <div class="filter-section__heading">{{ t('filter_dialog.study') }}</div>
      <q-input
        v-model="studySearch"
        dense
        outlined
        clearable
        :placeholder="t('filter_dialog.search_studies', { count: studyOptions.length })"
        class="q-mb-md"
      >
        <template #prepend><q-icon name="search" size="18px" /></template>
      </q-input>
      <FacetChips v-model="draft.study_ids" :options="matchingStudies" :limit="studySearch ? Infinity : 5" />
    </div>
    <div>
      <div class="filter-section__heading" :title="t('explore_figures.filled_definition')">
        {{ withCaption(t('filter_dialog.instrument_grade'), gradesFilled.caption.value) }}
      </div>
      <FacetChips v-model="draft.instrument_grades" :options="gradeOptions" />
      <p class="filter-section__note">{{ t('filter_dialog.instrument_note') }}</p>
    </div>
    <div>
      <div class="filter-section__heading" :title="t('explore_figures.filled_definition')">
        {{ withCaption(t('filter_dialog.placement'), placementsFilled.caption.value) }}
      </div>
      <FacetList
        v-model="draft.placements"
        :options="placementOptions"
        :limit="5"
        searchable
        :search-placeholder="t('filter_dialog.search_placements', { count: placementOptions.length })"
      />
    </div>
  </div>
</template>

<script setup lang="ts">
/** How it was measured: the study, the grade of the instruments and where they sampled. */
import FacetChips from '@/components/filters/FacetChips.vue';
import FacetList from '@/components/filters/FacetList.vue';
import { sentence, toOptions, withCaption, withNotReported } from '@/components/filters/facets';
import { keyLabel } from '@/components/plots/charts';
import { FILTER_DRAFT } from '@/composables/useFilterDraft';
import { useFacetCounts } from '@/composables/useFacetCounts';
import { useFilledCount } from '@/composables/useFilledCount';

const { t } = useI18n();
const draft = inject(FILTER_DRAFT)!;

const studies = useFacetCounts(draft, { by: ['study'], own: ['study_ids'] });
const grades = useFacetCounts(draft, { by: ['instrument_grade'], own: ['instrument_grades'] });
const placements = useFacetCounts(draft, { by: ['placement'], own: ['placements'] });
const gradesFilled = useFilledCount(draft, {
  entity: 'instruments',
  field: 'equipment_grade_rating',
  own: ['instrument_grades'],
});
const placementsFilled = useFilledCount(draft, { entity: 'instruments', field: 'placement', own: ['placements'] });

const studySearch = ref<string | null>('');

const notReportedLabel = computed(() => t('filter_dialog.not_reported'));

const studyOptions = computed(() => toOptions(studies.counts.value, (key) => keyLabel('study', key)));
const matchingStudies = computed(() => {
  const needle = (studySearch.value || '').trim().toLowerCase();
  return needle ? studyOptions.value.filter((o) => o.label.toLowerCase().includes(needle)) : studyOptions.value;
});
const gradeOptions = computed(() =>
  withNotReported(grades.counts.value, (key) => sentence(keyLabel('instrument_grade', key)), notReportedLabel.value),
);
const placementOptions = computed(() =>
  withNotReported(placements.counts.value, (key) => sentence(key), notReportedLabel.value),
);
</script>
