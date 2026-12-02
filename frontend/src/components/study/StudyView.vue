<template>
  <div>
    <!-- the subtext of the study's title, not a box -->
    <q-markdown v-if="study?.description" no-html :src="study.description" class="study-view__lede" />
    <div class="grid">
      <div class="item item1">
        <study-tabs :show-map="true" />
      </div>
      <div class="item item2">
        <study-details />
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import StudyDetails from '@/components/study/StudyDetails.vue';
import StudyTabs from '@/components/study/StudyTabs.vue';

const catalogStore = useCatalogStore();

const study = computed(() => catalogStore.study);
</script>

<style scoped lang="scss">
// under the title: larger than the body and grey, a readable measure, room before the tabs
.study-view__lede {
  max-width: 72ch;
  margin-bottom: 2rem;
  font-size: 1.0625rem;
  line-height: 1.6;
  color: $grey-8;

  :deep(p) {
    margin: 0 0 0.75em;
  }

  :deep(p:last-child) {
    margin-bottom: 0;
  }
}

.grid {
  display: grid;
  gap: 1rem;
  max-width: 100%;
}

/* Default: small screens — 2 rows */
.grid {
  grid-template-areas:
    "item2"
    "item1";
}

/* Medium and up: 2 columns */
@media (min-width: 1024px) {
  .grid {
    grid-template-columns: 2fr 1fr;
    grid-template-areas: "item1 item2";
  }
}

.item {
  min-width: 0;
}

.item1 {
  grid-area: item1;
}

.item2 {
  grid-area: item2;
}
</style>