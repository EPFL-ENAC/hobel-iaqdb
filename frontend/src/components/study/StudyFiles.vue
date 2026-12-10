<template>
  <div>
    <!-- as a GitHub repository: a header over a list of the files, with their sizes. The folder that a download gives -->
    <div class="study-files__box">
      <div class="study-files__header">
        <q-icon name="folder" size="20px" class="study-files__folder-icon" />
        <span class="study-files__title">{{ t('study_folder') }}</span>
        <span class="study-files__summary">{{ summary }}</span>
      </div>
      <div
        v-for="row in rows"
        :key="row.key"
        class="study-files__row"
        :class="{ 'study-files__row--folder': row.folder }"
        :style="{ paddingLeft: `${16 + row.depth * 24}px` }"
        :tabindex="row.folder ? 0 : undefined"
        :role="row.folder ? 'button' : undefined"
        :aria-expanded="row.folder ? !collapsed.has(row.key) : undefined"
        @click="row.folder && toggle(row.key)"
        @keydown.enter.space.prevent="row.folder && toggle(row.key)"
      >
        <q-icon
          :name="row.folder ? (collapsed.has(row.key) ? 'chevron_right' : 'expand_more') : ''"
          size="16px"
          class="study-files__chevron"
        />
        <q-icon
          :name="row.folder ? 'folder' : 'insert_drive_file'"
          size="20px"
          :class="row.folder ? 'study-files__folder-icon' : 'study-files__file-icon'"
        />
        <span class="study-files__name" :title="row.name">{{ row.name }}</span>
        <span v-if="row.size !== undefined" class="study-files__size">{{ getSizeLabel(row.size) }}</span>
      </div>
    </div>

    <!-- as on GitHub: the README under the file list -->
    <div v-if="readme" class="study-files__box study-files__readme">
      <div class="study-files__header">
        <q-icon name="menu_book" size="18px" class="study-files__file-icon" />
        <span class="study-files__readme-title">README</span>
      </div>
      <q-markdown no-html no-heading-anchor-links :src="readme" class="study-files__readme-body" />
    </div>
  </div>
</template>

<script setup lang="ts">
import { getSizeLabel } from '@/utils/numbers';
import { getStudyReadme } from '@/api/study';
import { notifyError } from '@/utils/notify';

/** A line of the file list: a folder or a file, at a depth under the study folder. */
interface Row {
  key: string;
  name: string;
  depth: number;
  folder: boolean;
  size?: number | undefined;
}

const { t } = useI18n();
const catalogStore = useCatalogStore();

const study = computed(() => catalogStore.study);
const readme = ref<string>();
// the folders that the user closed: all of them are open at first
const collapsed = ref(new Set<string>());

// the files that a publish writes, as in S3: study.json at the root, then files/<dataset>/
const datasetFiles = computed(() =>
  (study.value?.datasets || []).map((ds) => ({
    key: `dataset-${ds.id}`,
    name: ds.name,
    files: (ds.folder?.children || []).map((file) => ({ key: file.path, name: file.name, size: file.size })),
  })),
);

const rows = computed<Row[]>(() => {
  const list: Row[] = [{ key: 'study.json', name: 'study.json', depth: 0, folder: false }];
  list.push({ key: 'files', name: 'files', depth: 0, folder: true });
  if (collapsed.value.has('files')) return list;
  for (const ds of datasetFiles.value) {
    list.push({ key: ds.key, name: ds.name, depth: 1, folder: true });
    if (collapsed.value.has(ds.key)) continue;
    for (const file of ds.files) list.push({ ...file, depth: 2, folder: false });
  }
  return list;
});

// the count of the data files and their total size, as GitHub shows the commit count over the list
const summary = computed(() => {
  const files = datasetFiles.value.flatMap((ds) => ds.files);
  const size = files.reduce((total, file) => total + (file.size || 0), 0);
  const count = `${files.length} ${files.length === 1 ? 'data file' : 'data files'}`;
  return size ? `${count} · ${getSizeLabel(size)}` : count;
});

