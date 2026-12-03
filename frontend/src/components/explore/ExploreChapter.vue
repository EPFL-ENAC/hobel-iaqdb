<template>
  <section class="explore-chapter explore-section" :aria-labelledby="headingId">
    <div class="explore-container">
      <h2 :id="headingId" class="explore-chapter__title">{{ title }}</h2>
      <p v-if="lead" class="explore-chapter__lead">{{ lead }}</p>
      <div ref="figures" class="explore-chapter__figures" :class="{ 'explore-chapter__figures--waiting': !shown }">
        <slot v-if="shown" />
      </div>
    </div>
  </section>
</template>

<script setup lang="ts">
/**
 * A chapter of the explore page: a heading, its lead, then its rows of figures.
 * The figures mount when the chapter comes within one screen of the viewport, so
 * the charts further down do not load with the first ones and do not slow them
 * (docs/199-explore-load-performance.md). Until then the chapter holds one screen
 * of height, which keeps the next chapters out of range.
 *
 * The observer stays on after that: `visible` tells the figures whether the
 * chapter is still within one screen of the viewport. A figure out of view
 * defers its reload after a filter change until the chapter comes back
 * (docs/199-explore-filter-change-latency.md).
 */
import { CHAPTER_VISIBLE } from '@/composables/useFilterUpdates';

interface Props {
  title: string;
  lead?: string;
  /**
   * false: the chapter does not watch the scroll yet, because the figures above
   * it are not laid out and its position is not final
   */
  ready?: boolean;
}

const props = withDefaults(defineProps<Props>(), { lead: '', ready: true });
const headingId = useId();

const figures = useTemplateRef<HTMLElement>('figures');
const shown = ref(false);
/** within one screen of the viewport now; `shown` stays true once it was */
const visible = ref(false);
provide(CHAPTER_VISIBLE, readonly(visible));
let observer: IntersectionObserver | undefined;

function watchScroll() {
  const box = figures.value;
  if (observer || !box) return;
  if (typeof IntersectionObserver === 'undefined') {
    shown.value = true;
    visible.value = true;
    return;
  }
  // the first callback comes after the next layout: it sees the figures that
  // the page mounted above in the same update
  observer = new IntersectionObserver(
    (entries) => {
      const entry = entries[entries.length - 1];
      if (!entry) return;
      visible.value = entry.isIntersecting;
      if (entry.isIntersecting) shown.value = true;
    },
    { rootMargin: '100% 0px' },
  );
  observer.observe(box);
}

onMounted(() => {
  if (props.ready) watchScroll();
});
watch(
  () => props.ready,
  (ready) => {
    if (ready) watchScroll();
  },
  { flush: 'post' },
);
onBeforeUnmount(() => observer?.disconnect());
</script>

<style scoped lang="scss">
.explore-chapter {
  background: $grey-2;
  border-top: 1px solid $grey-4;
}

// chapters run on as one grey area: only the hero is set apart, and the
// previous chapter's bottom padding is the only gap between two of them
.explore-chapter + .explore-chapter {
  border-top: 0;
  padding-top: 0;
}

.explore-chapter__title {
  font-size: clamp(1.5rem, 1.2rem + 1vw, 2.25rem);
  font-weight: 400;
  line-height: 1.2;
  letter-spacing: -0.01em;
  color: $grey-10;
  margin: 0 0 24px;
}

.explore-chapter__lead {
  font-size: 1.0625rem;
  line-height: 1.7;
  color: $grey-10;
  max-width: 52ch;
  margin: 0 0 40px;
}

.explore-chapter__figures {
  display: flex;
  flex-direction: column;
  gap: 40px;

  @media (max-width: $breakpoint-sm-max) {
    gap: 24px;
  }
}

.explore-chapter__figures--waiting {
  min-height: 100vh;
}
</style>
