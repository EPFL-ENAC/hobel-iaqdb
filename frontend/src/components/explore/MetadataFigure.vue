<template>
  <ChartCard :eyebrow="eyebrowText" :title="title" :note="note" note-tip>
    <template #controls>
      <FigureMenu
        :label="t('explore_figures.count_by')"
        :model-value="counted"
        :options="countOptions"
        @update:model-value="(value) => (counted = value)"
      />
    </template>
    <RankedBars
      :rows="rows"
      :limit="limit"
      :label-header="shown ? levelName(shown.level.dimension, 2) : ''"
      :value-header="t(`explore_figures.entities.${shownEntity}`)"
      :highlighted="highlighted"
      :layout="layout"
      :dialog-eyebrow="eyebrowText"
      :dialog-title="title"
      :dialog-note="note"
      :loading="loading"
      @select="(row) => select(row.data, row.label)"
    >
      <template v-if="error" #message>
        <span class="text-negative text-caption">{{ t('plots.error') }}: {{ error }}</span>
      </template>
      <template v-else-if="empty" #message>
        <span class="text-grey-7 text-caption">
          {{ parameterLabels ? t('plots.no_data_for', { parameters: parameterLabels }) : t('plots.no_data') }}
          <span v-if="availableLabels">{{ t('plots.available_parameters', { parameters: availableLabels }) }}</span>
        </span>
      </template>
      <template v-if="chain.length > 1 && shown" #label-header>
        <DrillPath :steps="steps" @pop="popTo" />
      </template>
      <template v-if="hint" #hint>
        <q-icon name="ads_click" size="16px" class="q-mr-xs" />{{ hint }}
      </template>
    </RankedBars>
    <BucketDetails :target="details" @close="closeDetails" @open="openDatasets" />
  </ChartCard>
</template>

<script setup lang="ts">
/**
 * Entities counted per category, ranked; a click on a row goes down the
 * path one level, the table header tells where the drill stands. A menu
 * picks the entity counted.
 */
import BucketDetails from '@/components/explore/BucketDetails.vue';
import ChartCard from '@/components/explore/ChartCard.vue';
import DrillPath from '@/components/explore/DrillPath.vue';
import FigureMenu from '@/components/explore/FigureMenu.vue';
import RankedBars from '@/components/explore/RankedBars.vue';
import { useChartFormat } from '@/composables/useChartFormat';
import { useMetadataDrill } from '@/composables/useMetadataDrill';
import type { ExploreEntity } from '@/models';

interface Props {
  /** what the entities are counted by, e.g. "country": the eyebrow says "Datasets by country" */
  aspect: string;
  title: string;
  /** catalog entity counted per key, until another is picked */
  entity?: ExploreEntity;
  /** the entities the menu offers, in its order */
  entities?: ExploreEntity[];
  /**
   * Dimension keys from /stats/schema, the levels a click goes down through:
   * the chart opens on the first, a click on the last opens its catalog view
   */
  path: string[];
  /** `drill` (default): a click goes down one level; `filter`: it sets the global filter; `none`: read-only */
  click?: 'drill' | 'filter' | 'none';
  /** count only entities that contain the selected parameters */
  withParameters?: boolean;
  /** rows shown before the rest are summed into "Other" */
  limit?: number;
  /** how a row is laid out: `stacked` for narrow figures */
  layout?: 'inline' | 'stacked';
  /** what the aspect is, said after what one bar is */
  definition?: string;
}

const props = withDefaults(defineProps<Props>(), {
  entity: 'datasets',
  entities: () => ['datasets', 'studies', 'buildings', 'spaces'],
  click: 'drill',
  withParameters: true,
  limit: 10,
  layout: 'inline',
  definition: '',
});
const { t } = useI18n();
const exploreStore = useExploreStore();
const { withPollutants } = useChartFormat();

/** the entity the menu picked */
const counted = ref<ExploreEntity>(props.entity);
const countOptions = computed(() =>
  props.entities.map((value) => ({ value, label: t(`explore_figures.entities.${value}`) })),
);

const {
  result,
  loading,
  error,
  empty,
  shown,
  chain,
  selectedKeys,
  popTo,
  levelName,
  reading,
  steps,
  rows,
  hint,
  select,
  details,
  openDatasets,
  closeDetails,
} = useMetadataDrill(
  reactive({
    entity: counted,
    path: toRef(props, 'path'),
    click: toRef(props, 'click'),
    withParameters: toRef(props, 'withParameters'),
  }),
);

/** the entity of the counts shown: the one picked once they have loaded */
const shownEntity = computed<ExploreEntity>(() => shown.value?.level.params.entity ?? counted.value);

/** the selected pollutants, which the figure counts together */
const eyebrowText = computed(() =>
  withPollutants(
    t('explore_figures.counted_by', {
      entities: t(`explore_figures.entities.${shownEntity.value}`),
      aspect: props.aspect,
    }),
    props.withParameters ? exploreStore.parameters : [],
  ),
);

/** what one bar is, at the level shown, then the definition */
const note = computed(() => (reading.value ? [reading.value, props.definition].filter(Boolean).join(' ') : ''));

/** in `filter` mode, the keys in the global filters; else every row */
const highlighted = computed(() =>
  selectedKeys.value.size ? [...selectedKeys.value] : undefined,
);

const parameterLabels = computed(() =>
  props.withParameters
    ? exploreStore.parameters.map(exploreStore.parameterLabel).join(', ')
    : '',
);

const availableLabels = computed(() =>
  (result.value?.meta.available_parameters || [])
    .map(exploreStore.parameterLabel)
    .join(', '),
);
</script>
