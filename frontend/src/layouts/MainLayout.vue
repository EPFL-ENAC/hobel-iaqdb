<template>
  <q-layout view="hHh lpR fFf" @scroll="onScroll">
    <q-header bordered class="bg-white text-grey-10" :class="{ 'main-layout__header--float': floatBar }">
      <div class="main-layout__top">
        <app-toolbar @toggle-right="toggleRightDrawer" />
      </div>
      <!-- on a phone or tablet the bar floats under the toolbar: it slides away while scrolling down -->
      <div
        class="main-layout__bar"
        :class="{ 'main-layout__bar--hidden': floatBar && barHidden }"
        :inert="(floatBar && barHidden) || undefined"
      >
        <q-resize-observer @resize="(size) => (barHeight = size.height)" />
        <router-view name="bar" />
      </div>
    </q-header>

    <q-drawer
      v-if="route.path === '/data-hub'"
      v-model="rightDrawerShown"
      :mini="!rightDrawerOpen || miniStateRight"
      :width="$q.screen.lt.md ? 300 : (showPlots ? 300 : 500)"
      side="right"
      bordered
    >
      <!-- the drawer's head: the fold button, then the overview's title; the help and the study close on its right -->
      <div class="data-hub-drawer__head" :class="{ 'data-hub-drawer__head--toggle': !$q.screen.lt.md }">
        <q-btn
          v-if="!$q.screen.lt.md"
          flat
          dense
          round
          color="grey-8"
          :icon="miniStateRight ? 'chevron_left' : 'chevron_right'"
          :aria-label="t(miniStateRight ? 'data_hub_drawer.unfold' : 'data_hub_drawer.fold')"
          @click="miniStateRight = !miniStateRight"
        />
        <h2 v-show="showPlots && !miniStateRight" class="data-hub-drawer__title">{{ t('data_hub_overview.title') }}</h2>
      </div>
      <div v-show="!miniStateRight">
        <div v-show="helpStore.show">
          <help-drawer />
          <div class="absolute" style="top: 8px; right: 20px">
            <q-btn
              flat
              dense
              round
              color="grey-8"
              icon="close"
              :aria-label="t('data_hub_drawer.close')"
              @click="toggleShowHelp"
            />
          </div>
        </div>
        <div v-show="catalogStore.showStudyDetails">
          <study-details-drawer />
          <div class="absolute" style="top: 8px; right: 20px">
            <q-btn
              flat
              dense
              round
              color="grey-8"
              icon="close"
              :aria-label="t('data_hub_drawer.close')"
              @click="toggleShowStudyDetails"
            />
          </div>
        </div>
        <div v-show="showPlots">
          <plots-drawer @update:ready="(ready) => (plotsReady = ready)" />
        </div>
      </div>
    </q-drawer>

    <!-- on Explore, the help opens over the page from a chart's footer, e.g. the note on time steps -->
    <q-drawer
      v-else-if="route.path === '/explore'"
      v-model="helpStore.show"
      side="right"
      behavior="mobile"
      bordered
      :width="$q.screen.lt.md ? 300 : 500"
    >
      <div class="q-mt-xl q-pb-xl">
        <help-drawer />
        <div class="absolute" style="top: 10px; right: 20px">
          <q-btn
            dense
            round
            unelevated
            icon="close"
            :aria-label="t('explore_figures.time_note.close')"
            @click="toggleShowHelp"
          />
        </div>
      </div>
    </q-drawer>

    <!-- elsewhere, the help opens over the page -->
    <q-drawer
      v-else
      v-model="helpStore.show"
      side="right"
      overlay
      bordered
      :width="$q.screen.lt.md ? 300 : 440"
    >
      <div class="q-mt-xl">
        <help-drawer />
        <div class="absolute" style="top: 10px; right: 20px">
          <q-btn dense round unelevated icon="close" @click="toggleShowHelp" />
        </div>
      </div>
    </q-drawer>

    <q-page-container>
      <!-- the room the floating bar takes at the top of the page -->
      <div v-if="floatBar" :style="{ height: `${barHeight}px` }" aria-hidden="true" />
      <router-view />
    </q-page-container>
  </q-layout>
