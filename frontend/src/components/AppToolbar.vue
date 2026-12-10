<template>
  <!--
    <q-toolbar class="bg-warning">
      <div>
        <q-icon name="warning" class="on-left q-mb-xs" />Note: this is a
        preliminary version. A lot of functionalities are mocked, to
        experiment/propose what could be the final user interface. Make any
        suggestions at:
        <a
          href="https://github.com/EPFL-ENAC/hobel-iaqdb/issues"
          target="_blank"
          class="text-bold epfl"
          >HOBEL IAQDB project <q-icon name="arrow_outward" /></a
        >.
      </div>
    </q-toolbar>
  -->
  <q-toolbar>
    <router-link to="/" class="q-mt-sm" :aria-label="t('home')">
      <img src="/EPFL_logo.png" alt="EPFL" :style="`height: ${$q.screen.lt.md ? '15px' : '25px'}`" />
    </router-link>
    <span class="q-ml-md text-bold q-mt-xs" :style="`font-size: ${$q.screen.lt.md ? '1.3em' : '1.5em'}`">{{ t('app_title') }}</span>
    <q-tabs
      v-if="!$q.screen.lt.sm"
      shrink
      stretch
      active-color="primary"
      class="q-ml-md"
    >
      <q-route-tab :label="t('home')" :title="t('home_info')" to="/" exact />
      <q-route-tab :label="t('data_hub')" :title="t('data_hub_info')" to="/data-hub" exact />
      <q-route-tab :label="t('explore')" :title="t('explore_info')" to="/explore" exact />
      <q-route-tab :label="t('contribute')" :title="t('contribute_info')" to="/contribute" exact />
    </q-tabs>
    <q-space />
    <span v-if="!$q.screen.lt.md">
      <q-btn
        v-for="action in actions"
        :key="action.label"
        flat
        no-caps
        dense
        padding="xs sm"
        class="toolbar-action"
        :round="!showActionLabels"
        :icon="action.icon"
        :label="showActionLabels ? action.label : undefined"
        :aria-label="action.label"
        :to="action.to"
        @click="action.onClick?.()"
      >
        <q-tooltip v-if="!showActionLabels">{{ action.label }}</q-tooltip>
      </q-btn>
    </span>
    <q-btn v-if="$q.screen.lt.md" flat round icon="more_vert">
      <q-popup-proxy>
        <q-list class="bg-white">
          <q-item v-if="$q.screen.lt.sm" clickable v-close-popup to="/">
            <q-item-section>
              <q-item-label>{{ t('home') }}</q-item-label>
            </q-item-section>
          </q-item>
          <q-item v-if="$q.screen.lt.sm" clickable v-close-popup to="/data-hub">
            <q-item-section>
              <q-item-label>{{ t('data_hub') }}</q-item-label>
            </q-item-section>
          </q-item>
          <q-item v-if="$q.screen.lt.sm" clickable v-close-popup to="/explore">
            <q-item-section>
              <q-item-label>{{ t('explore') }}</q-item-label>
            </q-item-section>
          </q-item>
          <q-item
            v-if="$q.screen.lt.sm"
            clickable
            v-close-popup
            to="/contribute"
          >
            <q-item-section>
              <q-item-label>{{ t('contribute') }}</q-item-label>
            </q-item-section>
          </q-item>
          <q-separator v-if="$q.screen.lt.sm" />
          <q-item clickable v-close-popup @click="helpStore.toggleGlossary()">
            <q-item-section>
              <q-item-label>{{ t('glossary.title') }}</q-item-label>
            </q-item-section>
          </q-item>
          <q-item clickable v-close-popup @click="showResources = true">
            <q-item-section>
              <q-item-label>{{ t('resources') }}</q-item-label>
            </q-item-section>
          </q-item>
          <q-item clickable v-close-popup @click="showCite = true">
            <q-item-section>
              <q-item-label>{{ t('how_to_cite') }}</q-item-label>
            </q-item-section>
          </q-item>
          <q-item clickable v-close-popup :to="'/admin'">
            <q-item-section>
              <q-item-label>{{ t('administration') }}</q-item-label>
            </q-item-section>
          </q-item>
        </q-list>
      </q-popup-proxy>
    </q-btn>
    <q-separator vertical inset class="q-mx-sm" />
    <a href="https://www.epfl.ch/labs/hobel/" target="_blank" class="flex items-center q-px-xs">
      <span class="text-logo" :style="`font-size: ${$q.screen.lt.md ? '1.2em' : '1.4em'}`">HOBEL</span>
    </a>
    <q-btn
      v-if="$q.screen.lt.md && route.path === '/data-hub'"
      flat
      dense
      round
      icon="menu"
      class="on-right"
      @click="toggleRightDrawer"
    />
  </q-toolbar>

  <simple-dialog
    v-model="showIntro"
    size="md"
    :content="IntroductionMd"
  />

  <simple-dialog v-model="showResources" :title="t('resources')">
    <q-list separator>
      <essential-link
        v-for="link in essentialLinks"
        :key="link.title"
        v-bind="link"
      />
    </q-list>
  </simple-dialog>
  <simple-dialog v-model="showCite" :title="t('how_to_cite')" :content="HowToCiteMd"/>
</template>

<script setup lang="ts">
import { useQuasar } from 'quasar';
import HowToCiteMd from '@/assets/how-to-cite.md';
import IntroductionMd from '@/assets/introduction.md';
import essentialLinks from '@/assets/links.json';
import EssentialLink from '@/components/EssentialLink.vue';
import SimpleDialog from '@/components/SimpleDialog.vue';

const emit = defineEmits(['toggle-right']);

const $q = useQuasar();
const { t } = useI18n();
const settingsStore = useSettingsStore();
const helpStore = useHelpStore();
const route = useRoute();

const showIntro = ref(false);
const showResources = ref(false);
const showCite = ref(false);

onMounted(() => {
  if (!settingsStore.settings?.intro_shown) {
    showIntro.value = true;
    settingsStore.saveSettings({ intro_shown: true });
  }
});

// Labels next to the icons when there is room, a tooltip on the icon alone when there is not.
const showActionLabels = computed(() => $q.screen.gt.md);

const actions = computed(() => [
  { label: t('glossary.title'), icon: 'menu_book', onClick: () => helpStore.toggleGlossary() },
  { label: t('resources'), icon: 'link', onClick: () => (showResources.value = true) },
  { label: t('cite'), icon: 'format_quote', onClick: () => (showCite.value = true) },
  { label: t('admin_short'), icon: 'admin_panel_settings', to: '/admin' },
]);

function toggleRightDrawer() {
  emit('toggle-right');
}
</script>

<style scoped>
/* Quasar puts 12px between a button's icon and its label: halve it to keep the header compact. */
.toolbar-action :deep(.q-icon.on-left) {
  margin-right: 6px;
}
</style>
