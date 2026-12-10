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
        :href="action.href"
        :target="action.href ? '_blank' : undefined"
        @click="action.onClick?.()"
      >
        <q-tooltip v-if="action.tooltip || !showActionLabels">{{ action.tooltip ?? action.label }}</q-tooltip>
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
          <q-item clickable v-close-popup tag="a" :href="feedbackUrl" target="_blank">
            <q-item-section>
              <q-item-label>{{ t('feedback') }}</q-item-label>
              <q-item-label caption>{{ t('feedback_info') }}</q-item-label>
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
// An action with its own tooltip shows it at every width.
const showActionLabels = computed(() => $q.screen.gt.md);

// Users report bugs and send suggestions as GitHub issues.
const feedbackUrl = 'https://github.com/EPFL-ENAC/hobel-iaqdb/issues';
// The GitHub mark as an SVG path: the app loads only the Material icons, which have no brand logos.
// The 2-unit margin in the view box matches the inner margin of a Material icon, so the logo is the same size.
const githubIcon =
  'M12 .297c-6.63 0-12 5.373-12 12 0 5.303 3.438 9.8 8.205 11.385.6.113.82-.258.82-.577 0-.285-.01-1.04-.015-2.04-3.338.724-4.042-1.61-4.042-1.61C4.422 18.07 3.633 17.7 3.633 17.7c-1.087-.744.084-.729.084-.729 1.205.084 1.838 1.236 1.838 1.236 1.07 1.835 2.809 1.305 3.495.998.108-.776.417-1.305.76-1.605-2.665-.3-5.466-1.332-5.466-5.93 0-1.31.465-2.38 1.235-3.22-.135-.303-.54-1.523.105-3.176 0 0 1.005-.322 3.3 1.23.96-.267 1.98-.399 3-.405 1.02.006 2.04.138 3 .405 2.28-1.552 3.285-1.23 3.285-1.23.645 1.653.24 2.873.12 3.176.765.84 1.23 1.91 1.23 3.22 0 4.61-2.805 5.625-5.475 5.92.42.36.81 1.096.81 2.22 0 1.606-.015 2.896-.015 3.286 0 .315.21.69.825.57C20.565 22.092 24 17.592 24 12.297c0-6.627-5.373-12-12-12|-2 -2 28 28';

type ToolbarAction = {
  label: string;
  icon: string;
  tooltip?: string;
  to?: string;
  href?: string;
  onClick?: () => void;
};

const actions = computed<ToolbarAction[]>(() => [
  { label: t('glossary.title'), icon: 'menu_book', onClick: () => helpStore.toggleGlossary() },
  { label: t('resources'), icon: 'link', onClick: () => (showResources.value = true) },
  { label: t('cite'), icon: 'format_quote', onClick: () => (showCite.value = true) },
  { label: t('feedback'), icon: githubIcon, tooltip: t('feedback_info'), href: feedbackUrl },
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
