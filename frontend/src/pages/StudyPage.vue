<template>
  <q-page>
    <div class="page-column">
      <!-- the way back to the map or the list the study was opened from: the data hub keeps its view -->
      <router-link :to="{ name: 'data-hub' }" class="study-page__back">
        <q-icon name="arrow_back" size="18px" />
        {{ t('data_hub_back') }}
      </router-link>
      <header class="study-page__header">
        <h1 class="study-page__title">{{ catalogStore.study?.name }}</h1>
        <div class="study-page__actions">
          <q-btn
            unelevated
            no-caps
            color="grey-10"
            icon="download"
            :label="t('explore_download.button')"
            :disable="!downloadSelection"
            @click="showDownload = true"
          />
          <template v-if="authStore.isAuthenticated && authStore.isAdmin">
            <q-btn flat dense round color="grey-8" icon="edit" :title="t('edit')" @click="onShowDraft" />
            <q-btn flat dense round color="negative" icon="delete" :title="t('delete')" @click="onShowDelete" />
          </template>
        </div>
      </header>
      <study-view />
    </div>
    <download-dialog
      v-model="showDownload"
      :custom-selection="downloadSelection"
      :default-title="catalogStore.study?.name"
      :intro="t('explore_download.study_intro')"
    />
    <confirm-dialog v-model="showDelete" :text="t('confirm_study_delete', { identifier: catalogStore.study?.name })" @confirm="onDelete"/>
    <confirm-dialog v-model="showDraft" :text="t('confirm_study_draft', { identifier: catalogStore.study?.name })" @confirm="onDraft"/>
  </q-page>
</template>

<script setup lang="ts">
import StudyView from '@/components/study/StudyView.vue';
import ConfirmDialog from '@/components/ConfirmDialog.vue';
import DownloadDialog from '@/components/DownloadDialog.vue';
import type { DownloadSelection } from '@/models';

const { t } = useI18n();
const authStore = useAuthStore();
const catalogStore = useCatalogStore();
const contributeStore = useContributeStore();
const route = useRoute();
const router = useRouter();

const showDelete = ref(false);
const showDraft = ref(false);
const showDownload = ref(false);

const studyId = computed(() => route.query.id as string);

// all the measurements of this study: the Explore filter on its identifier, every parameter, every year
const downloadSelection = computed<DownloadSelection | undefined>(() => {
  const identifier = catalogStore.study?.identifier;
  return identifier ? { filter: JSON.stringify({ identifier: [identifier] }), parameters: [] } : undefined;
});

watch(
  () => route.query.id,
  () => updateStudy,
);

onMounted(updateStudy);

function updateStudy() {
  void catalogStore.loadStudy(studyId.value);
}

function onShowDelete() {
  showDelete.value = true;
}

function onDelete() {
  void catalogStore.deleteStudy(studyId.value).then(() => {
    void router.push({ name: 'data-hub' });
  });
}

function onShowDraft() {
  showDraft.value = true;
}

function onDraft() {
  if (!catalogStore.study) {
    return;
  }
  void contributeStore.reinstateDraft(catalogStore.study);
}
</script>

<style scoped lang="scss">
// a quiet link above the title: grey, red on hover, as the tabs
.study-page__back {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  margin-top: 32px;
  font-size: 0.875rem;
  color: $grey-8;
  text-decoration: none;
  transition: color 0.15s ease-in-out;

  &:hover {
    color: $primary;
  }

  &:focus-visible {
    outline: 2px solid $primary;
    outline-offset: 2px;
  }

  @media (max-width: $breakpoint-xs-max) {
    margin-top: 20px;
  }
}

// the study's name as the explore page's title: no band, the content close below
.study-page__header {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 16px;
  padding: 16px 0;
}

.study-page__title {
  font-size: clamp(1.75rem, 1.2rem + 1.4vw, 2.5rem);
  font-weight: 400;
  line-height: 1.2;
  letter-spacing: -0.01em;
  color: $grey-10;
  max-width: 40ch;
  margin: 0;
}

.study-page__actions {
  display: flex;
  flex: none;
  align-items: center;
  gap: 4px;
  margin-top: 4px;
}
</style>
