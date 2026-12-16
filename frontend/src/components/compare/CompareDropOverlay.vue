<template>
  <div v-if="over" class="compare-drop-overlay" aria-hidden="true">
    <div class="compare-drop-overlay__box">
      <q-icon name="upload_file" size="48px" />
      <div class="compare-drop-overlay__title">{{ t('compare.overlay') }}</div>
      <div class="compare-drop-overlay__privacy">
        <q-icon name="lock" size="16px" class="q-mr-xs" />{{ t('compare.dialog.privacy') }}
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
/**
 * "Compare my data" (#234): a file dragged anywhere over the Explore page
 * shows a violet veil; dropped, it opens the dialog on that file. Only files
 * count, not text or links dragged from the page. While the dialog is open,
 * its own drop zone takes the file, and a file dropped beside it is ignored:
 * the browser must never open it in place of the page, which would lose the
 * data in memory.
 */
const { t } = useI18n();
const compareStore = useCompareStore();

const over = ref(false);
/** dragenter and dragleave fire on each child: count them */
let depth = 0;

function hasFile(event: DragEvent): boolean {
  return !!event.dataTransfer && Array.from(event.dataTransfer.types).includes('Files');
}

function onEnter(event: DragEvent): void {
  if (!hasFile(event) || compareStore.dialog) return;
  depth += 1;
  over.value = true;
}

function onLeave(event: DragEvent): void {
  if (!hasFile(event) || !over.value) return;
  depth = Math.max(0, depth - 1);
  if (!depth) over.value = false;
}

function onOver(event: DragEvent): void {
  // without it the browser opens the file in place of the page
  if (hasFile(event)) event.preventDefault();
}

function onDrop(event: DragEvent): void {
  if (!hasFile(event)) return;
  event.preventDefault();
  if (!over.value) return;
  depth = 0;
  over.value = false;
  const file = event.dataTransfer?.files[0];
  if (file) compareStore.drop(file);
}

onMounted(() => {
  window.addEventListener('dragenter', onEnter);
  window.addEventListener('dragleave', onLeave);
  window.addEventListener('dragover', onOver);
  window.addEventListener('drop', onDrop);
});
onBeforeUnmount(() => {
  window.removeEventListener('dragenter', onEnter);
  window.removeEventListener('dragleave', onLeave);
  window.removeEventListener('dragover', onOver);
  window.removeEventListener('drop', onDrop);
});
</script>

<style scoped lang="scss">
.compare-drop-overlay {
  position: fixed;
  inset: 0;
  z-index: 7000;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 24px;
  background: rgba(107, 75, 184, 0.18);
  pointer-events: none;
}

.compare-drop-overlay__box {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 8px;
  max-width: 520px;
  padding: 40px 48px;
  border: 3px dashed $figure-mine;
  border-radius: 12px;
  background: #fff;
  color: $figure-mine;
  text-align: center;
}

.compare-drop-overlay__title {
  font-size: 1.5rem;
  font-weight: 600;
}

.compare-drop-overlay__privacy {
  display: flex;
  align-items: center;
  color: $grey-8;
  font-size: 13px;
}
</style>
