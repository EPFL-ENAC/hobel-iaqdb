<template>
  <q-page class="contribute-page">
    <div class="row">
      <div class="col"></div>
      <div class="col-12 col-md-8 contribute-page__column">
        <h1 class="contribute-page__title">{{ t('contribute_title') }}</h1>
        <div v-if="showIntro">
          <q-card flat>
            <q-card-section class="q-pa-none">
              <q-markdown no-heading-anchor-links :src="ContributeMd" class="page-prose" />
            </q-card-section>
          </q-card>
          <div class="contribute-page__actions">
            <q-btn
              unelevated
              no-caps
              color="primary"
              :label="t('start')"
              @click="onStart"
            />
            <q-btn
              outline
              no-caps
              color="grey-8"
              :label="t('resume')"
              :disable="!contrib.inProgress"
              @click="onResume"
            />
          </div>
        </div>
        <div v-else>
          <study-stepper
            @pause="showIntro = true"
            @submit="onSubmit"
          />
        </div>
      </div>
      <div class="col"></div>
    </div>
    <study-start-dialog v-model="showStart" @started="onStarted" />
    <study-upload-dialog v-model="showUpload" @close="onUploaded" />
  </q-page>
</template>

<script setup lang="ts">
import ContributeMd from '@/assets/contribute.md';
import StudyStepper from '@/components/contribute/StudyStepper.vue';
import StudyUploadDialog from '@/components/contribute/StudyUploadDialog.vue';
import StudyStartDialog from '@/components/contribute/StudyStartDialog.vue';

const { t } = useI18n();
const contrib = useContributeStore();

const showIntro = ref(true);
const showStart = ref(false);
const showUpload = ref(false);

function onStart() {
  showStart.value = true;
}

function onStarted() {
  showIntro.value = false;
}

function onResume() {
  showIntro.value = false;
}

function onSubmit() {
  // TODO contribute store to upload stuff
  showUpload.value = true;
}

function onUploaded() {
  showIntro.value = true;
}
</script>

<style scoped lang="scss">
.contribute-page {
  padding-bottom: 64px;
}

// on a phone or a tablet the column takes the full width, with the gutter of the other pages
.contribute-page__column {
  @media (max-width: $breakpoint-sm-max) {
    padding: 0 24px;
  }

  @media (max-width: $breakpoint-xs-max) {
    padding: 0 16px;
  }
}

// the study page's title: no band, dark grey on white, the text close below
.contribute-page__title {
  max-width: 40ch;
  margin: 0;
  padding: 48px 0 32px;
  font-size: clamp(1.75rem, 1.2rem + 1.4vw, 2.5rem);
  font-weight: 400;
  line-height: 1.2;
  letter-spacing: -0.01em;
  color: $grey-10;

  @media (max-width: $breakpoint-xs-max) {
    padding: 32px 0 24px;
  }
}

.contribute-page__actions {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
  margin-top: 40px;
}
</style>
