<template>
  <ChartCard :eyebrow="eyebrowText" :title="title" :note="note">
    <template #actions>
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
  </ChartCard>
</template>

<script setup lang="ts">
/**
 * Entities counted per category, ranked; a click on a row goes down the
 * path one level, the table header tells where the drill stands. A menu
 * picks the entity counted.
 */
import ChartCard from '@/components/explore/ChartCard.vue';
import DrillPath, { type DrillStep } from '@/components/explore/DrillPath.vue';
import FigureMenu from '@/components/explore/FigureMenu.vue';
import RankedBars from '@/components/explore/RankedBars.vue';
import type { RankedRow } from '@/components/explore/ranked';
import { isUnknownKey } from '@/components/plots/charts';
import { useChartFormat } from '@/composables/useChartFormat';
import { useMetadataDrill } from '@/composables/useMetadataDrill';
import type { ExploreBucket, ExploreDimension, ExploreEntity } from '@/models';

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
const i18n = useI18n();
const { t } = i18n;
const exploreStore = useExploreStore();
const { withPollutants } = useChartFormat();

/**
 * The entities that each counted one lies within: a key of theirs is one per
 * entity counted. A key of another entity can be several, e.g. the countries
 * of a dataset's study.
 */
const WITHIN: Record<ExploreEntity, ExploreDimension['entity'][]> = {
  studies: ['study'],
  datasets: ['dataset', 'study'],
  buildings: ['building', 'study'],
  spaces: ['space', 'building', 'study'],
  instruments: ['instrument', 'study'],
};

/** the entity the menu picked */
const counted = ref<ExploreEntity>(props.entity);
const countOptions = computed(() =>
  props.entities.map((value) => ({ value, label: t(`explore_figures.entities.${value}`) })),
);

const { result, loading, error, empty, stack, shown, chain, clickable, drills, selectedKeys, popTo, label, select } =
  useMetadataDrill(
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

/** "country" (1) or "countries" (2), the dimension label when not translated */
function levelName(dimension: ExploreDimension, count: number): string {
  const key = `explore_figures.level_names.${dimension.key}`;
  return i18n.te(key) ? t(key, count) : dimension.label.toLowerCase();
}

/** "dataset" (1) or "datasets" (2) */
function entityName(count: number): string {
  return t(`explore_figures.entity_names.${shownEntity.value}`, count);
}

function capitalized(text: string): string {
  return text.charAt(0).toUpperCase() + text.slice(1);
}

/** what one bar is, at the level shown; an entity counts in several bars when the level is not one of its own; then the definition */
const note = computed(() => {
  const dimension = shown.value?.level.dimension;
  if (!dimension) return '';
  const parts = [t('explore_figures.counted_reading', { level: levelName(dimension, 1), entities: entityName(2) })];
  if (!WITHIN[shownEntity.value].includes(dimension.entity)) {
    parts.push(t('explore_figures.counted_overlap', { entity: entityName(1), levels: levelName(dimension, 2) }));
  }
  if (props.definition) parts.push(props.definition);
  return parts.join(' ');
});

/** the drill path: the levels gone through, the one shown, those below */
const steps = computed<DrillStep[]>(() =>
  chain.value.map((dimension, i) => ({
    label: capitalized(levelName(dimension, 2)),
    state: i < stack.value.length - 1 ? 'past' : i === stack.value.length - 1 ? 'current' : 'next',
  })),
);

/**
 * One row per known key, in the order received; missing and 'unknown' keys
 * summed into a last "Unknown" row, which drills into all of them; it opens
 * nothing and sets no global filter, those take a single key.
 */
const rows = computed<RankedRow<ExploreBucket>[]>(() => {
  const value = shown.value;
  if (!value) return [];
  const dimension = value.level.dimension;
  const known = value.result.buckets.filter((bucket) => !isUnknownKey(bucket.key[0]));
  const unknown = value.result.buckets.filter((bucket) => isUnknownKey(bucket.key[0]));
  const out: RankedRow<ExploreBucket>[] = known.map((bucket) => ({
    key: bucket.key[0] as string,
    label: label(dimension, bucket.key[0]),
    value: bucket.n,
    clickable: clickable.value,
    data: bucket,
  }));
  if (unknown.length) {
    const n = unknown.reduce((sum, bucket) => sum + bucket.n, 0);
    out.push({
      key: 'unknown',
      label: label(dimension, null),
      value: n,
      clickable: clickable.value && drills.value,
      data: { key: [null], n },
    });
  }
  return out;
});

/** in `filter` mode, the keys in the global filters; else every row */
const highlighted = computed(() =>
  selectedKeys.value.size ? [...selectedKeys.value] : undefined,
);

/** what a click on a row does, said under the chart; the header says which level is next */
const hint = computed(() => {
  const level = shown.value?.level;
  if (!level || !clickable.value) return '';
  if (props.click === 'filter') return t('explore_figures.hint_filter');
  // the level shown, not the one loading: the stack moves first; a drill can
  // skip a level, so where the level stands in the path, not in the stack
  return props.path.indexOf(level.dimension.key) + 1 < props.path.length
    ? t('explore_figures.hint_drill')
    : t('explore_figures.hint_open');
});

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
