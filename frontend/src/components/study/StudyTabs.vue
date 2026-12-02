<template>
  <div>
    <q-tabs v-model="tab" dense no-caps inline-label align="left" class="page-tabs">
      <q-tab name="buildings" :icon="symOutlinedApartment" :label="t('buildings')" />
      <q-tab name="instruments" :icon="symOutlinedSensors" :label="t('instruments')" />
      <q-tab name="datasets" :icon="symOutlinedDataset" :label="t('datasets')" />
      <q-tab name="files" :icon="symOutlinedFolderOpen" :label="t('files')" />
    </q-tabs>

    <q-tab-panels v-model="tab">
      <q-tab-panel name="buildings" class="q-pl-none q-pr-none">
        <study-buildings :show-map="props.showMap" />
      </q-tab-panel>
      <q-tab-panel name="instruments" class="q-pl-none q-pr-none">
        <study-instruments />
      </q-tab-panel>
      <q-tab-panel name="datasets" class="q-pl-none q-pr-none">
        <study-datasets />
      </q-tab-panel>
      <q-tab-panel name="files" class="q-pl-none q-pr-none">
        <study-files />
      </q-tab-panel>
    </q-tab-panels>
  </div>
</template>

<script setup lang="ts">
import {
  symOutlinedApartment,
  symOutlinedDataset,
  symOutlinedFolderOpen,
  symOutlinedSensors,
} from '@quasar/extras/material-symbols-outlined';
import StudyBuildings from '@/components/study/StudyBuildings.vue';
import StudyInstruments from '@/components/study/StudyInstruments.vue';
import StudyDatasets from '@/components/study/StudyDatasets.vue';
import StudyFiles from '@/components/study/StudyFiles.vue';

interface Props {
  showMap?: boolean;
}
const props = withDefaults(defineProps<Props>(), {
  showMap: false,
});

const { t } = useI18n();

const tab = ref('buildings');
</script>
