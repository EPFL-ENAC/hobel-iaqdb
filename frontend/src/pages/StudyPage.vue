<template>
  <q-page>
    <div class="row">
      <div class="col"></div>
      <div class="col-10">
        <header class="study-page__header">
          <h1 class="study-page__title">{{ catalogStore.study?.name }}</h1>
          <div v-if="authStore.isAuthenticated && authStore.isAdmin" class="study-page__actions">
            <q-btn flat dense round color="grey-8" icon="edit" :title="t('edit')" @click="onShowDraft" />
            <q-btn flat dense round color="negative" icon="delete" :title="t('delete')" @click="onShowDelete" />
          </div>
        </header>
        <study-view />
      </div>
      <div class="col"></div>
    </div>
    <confirm-dialog v-model="showDelete" :text="t('confirm_study_delete', { identifier: catalogStore.study?.name })" @confirm="onDelete"/>
    <confirm-dialog v-model="showDraft" :text="t('confirm_study_draft', { identifier: catalogStore.study?.name })" @confirm="onDraft"/>
  </q-page>
</template>

<script setup lang="ts">
import StudyView from '@/components/study/StudyView.vue';
import ConfirmDialog from '@/components/ConfirmDialog.vue';

const { t } = useI18n();
const authStore = useAuthStore();
const catalogStore = useCatalogStore();
const contributeStore = useContributeStore();
const route = useRoute();
const router = useRouter();

const showDelete = ref(false);
const showDraft = ref(false);

const studyId = computed(() => route.query.id as string);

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
// the study's name as the explore page's title: no band, room above, the content close below
.study-page__header {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 16px;
  padding: 48px 0 16px;

  @media (max-width: $breakpoint-xs-max) {
    padding-top: 32px;
  }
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
  gap: 4px;
  margin-top: 4px;
}
</style>
