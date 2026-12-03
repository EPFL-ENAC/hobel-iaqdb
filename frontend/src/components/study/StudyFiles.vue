<template>
  <div>
    <q-card flat bordered class="bg-grey-2">
      <q-card-section>
        <q-tree :nodes="nodes" node-key="key" default-expand-all />
      </q-card-section>
    </q-card>

    <!-- as on GitHub: the README under the file list -->
    <q-card v-if="readme" flat bordered class="study-files__readme">
      <div class="study-files__readme-title">README</div>
      <q-separator />
      <q-card-section>
        <q-markdown no-html no-heading-anchor-links no-linkify :src="readme" class="study-files__readme-body" />
      </q-card-section>
    </q-card>
  </div>
</template>

<script setup lang="ts">
import { getSizeLabel } from '@/utils/numbers';
import { getStudyReadme } from '@/api/study';
import { notifyError } from '@/utils/notify';

const catalogStore = useCatalogStore();

const study = computed(() => catalogStore.study);
const readme = ref<string>();

// the files that a publish writes, as in S3: study.json at the root, then files/<dataset>/
const nodes = computed(() => [
  {
    key: 'study',
    label: study.value?.name || '',
    children: [
      { key: 'study.json', label: 'study.json' },
      {
        key: 'files',
        label: 'files',
        children: (study.value?.datasets || []).map((ds) => ({
          key: `dataset-${ds.id}`,
          label: ds.name,
          children:
            ds.folder?.children?.map((file) => ({
              key: file.path,
              label: `${file.name} (${getSizeLabel(file.size)})`,
            })) || [],
        })),
      },
    ],
  },
]);

watch(
  () => study.value?.id,
  (id) => {
    readme.value = undefined;
    if (id === undefined) return;
    getStudyReadme(id)
      .then((text) => {
        readme.value = text;
      })
      .catch(notifyError);
  },
  { immediate: true },
);
</script>

<style scoped lang="scss">
.study-files__readme {
  margin-top: 16px;
}

.study-files__readme-title {
  padding: 8px 16px;
  font-size: 0.8125rem;
  font-weight: 500;
  color: $grey-10;
}

// the headings of a document, not of the page: smaller than the page title
.study-files__readme-body {
  max-width: 80ch;
  font-size: 0.875rem;
  line-height: 1.6;
  color: $grey-9;
  overflow-wrap: anywhere;

  // no rule under the headings and no anchor links in them: weight and space set the sections apart
  :deep(h1),
  :deep(h2),
  :deep(h3) {
    border-bottom: 0;
  }

  :deep(h1) {
    margin: 0 0 12px;
    font-size: 1.375rem;
    font-weight: 500;
    line-height: 1.3;
  }

  :deep(h2) {
    margin: 24px 0 8px;
    font-size: 1.0625rem;
    font-weight: 500;
    line-height: 1.3;
  }

  :deep(h3) {
    margin: 16px 0 4px;
    font-size: 0.9375rem;
    font-weight: 500;
    line-height: 1.3;
  }

  :deep(p) {
    margin: 0 0 8px;
  }
}
</style>
