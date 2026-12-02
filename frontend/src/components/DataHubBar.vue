<template>
  <filter-bar>
    <template #start>
      <!-- the page's first choice, before the filters that both views share: the map or the list -->
      <q-tabs
        v-model="view"
        dense
        no-caps
        inline-label
        stretch
        align="left"
        class="page-tabs data-hub-views"
        :aria-label="t('data_hub_views.label')"
      >
        <!-- line icons drawn as the filter icon beside them: thin round strokes, not a font's glyphs -->
        <q-tab name="map">
          <svg class="data-hub-views__icon" viewBox="0 0 24 24" aria-hidden="true">
            <path d="M3 6.5 9 4l6 2.5L21 4v13.5L15 20l-6-2.5L3 20Z M9 4v13.5 M15 6.5V20" />
          </svg>
          <span class="q-tab__label">{{ t('data_hub_views.map') }}</span>
        </q-tab>
        <q-tab name="list">
          <svg class="data-hub-views__icon" viewBox="0 0 24 24" aria-hidden="true">
            <path d="M9 6.5h11 M9 12h11 M9 17.5h11" />
            <path class="data-hub-views__dots" d="M4.5 6.5h.01 M4.5 12h.01 M4.5 17.5h.01" />
          </svg>
          <span class="q-tab__label">{{ t('data_hub_views.list') }}</span>
        </q-tab>
      </q-tabs>
    </template>
  </filter-bar>
</template>

<script setup lang="ts">
/** The data hub's header bar: its two views, the map of the buildings and the list of the studies, then the filters. */
import FilterBar from '@/components/filters/FilterBar.vue';

const { t } = useI18n();
const mapStore = useMapStore();

/** The view shown. The other one opens at its top: the page may be scrolled down a long list. */
const view = computed({
  get: () => (mapStore.showMap ? 'map' : 'list'),
  set: (value: string) => {
    window.scrollTo({ top: 0 });
    mapStore.showMap = value === 'map';
  },
});
</script>

<style scoped lang="scss">
// the tabs take the bar's whole height, through its padding: from the window's left edge, the red line on the
// bar's lower edge, a line on their right parting them from the filters
.data-hub-views {
  flex: none;
  align-self: stretch;
  margin: -10px 0 -10px -24px;
  border-bottom: none;
  border-right: 1px solid $grey-4;
  color: $grey-8;

  :deep(.q-tab) {
    padding: 0 1.25rem;
  }

  :deep(.q-tab__content) {
    gap: 0.5rem;
  }

  // on a phone or tablet the filters wrap: the views take a row of their own, across the bar
  @media (max-width: $breakpoint-sm-max) {
    flex-basis: calc(100% + 48px);
    margin: -10px -24px 10px;
    border-right: none;
    border-bottom: 1px solid $grey-4;
  }

  @media (max-width: $breakpoint-xs-max) {
    flex-basis: calc(100% + 32px);
    margin: -10px -16px 10px;
  }
}

.data-hub-views__icon {
  flex: none;
  width: 20px;
  height: 20px;
  fill: none;
  stroke: currentColor;
  stroke-width: 1.75;
  stroke-linecap: round;
  stroke-linejoin: round;
}

// the list's bullets: round dots, a little heavier than its lines
.data-hub-views__dots {
  stroke-width: 2.5;
}
</style>
