<template>
  <div>
    <q-img
      :src="url"
      spinner-color="white"
      :style="
        $q.screen.lt.sm
          ? 'height: 144px'
          : $q.screen.lt.md
            ? 'height: 136px'
            : 'height: 220px'
      "
    >
      <div
        :class="
          $q.screen.lt.sm ? 'q-mt-sm' : $q.screen.lt.md ? 'q-mt-md' : 'q-mt-xl'
        "
        class="row q-pa-lg full-width"
        style="background: transparent"
      >
        <div class="col-2"></div>
        <!-- the panel lets the photo show through, the text keeps its full contrast -->
        <div
          class="col-lg-3 col-md-5 col-sm-5 col-xs-6 app-header__panel"
        >
          <div
            :class="
              $q.screen.lt.sm
                ? 'text-h4'
                : $q.screen.lt.md
                  ? 'text-h4'
                  : 'text-h2'
            "
            class="app-header__title"
          >
            {{ t('app_title') }}
          </div>
          <div
            :class="
              $q.screen.lt.sm
                ? 'text-subtitle1'
                : $q.screen.lt.md
                  ? 'text-h6'
                  : 'text-h5'
            "
            class="app-header__subtitle"
          >
            {{ t('app_subtitle') }}
          </div>
        </div>
        <div class="col"></div>
      </div>
    </q-img>
  </div>
</template>

<script setup lang="ts">
import { useQuasar } from 'quasar';

interface AppHeaderProps {
  url: string;
}

defineProps<AppHeaderProps>();

const $q = useQuasar();
const { t } = useI18n();
</script>

<style scoped lang="scss">
// room around the text on all sides: before, it touched the top and bottom of the panel
.app-header__panel {
  padding: 8px 16px;
  background: rgba(255, 255, 255, 0.6);

  @media (min-width: $breakpoint-md-min) {
    padding: 16px 24px;
  }
}

// the page titles' type: normal weight, tight letter-spacing, dark grey
.app-header__title {
  font-weight: 400;
  letter-spacing: -0.01em;
  color: $grey-10;
}

.app-header__subtitle {
  color: $grey-10;
}
</style>
