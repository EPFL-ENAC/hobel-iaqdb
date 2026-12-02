<template>
  <div>
    <q-card flat bordered class="bg-grey-2">
      <q-card-section>
        <q-tree :nodes="nodes" node-key="key" default-expand-all />
      </q-card-section>
    </q-card>
  </div>
</template>

<script setup lang="ts">
import { getSizeLabel } from '@/utils/numbers';

const catalogStore = useCatalogStore();

const study = computed(() => catalogStore.study);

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
</script>
