<template>
  <q-page>
    <ExploreHero />
    <CompareDialog />
    <CompareDropOverlay />
    <ExploreChapter :title="t('explore_chapters.collection.title')" :lead="t('explore_chapters.collection.lead')">
      <!-- the building types rank with the first two: as wide as they are -->
      <FigureGrid>
        <MetadataFigure
          v-if="exploreStore.schema"
          :aspect="t('explore_figures.by_country.aspect')"
          :title="t('explore_figures.by_country.title')"
          :path="['country', 'region', 'city', 'study']"
        />
        <CoverageFigure v-if="exploreStore.schema" :path="['country', 'region', 'city', 'study']" />
        <MetadataFigure
          v-if="exploreStore.schema"
          :aspect="t('explore_figures.by_building_type.aspect')"
          :title="t('explore_figures.by_building_type.title')"
          :path="['building_type', 'country', 'region', 'city', 'study']"
        />
        <PeriodFigure
          :eyebrow="t('explore_figures.measurement_period.eyebrow')"
          :title="t('explore_figures.measurement_period.title')"
        />
      </FigureGrid>
      <FigureGrid :columns="3">
        <MetadataFigure
          v-if="exploreStore.schema"
          :aspect="t('explore_figures.by_climate_zone.aspect')"
          :title="t('explore_figures.by_climate_zone.title')"
          :key="`climate-${scheme}`"
          :path="inActive(['climate_group', 'climate_zone', 'country', 'region', 'city', 'study'])"
          layout="stacked"
          :limit="4"
        />
        <MetadataFigure
          v-if="exploreStore.schema"
          :aspect="t('explore_figures.by_ventilation.aspect')"
          :title="t('explore_figures.by_ventilation.title')"
          :path="['ventilation', 'ventilation_type', 'space_type', 'study']"
          layout="stacked"
          :limit="4"
        />
        <MonthlyFigure
          v-if="exploreStore.schema"
          :eyebrow="t('explore_figures.records_by_month.eyebrow')"
          :title="t('explore_figures.records_by_month.title')"
        />
      </FigureGrid>
      <!-- the bands keep their order: every band and "Unknown" fit under the limit -->
      <FigureGrid :columns="3">
        <MetadataFigure
          v-if="exploreStore.schema"
          :aspect="t('explore_figures.by_space_type.aspect')"
          :title="t('explore_figures.by_space_type.title')"
          :definition="t('explore_figures.by_space_type.definition')"
          entity="spaces"
          :path="['space_type', 'country', 'region', 'city', 'study']"
          layout="stacked"
          :limit="6"
        />
        <MetadataFigure
          v-if="exploreStore.schema"
          :aspect="t('explore_figures.by_time_resolution.aspect')"
          :title="t('explore_figures.by_time_resolution.title')"
          :definition="t('explore_figures.by_time_resolution.definition')"
          :path="['time_resolution', 'parameter', 'study']"
          layout="stacked"
          :limit="7"
        />
        <MetadataFigure
          v-if="exploreStore.schema"
          :aspect="t('explore_figures.by_study_duration.aspect')"
          :title="t('explore_figures.by_study_duration.title')"
          :definition="t('explore_figures.by_study_duration.definition')"
          entity="studies"
          :path="['study_duration', 'study']"
          layout="stacked"
          :limit="6"
        />
      </FigureGrid>
    </ExploreChapter>
    <ExploreChapter
      :title="t('explore_chapters.completeness.title')"
      :lead="t('explore_chapters.completeness.lead')"
      :ready="exploreStore.schemaSettled"
    >
      <AvailabilityFigure
        :eyebrow="t('explore_figures.metadata_availability.eyebrow')"
        :title="t('explore_figures.metadata_availability.title')"
      />
    </ExploreChapter>
    <ExploreChapter
      :title="t('explore_chapters.reference.title')"
      :lead="t('explore_chapters.reference.lead')"
      :ready="exploreStore.schemaSettled"
    >
      <DistributionFigure
        v-if="exploreStore.schema"
        :eyebrow="t('explore_figures.distribution.eyebrow')"
        :title="t('explore_figures.distribution.title')"
      />
      <ExceedanceFigure
        v-if="exploreStore.schema"
        :eyebrow="t('explore_figures.exceedance.eyebrow')"
        :title="t('explore_figures.exceedance.title')"
      />
      <PatternFigure
        v-if="exploreStore.schema"
        :eyebrow="t('explore_figures.pattern.eyebrow')"
        :title="t('explore_figures.pattern.title')"
      />
    </ExploreChapter>
    <ExploreChapter
      :title="t('explore_chapters.relationships.title')"
      :lead="t('explore_chapters.relationships.lead')"
      :ready="exploreStore.schemaSettled"
    >
      <FigureGrid :columns="3">
        <GroupFigure
          v-if="exploreStore.schema"
          :aspect="t('explore_figures.groups.ventilation.aspect')"
          :title="t('explore_figures.groups.ventilation.title')"
          :path="['ventilation_type']"
        />
        <GroupFigure
          v-if="exploreStore.schema"
          :aspect="t('explore_figures.groups.climate.aspect')"
          :title="t('explore_figures.groups.climate.title')"
          :key="`climate-groups-${scheme}`"
          :path="inActive(['climate_group', 'climate_zone'])"
        />
        <GroupFigure
          v-if="exploreStore.schema"
          :aspect="t('explore_figures.groups.building.aspect')"
          :title="t('explore_figures.groups.building.title')"
          :path="['building_type']"
        />
      </FigureGrid>
      <RelationshipFigure v-if="exploreStore.schema" :title="t('explore_figures.relationship.title')" />
      <CorrelationFigure
        v-if="exploreStore.schema"
        :eyebrow="t('explore_figures.correlation.eyebrow')"
        :title="t('explore_figures.correlation.title')"
      />
      <PairFigure
        v-if="exploreStore.schema"
        :eyebrow="t('explore_figures.pair.eyebrow')"
        :title="t('explore_figures.pair.title')"
      />
    </ExploreChapter>
  </q-page>
