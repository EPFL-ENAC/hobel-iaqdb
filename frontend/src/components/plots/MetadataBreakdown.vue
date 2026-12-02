<template>
  <div class="breakdown" :class="{ 'breakdown--loading': loading }">
    <p v-if="error" class="breakdown__note breakdown__note--error">{{ t('plots.error') }}: {{ error }}</p>
    <p v-else-if="empty" class="breakdown__note">{{ t('plots.no_data') }}</p>
    <template v-else-if="rows.length">
      <ol class="breakdown__rows">
        <li
          v-for="row in shown"
          :key="row.key ?? ''"
          class="breakdown__row"
          :class="{ 'breakdown__row--unknown': row.key === null }"
        >
          <span class="breakdown__label">{{ row.label }}</span>
          <span class="breakdown__count">{{ row.value.toLocaleString() }}</span>
          <span class="breakdown__track" aria-hidden="true">
            <span class="breakdown__bar" :style="{ width: `${(row.value / max) * 100}%` }" />
          </span>
        </li>
      </ol>
      <button
        v-if="hidden > 0 || expanded"
        type="button"
        class="figure-link breakdown__more"
        @click="expanded = !expanded"
      >
        {{ expanded ? t('data_hub_overview.show_fewer') : t('data_hub_overview.show_more', { count: hidden }) }}
      </button>
    </template>
  </div>
</template>

<script setup lang="ts">
/**
 * How the entities the filters keep split along one dimension, e.g. the buildings by type: one row per value,
 * its name, its count and a bar, the most counted first and the unknown last. As the filter dialog's lists,
 * the bars are relative to the largest count. The first values are shown, the rest on demand.
 */
import { toSeries } from '@/components/plots/charts';
import { exploreFilter, exploreRange } from '@/api/explore';
import { useExploreQuery } from '@/composables/useExploreQuery';
import type { ExploreEntity, ExploreParams } from '@/models';
import type { OptionItem } from '@/utils/options';

interface Props {
  /** catalog entity counted per key */
  entity: ExploreEntity;
  /** dimension key from /stats/schema */
  by: string;
  /** value -> label of the dimension keys */
  options: OptionItem[];
}

const props = defineProps<Props>();
const emit = defineEmits<{
  /** whether the breakdown shows something: its data, "no data" or an error */
  'update:ready': [ready: boolean];
}>();
const { t } = useI18n();
const filtersStore = useFiltersStore();
const exploreStore = useExploreStore();

/** the values shown before "show more": one more would not be worth the click */
const LIMIT = 10;

// re-query whenever the filters are applied; only the entities with the selected pollutants count
const params = computed<ExploreParams>(() => {
  void filtersStore.updates;
  const parameters = exploreStore.parameters.length ? { parameters: [...exploreStore.parameters] } : {};
  return { entity: props.entity, by: [props.by], filter: exploreFilter(), ...exploreRange(), ...parameters };
});
const { result, loading, error, empty } = useExploreQuery('metadata', () => params.value);

interface Row {
  key: string | null;
  label: string;
  value: number;
}

const rows = computed<Row[]>(() => {
  if (!result.value) return [];
  const [series] = toSeries(result.value);
  return (series?.data ?? [])
    .map((point) => ({
      key: point.key,
      label:
        point.key === null
          ? t('plots.unknown')
          : (props.options.find((option) => option.value === point.key)?.label ?? point.key),
      value: point.value,
    }))
    .sort((a, b) => Number(a.key === null) - Number(b.key === null) || b.value - a.value);
});

const expanded = ref(false);
const shown = computed(() =>
  expanded.value || rows.value.length <= LIMIT + 1 ? rows.value : rows.value.slice(0, LIMIT),
);
const hidden = computed(() => rows.value.length - shown.value.length);
const max = computed(() => Math.max(1, ...rows.value.map((row) => row.value)));

const ready = computed(() => !!error.value || empty.value || !!result.value);
watch(ready, (value) => emit('update:ready', value), { immediate: true });
</script>

<style scoped lang="scss">
// the old counts stay while new ones load, faded
.breakdown {
  transition: opacity 0.15s ease-in-out;
}

.breakdown--loading {
  opacity: 0.5;
}

.breakdown__note {
  margin: 0;
  font-size: 0.875rem;
  color: $grey-7;
}

.breakdown__note--error {
  color: $negative;
}

.breakdown__rows {
  margin: 0;
  padding: 0;
  list-style: none;
}

// the name and the count on a line, the bar across under them: long names wrap, none is cut
.breakdown__row {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  grid-template-areas:
    'label count'
    'bar bar';
  column-gap: 12px;
  row-gap: 4px;
  padding: 6px 0;
  font-size: 0.875rem;
  line-height: 1.35;
  color: $grey-10;
}

.breakdown__label {
  grid-area: label;
}

.breakdown__count {
  grid-area: count;
  color: $grey-8;
  font-variant-numeric: tabular-nums;
}

.breakdown__track {
  grid-area: bar;
  height: 4px;
  background: $figure-muted;
}

.breakdown__bar {
  display: block;
  height: 100%;
  background: $figure-accent;
}

// the values nobody gave: grey, apart from the data
.breakdown__row--unknown {
  color: $grey-7;

  .breakdown__bar {
    background: $grey-5;
  }
}

.breakdown__more {
  margin-top: 6px;
  font-size: 0.8125rem;
}
</style>
