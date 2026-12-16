<template>
  <section v-if="compareStore.active" class="compare-bar" :aria-label="t('compare.bar.label')">
    <div class="compare-bar__text">
      <div class="compare-bar__summary">
        <strong class="text-mine">{{ t('compare.bar.label') }}</strong> · {{ summary }}
      </div>
      <div class="compare-bar__hint">{{ t('compare.bar.follows') }}</div>
    </div>
    <div class="compare-bar__actions">
      <button type="button" class="compare-bar__link">
        {{ t('compare.bar.details') }}
        <q-menu anchor="bottom left" self="top left" class="compare-bar__menu">
          <div class="q-pa-md">
            <div class="text-weight-medium q-mb-sm">{{ t('compare.bar.details_title') }}</div>
            <div class="compare-bar__bins" role="table">
              <div class="compare-bar__bin compare-bar__bin--head" role="row">
                <span role="columnheader">{{ t('compare.dialog.space') }}</span>
                <span role="columnheader">{{ t('compare.dialog.pollutant') }}</span>
                <span v-for="bin in BINS" :key="bin" role="columnheader">{{ t(`compare.dialog.${bin}`) }}</span>
              </div>
              <div v-for="s in compareStore.series" :key="s.key" class="compare-bar__bin" role="row">
                <span role="cell">{{ s.space }}</span>
                <span role="cell">{{ shortParameterName(s.parameter) }}</span>
                <span v-for="bin in BINS" :key="bin" role="cell">{{ formatCount(s.bins[bin]) }}</span>
              </div>
            </div>
          </div>
        </q-menu>
      </button>
      <span class="compare-bar__dot" aria-hidden="true">·</span>
      <button type="button" class="compare-bar__link">
        {{ t(`compare.dialog.hemispheres.${compareStore.hemisphere}`) }}
        <q-icon name="arrow_drop_down" size="16px" />
        <q-tooltip>{{ t('compare.dialog.hemisphere_hint') }}</q-tooltip>
        <q-menu anchor="bottom left" self="top left">
          <q-list dense>
            <q-item
              v-for="value in HEMISPHERES"
              :key="value"
              v-close-popup
              clickable
              :active="compareStore.hemisphere === value"
              active-class="text-mine"
              @click="compareStore.hemisphere = value"
            >
              <q-item-section>{{ t(`compare.dialog.hemispheres.${value}`) }}</q-item-section>
            </q-item>
          </q-list>
        </q-menu>
      </button>
      <span class="compare-bar__dot" aria-hidden="true">·</span>
      <button type="button" class="compare-bar__link" @click="compareStore.dialog = true">
        {{ t('compare.bar.edit') }}
      </button>
      <span class="compare-bar__dot" aria-hidden="true">·</span>
      <button type="button" class="compare-bar__link compare-bar__link--quiet" @click="compareStore.clear()">
        {{ t('compare.bar.remove') }}
      </button>
    </div>
  </section>
</template>

<script setup lang="ts">
/**
 * The reader's own data on the Explore page (#234): the file, its
 * pollutants, spaces and period, with the actions on it: the counts of each
 * space and pollutant, the hemisphere of the seasons, another file, and
 * removal.
 */
import { shortParameterName } from '@/components/plots/charts';
import { useChartFormat } from '@/composables/useChartFormat';
import type { Bin } from '@/utils/compare/parse';

const BINS: Bin[] = ['loaded', 'missing', 'unparseable_value', 'unparseable_timestamp'];
const HEMISPHERES = ['north', 'south'] as const;

const { t } = useI18n();
const { formatCount } = useChartFormat();
const compareStore = useCompareStore();

const summary = computed(() => {
  const period = compareStore.period;
  const day = (ms: number) => new Date(ms).toISOString().slice(0, 10);
  return t('compare.bar.summary', {
    file: compareStore.file?.name ?? '',
    pollutants: compareStore.parameters.map(shortParameterName).join(', '),
    spaces: t('compare.bar.spaces', new Set(compareStore.loadedSeries.map((s) => s.space)).size),
    period: period ? `${day(period[0])} – ${day(period[1])}` : '',
  });
});
</script>

<style scoped lang="scss">
.compare-bar {
  display: flex;
  flex-wrap: wrap;
  gap: 6px 12px;
  align-items: center;
  padding: 8px 12px;
  font-size: 0.8125rem;
  max-width: 720px;
  border: 1px solid $figure-mine-tint;
  border-radius: 8px;
  background: rgba(228, 220, 243, 0.35);
}

.compare-bar__text {
  flex: 1 1 320px;
  min-width: 0;
}

.compare-bar__summary {
  overflow-wrap: anywhere;
}

.compare-bar__hint {
  color: $grey-8;
  font-size: 12px;
}

.compare-bar__actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 2px 6px;
  font-size: 12px;
}

.compare-bar__link {
  display: inline-flex;
  align-items: center;
  padding: 0;
  border: 0;
  background: none;
  color: $figure-mine;
  font: inherit;
  font-weight: 500;
  cursor: pointer;

  &:hover,
  &:focus-visible {
    text-decoration: underline;
  }
}

.compare-bar__link--quiet {
  color: $grey-8;
}

.compare-bar__dot {
  color: $grey-6;
}

.compare-bar__bins {
  display: grid;
  gap: 4px;
  font-size: 13px;
}

.compare-bar__bin {
  display: grid;
  grid-template-columns: minmax(110px, 1.5fr) minmax(80px, 1fr) repeat(4, minmax(64px, 1fr));
  gap: 8px;
  font-variant-numeric: tabular-nums;
}

.compare-bar__bin--head {
  color: $grey-8;
  font-size: 12px;
}
</style>
