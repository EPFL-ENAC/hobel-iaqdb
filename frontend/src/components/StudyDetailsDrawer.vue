<template>
  <div class="q-pa-md">
    <div v-if="!catalogStore.study" class="q-gutter-md">
      <q-spinner-dots color="primary" size="30px" />
    </div>
    <div v-else>
      <q-toolbar class="q-pa-none">
        <q-toolbar-title>{{ catalogStore.study?.name }}</q-toolbar-title>
        <!-- no "open in new" icon: the details open in a dialog, on this page -->
        <q-btn unelevated no-caps color="primary" size="sm" :label="t('more_details')" @click="onMoreDetails" />
      </q-toolbar>
      <q-separator class="q-mb-md" />
      <study-details />
      <study-dialog v-model="showDialog" />
    </div>
  </div>
</template>

<script setup lang="ts">
import StudyDetails from '@/components/study/StudyDetails.vue';
import StudyDialog from '@/components/study/StudyDialog.vue';

const { t } = useI18n();
const catalogStore = useCatalogStore();

const showDialog = ref(false);

function onMoreDetails() {
  if (!catalogStore.study) {
    return;
  }
  showDialog.value = true;
  //router.push('/study?id=' + catalogStore.study?.identifier);
}
</script>