</template>

<script setup lang="ts">
import { useQuasar } from 'quasar';
import AppToolbar from '@/components/AppToolbar.vue';
import PlotsDrawer from '@/components/PlotsDrawer.vue';
import HelpDrawer from '@/components/HelpDrawer.vue';
import StudyDetailsDrawer from '@/components/StudyDetailsDrawer.vue';

const $q = useQuasar();
const helpStore = useHelpStore();
const catalogStore = useCatalogStore();
const route = useRoute();
const { t } = useI18n();

/** the user wants the data hub drawer: always on a desktop, where it folds to a strip, and from the toolbar on a phone */
const rightDrawerOpen = ref(!$q.screen.lt.md);
const miniStateRight = ref(false);
/** the charts of the drawer all show something */
const plotsReady = ref(false);
/** the drawer opens once its content is there, never as empty frames */
const rightDrawerShown = computed({
  get: () => rightDrawerOpen.value && (helpStore.show || catalogStore.showStudyDetails || plotsReady.value),
  set: (value: boolean) => (rightDrawerOpen.value = value),
});

watch(
  () => $q.screen.lt.md,
  (small) => {
    if (!small) rightDrawerOpen.value = true;
  },
);

/**
 * On a phone or tablet the toolbar stays and the filter bar floats under it,
 * out of the header's height: scrolling down slides the bar away, scrolling
 * up brings it back. The data hub map fills the page and does not scroll:
 * there the bar stays in the header.
 */
const floatBar = computed(
  () => $q.screen.lt.md && route.path !== '/data-hub' && route.matched.some((r) => r.components?.bar),
);
const barHeight = ref(0);
const barHidden = ref(false);

/** how far to scroll one way before the bar follows */
const SCROLL_SLACK = 24;
let lastTop = 0;
let direction = 0;
let turnedAt = 0;

function onScroll({ position }: { position: number }): void {
  const top = position;
  const moved = Math.sign(top - lastTop);
  if (moved && moved !== direction) {
    direction = moved;
    turnedAt = lastTop;
  }
  lastTop = top;
  if (top <= barHeight.value) barHidden.value = false;
  else if (direction > 0 && top - turnedAt > SCROLL_SLACK) barHidden.value = true;
  else if (direction < 0 && turnedAt - top > SCROLL_SLACK) barHidden.value = false;
}

watch(() => route.path, () => (barHidden.value = false));

const showPlots = computed(() => {
  return !helpStore.show && !catalogStore.showStudyDetails;
});

watch(
  () => helpStore.show,
  (newValue) => {
    if (newValue) {
      rightDrawerOpen.value = true;
      miniStateRight.value = false;
    }
  },
);

watch(
  () => catalogStore.showStudyDetails,
  (newValue) => {
    if (newValue) {
      rightDrawerOpen.value = true;
      miniStateRight.value = false;
    }
  },
);

function toggleRightDrawer() {
  rightDrawerOpen.value = !rightDrawerOpen.value;
}

function toggleShowHelp() {
  helpStore.show = !helpStore.show;
}

function toggleShowStudyDetails() {
  catalogStore.showStudyDetails = !catalogStore.showStudyDetails;
}
</script>

<style scoped lang="scss">
// as tall as the room the help and the study had above them: their close buttons sit in it
.data-hub-drawer__head {
  display: flex;
  align-items: center;
  gap: 8px;
  height: 48px;
  padding: 0 20px;
}

.data-hub-drawer__head--toggle {
  padding-left: 12px;
}

.data-hub-drawer__title {
  margin: 0;
  font-size: 1.125rem;
  font-weight: 500;
  line-height: 1.3;
  letter-spacing: normal;
  color: $grey-10;
}

.main-layout__header--float {
  // the toolbar covers the bar as it slides up behind it
  .main-layout__top {
    position: relative;
    z-index: 1;
    background: white;
  }

  .main-layout__bar {
    position: absolute;
    top: 100%;
    left: 0;
    right: 0;
    border-bottom: 1px solid $grey-4;
    background: white;
    transition: transform 0.2s ease;
  }

  .main-layout__bar--hidden {
    transform: translateY(-100%);
  }
}
</style>