</template>

<script setup lang="ts">
import ExploreHero from '@/components/explore/ExploreHero.vue';
import ExploreChapter from '@/components/explore/ExploreChapter.vue';
import FigureGrid from '@/components/explore/FigureGrid.vue';
import MetadataFigure from '@/components/explore/MetadataFigure.vue';
import CoverageFigure from '@/components/explore/CoverageFigure.vue';
import PeriodFigure from '@/components/explore/PeriodFigure.vue';
import MonthlyFigure from '@/components/explore/MonthlyFigure.vue';
import AvailabilityFigure from '@/components/explore/AvailabilityFigure.vue';
import DistributionFigure from '@/components/explore/DistributionFigure.vue';
import ExceedanceFigure from '@/components/explore/ExceedanceFigure.vue';
import PatternFigure from '@/components/explore/PatternFigure.vue';
import GroupFigure from '@/components/explore/GroupFigure.vue';
import RelationshipFigure from '@/components/explore/RelationshipFigure.vue';
import CorrelationFigure from '@/components/explore/CorrelationFigure.vue';
import PairFigure from '@/components/explore/PairFigure.vue';
import CompareDialog from '@/components/compare/CompareDialog.vue';
import CompareDropOverlay from '@/components/compare/CompareDropOverlay.vue';
import { useClimateDimensions } from '@/composables/useClimateDimensions';

const { t } = useI18n();
const exploreStore = useExploreStore();
// the climate figures in the reader's scheme, built anew when it changes (#235)
const { scheme, inActive } = useClimateDimensions();

onMounted(() => {
  void exploreStore.loadSchema();
  // chart labels of studies drilled into
  void exploreStore.loadStudyNames();
});
</script>