function toggle(key: string) {
  const next = new Set(collapsed.value);
  if (!next.delete(key)) next.add(key);
  collapsed.value = next;
}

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
// GitHub's boxes: a white box with a thin border and round corners, a grey header row
.study-files__box {
  border: 1px solid $grey-4;
  border-radius: 6px;
  background: white;
  overflow: hidden;
}

.study-files__header {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 12px 16px;
  background: $grey-1;
  border-bottom: 1px solid $grey-4;
  font-size: 0.875rem;
  color: $grey-10;
}

.study-files__title {
  font-weight: 600;
}

.study-files__summary {
  margin-left: auto;
  color: $grey-7;
}

.study-files__row {
  display: flex;
  align-items: center;
  gap: 8px;
  min-height: 40px;
  padding: 6px 16px;
  font-size: 0.875rem;
  color: $grey-10;

  & + & {
    border-top: 1px solid $grey-3;
  }

  &:hover {
    background: $grey-1;
  }
}

.study-files__row--folder {
  cursor: pointer;

  &:focus-visible {
    outline: 2px solid $primary;
    outline-offset: -2px;
  }
}

.study-files__chevron {
  flex-shrink: 0;
  color: $grey-7;
}

.study-files__folder-icon {
  flex-shrink: 0;
  color: $grey-7;
}

.study-files__file-icon {
  flex-shrink: 0;
  color: $grey-6;
}

.study-files__name {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.study-files__size {
  margin-left: auto;
  padding-left: 16px;
  flex-shrink: 0;
  color: $grey-7;
  font-variant-numeric: tabular-nums;
}

.study-files__readme {
  margin-top: 16px;
}

.study-files__readme-title {
  font-weight: 600;
}

// One small type for the whole README, the size of the file list: the headings differ from the text by weight, not
// by size. QMarkdown sets the heading sizes with !important, so these do too.
.study-files__readme-body {
  padding: 16px 24px 24px;
  font-size: 0.875rem;
  line-height: 1.6;
  color: $grey-10;
  overflow-wrap: anywhere;

  & > :deep(:first-child) {
    margin-top: 0;
  }

  & > :deep(:last-child) {
    margin-bottom: 0;
  }

  :deep(.q-markdown--heading-h1),
  :deep(.q-markdown--heading-h2),
  :deep(.q-markdown--heading-h3) {
    padding: 0;
    border-bottom: 0;
    font-weight: 600;
    line-height: 1.4 !important;
    letter-spacing: normal;
    color: $grey-10;
  }

  // the study name: the only heading a little larger, with a rule under it as on GitHub
  :deep(.q-markdown--heading-h1) {
    margin: 0 0 12px;
    padding-bottom: 8px;
    border-bottom: 1px solid $grey-3;
    font-size: 1rem !important;
  }

  :deep(.q-markdown--heading-h2) {
    margin: 20px 0 6px;
    font-size: 0.875rem !important;
  }

  :deep(.q-markdown--heading-h3) {
    margin: 12px 0 4px;
    font-size: 0.875rem !important;
    color: $grey-8;
  }

  :deep(p),
  :deep(ul),
  :deep(ol) {
    margin: 0 0 8px;
  }

  :deep(ul),
  :deep(ol) {
    padding-left: 1.5em;
  }

  :deep(li + li) {
    margin-top: 2px;
  }

  // the links at the weight of the text: the red underline marks them
  :deep(a.q-markdown--link) {
    font-weight: inherit;
  }

  // inline code: a light grey ground, no border
  :deep(.q-markdown--token) {
    padding: 0.1em 0.35em;
    border: 0;
    border-radius: 4px;
    background: rgba(175, 184, 193, 0.2);
    font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
    font-size: 85%;
    color: inherit;
  }
}

@media (max-width: $breakpoint-xs-max) {
  .study-files__readme-body {
    padding: 16px;
  }
}
</style>
