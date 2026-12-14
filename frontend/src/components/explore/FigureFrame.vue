<template>
  <div class="figure-frame" :class="`figure-frame--${fit}`" :style="`min-height: ${height}px;`">
    <slot />
    <div
      v-if="message"
      class="figure-frame__message text-caption"
      :class="error ? 'text-negative' : 'text-grey-7 figure-frame__message--settled'"
    >
      {{ message }}
    </div>
    <q-inner-loading :showing="loading" class="figure-frame__loading" transition-duration="200">
      <q-spinner size="28px" color="grey-5" :thickness="3" />
      <div v-if="slow" class="figure-frame__slow">
        <q-spinner size="20px" color="grey-6" :thickness="3" />
        <span class="text-body2 text-grey-9">{{ slow }}</span>
      </div>
    </q-inner-loading>
  </div>
</template>

<script setup lang="ts">
/**
 * The plot area of a figure: at least a set height, whatever its state, and
 * as tall as the card allows; an empty or failed load is said over it, and
 * a load that runs long says so in a panel over it. While a load runs, only
 * a small spinner shows: never a message about data that is not in yet.
 * The delays are CSS animations: the spinner and the message mount anew with
 * each load, so each starts its delay again.
 */
interface Props {
  height?: number | undefined;
  loading?: boolean;
  error?: string | null;
  /** said when the load came back empty */
  empty?: string;
  /**
   * `fill` (default): the content is sized to the frame, as a chart needs
   * a box with a definite size; `content`: the frame is as tall as its content
   */
  fit?: 'fill' | 'content';
  /** said with the spinner once a load runs past a second */
  slow?: string;
}

const props = withDefaults(defineProps<Props>(), {
  height: 260,
  loading: false,
  error: null,
  empty: '',
  fit: 'fill',
  slow: '',
});
const { t } = useI18n();

/** the message of a failed or empty load: none while a load runs */
const message = computed(() => {
  if (props.loading) return '';
  return props.error ? `${t('plots.error')}: ${props.error}` : props.empty;
});
</script>

<style scoped lang="scss">
// at least `height`, and the rest of the card when a neighbour makes it taller
.figure-frame {
  position: relative;
  flex: 1 0 auto;
}

// a chart reads its box's size once mounted: it gets the frame's exact box,
// not a percentage of a height the layout has not settled
.figure-frame--fill > :slotted(*) {
  position: absolute;
  inset: 0;
}

// a light veil: the old figure stays faintly in view under the spinner
.figure-frame__loading {
  background: rgba(255, 255, 255, 0.7);
}

// shows after a while, as long as the element stays mounted
@keyframes figure-frame-appear {
  from {
    opacity: 0;
    visibility: hidden;
  }
  to {
    opacity: 1;
    visibility: visible;
  }
}

// a panel of its own: said over the figure, it must not read through it;
// it covers the small spinner once a load runs past a second, so a quick
// load never flashes it
.figure-frame__slow {
  position: absolute;
  top: 50%;
  left: 50%;
  transform: translate(-50%, -50%);
  animation: figure-frame-appear 150ms ease-out 1s both;
  display: flex;
  align-items: center;
  gap: 12px;
  max-width: 320px;
  padding: 12px 16px;
  border: 1px solid $grey-4;
  border-radius: 2px;
  background: white;
  box-shadow: 0 2px 8px rgba(0, 0, 0, 0.08);
}

.figure-frame__message {
  position: absolute;
  inset: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 16px;
  background: white;
  text-align: center;
}

// a figure settles its menus and then loads: an empty message waits a
// moment, so that it does not flash in the gap between the two
.figure-frame__message--settled {
  animation: figure-frame-appear 150ms ease-out 250ms both;
}
</style>
