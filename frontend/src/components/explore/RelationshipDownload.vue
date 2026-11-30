<template>
  <button
    type="button"
    class="figure-link q-ml-auto"
    :disabled="downloading"
    @click="onDownload"
  >
    <q-icon name="download" size="14px" class="q-mr-xs" />
    {{ t('explore_download.relationship_button') }}
  </button>
  <DownloadDialog
    v-model="showDialog"
    :custom-selection="emailSelection"
    :default-title="t('explore_download.relationship_title', { x, y })"
    :intro="t('explore_download.relationship_too_large')"
  />
</template>

<script setup lang="ts">
import axios from 'axios';
import DownloadDialog from '@/components/DownloadDialog.vue';
import { save } from '@/components/explore/figureImage';
import { downloadRelationships, relationshipSelection } from '@/api/download';
import { notifyError } from '@/utils/notify';
import type { DownloadSelection } from '@/models';

const props = defineProps<{ x: string; y: string }>();
const { t } = useI18n();

const downloading = ref(false);
const showDialog = ref(false);
const emailSelection = ref<DownloadSelection>();

async function onDownload(): Promise<void> {
  const sel = relationshipSelection(props.x, props.y);
  downloading.value = true;
  try {
    const { blob, filename } = await downloadRelationships(sel);
    save(blob, filename);
  } catch (err) {
    if (axios.isAxiosError(err)) {
      if (err.response?.status === 413) {
        emailSelection.value = sel;
        showDialog.value = true;
        return;
      }
      if (err.response?.data instanceof Blob) {
        try {
          const parsed = JSON.parse(await err.response.data.text()) as {
            detail?: string;
          };
          if (parsed.detail) {
            notifyError(new Error(parsed.detail));
            return;
          }
        } catch {
          // fall through to generic error notification
        }
      }
    }
    notifyError(err);
  } finally {
    downloading.value = false;
  }
}
</script>
