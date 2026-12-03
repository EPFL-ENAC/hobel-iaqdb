<template>
  <DownloadDialog
    v-model="showDialog"
    :custom-selection="emailSelection"
    :default-title="t('explore_download.relationship_title', { x, y })"
    :intro="t('explore_download.relationship_too_large')"
  />
</template>

<script setup lang="ts">
/**
 * The observations behind a relationship chart, as a zip: their download sits
 * in the chart's export menu, under "Underlying data". The dialog stays here,
 * in the card, so it opens once the menu has closed.
 */
import axios from 'axios';
import DownloadDialog from '@/components/DownloadDialog.vue';
import { DATA_EXPORT, save } from '@/components/explore/figureImage';
import { downloadRelationships, relationshipSelection } from '@/api/download';
import { useChartFormat } from '@/composables/useChartFormat';
import { notifyError } from '@/utils/notify';
import type { DownloadSelection } from '@/models';

const props = defineProps<{ x: string; y: string; count?: number | undefined }>();
const { t } = useI18n();
const { formatCompact } = useChartFormat();

const downloading = ref(false);
const showDialog = ref(false);
const emailSelection = ref<DownloadSelection>();

/** the card's menu, which lists this download under "Underlying data" */
const setDataExport = inject(DATA_EXPORT, null);

watchEffect(() => {
  setDataExport?.({
    label: t('explore_download.relationship_item'),
    caption:
      props.count !== undefined
        ? t('explore_download.relationship_caption_count', { count: formatCompact(props.count) })
        : t('explore_download.relationship_caption'),
    loading: downloading.value,
    download: () => void onDownload(),
  });
});

onBeforeUnmount(() => setDataExport?.(null));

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
