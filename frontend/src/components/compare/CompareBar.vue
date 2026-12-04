<template>
  <section v-if="compareStore.active" class="compare-bar" :aria-label="t('compare.bar.label')">
    <div class="compare-bar__text">
      <div class="compare-bar__summary">
        <strong>{{ t('compare.bar.label') }}</strong> · {{ summary }}
      </div>
      <div class="compare-bar__hint">{{ t('compare.bar.follows') }}</div>
    </div>
    <div class="compare-bar__actions">
      <q-btn flat dense no-caps icon="tune" :label="t('compare.bar.choose')" @click="openFilterDialog('buildings')" />
      <q-btn flat dense no-caps icon="upload_file" :label="t('compare.bar.edit')" @click="compareStore.dialog = true" />
      <q-btn flat dense no-caps icon="close" :label="t('compare.bar.remove')" @click="compareStore.clear()" />
    </div>
  </section>
</template>

<script setup lang="ts">
/**
 * The reader's own data on the Explore page (#234): the file, its
 * pollutants, spaces and period, with the actions on it.
 */
import { shortParameterName } from '@/components/plots/charts';
import { openFilterDialog } from '@/composables/useFilterDialog';

const { t } = useI18n();
const compareStore = useCompareStore();

const summary = computed(() => {
  const period = compareStore.period;
  const day = (ms: number) => new Date(ms).toISOString().slice(0, 10);
  return t('compare.bar.summary', {
    file: compareStore.file?.name ?? '',
    pollutants: compareStore.parameters.map(shortParameterName).join(', '),
    spaces: t('compare.bar.spaces', compareStore.loadedSeries.length),
    period: period ? `${day(period[0])} – ${day(period[1])}` : '',
  });
});
</script>

<style scoped lang="scss">
.compare-bar {
  display: flex;
  flex-wrap: wrap;
  gap: 8px 16px;
  align-items: center;
  padding: 10px 14px;
  border: 1px solid $figure-mine-tint;
  border-left: 4px solid $figure-mine;
  border-radius: 6px;
  background: #fff;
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
  gap: 4px;
}
</style>
