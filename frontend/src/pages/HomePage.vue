<template>
  <q-page class="home-page">
    <app-header url="interior-1.jpg" />
    <div class="row">
      <div class="col"></div>
      <div class="col-12 col-md-8 home-page__column">
        <q-card flat class="home-page__intro page-prose">
          <q-card-section class="q-pa-none">
            <q-markdown no-heading-anchor-links :src="IntroductionMd" />
          </q-card-section>
          <q-card-section class="home-page__contacts">
            <div class="page-prose__heading q-mb-md">{{ t('contact_information') }}</div>
            <div class="row q-gutter-lg">
              <div
                v-for="contact in contacts"
                :key="contact.url"
                class="contact text-center"
              >
                <q-img
                  :src="contact.portrait"
                  :alt="contact.name"
                  :ratio="3 / 4"
                  class="rounded-borders"
                />
                <a
                  :href="contact.url"
                  target="_blank"
                  class="epfl q-mt-sm inline-block"
                  >{{ contact.name }}</a
                >
              </div>
            </div>
          </q-card-section>
        </q-card>
        <q-btn
          unelevated
          no-caps
          color="primary"
          :label="t('search_catalog')"
          to="/data-hub"
          class="home-page__action"
        />
      </div>
      <div class="col"></div>
    </div>
  </q-page>
</template>

<script setup lang="ts">
import IntroductionMd from '@/assets/introduction.md';
import AppHeader from '@/components/AppHeader.vue';

const { t } = useI18n();

const contacts = [
  {
    name: 'Dr. Chenxi Liao',
    url: 'https://people.epfl.ch/chenxi.liao',
    portrait: 'portrait_chenxi.jpg',
  },
  {
    name: 'Prof. Dusan Licina',
    url: 'https://people.epfl.ch/dusan.licina',
    portrait: 'portrait_dusan.jpg',
  },
];
</script>

<style scoped lang="scss">
.home-page {
  padding-bottom: 64px;
}

// on a phone or a tablet the column takes the full width, with the gutter of the other pages
.home-page__column {
  @media (max-width: $breakpoint-sm-max) {
    padding: 0 24px;
  }

  @media (max-width: $breakpoint-xs-max) {
    padding: 0 16px;
  }
}

.home-page__intro {
  margin-top: 48px;

  @media (max-width: $breakpoint-xs-max) {
    margin-top: 32px;
  }
}

// the text, then the people, then the way to the data: each one set apart by the same gap
.home-page__contacts {
  padding: 40px 0 0;
}

.home-page__action {
  margin-top: 40px;
}

.contact {
  width: 180px;
}
</style>
