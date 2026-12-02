<template>
  <dl v-if="study" class="study-facts">
    <div class="study-facts__group">
      <dt class="study-facts__label">{{ t('study_details.period') }}</dt>
      <dd class="study-facts__value study-facts__period">
        <span class="study-facts__years">{{ years ?? t('study_details.unknown_years') }}</span>
        <span v-if="status" class="study-facts__status" :class="`study-facts__status--${status}`">
          {{ t(`study_details.status.${status}`) }}
        </span>
      </dd>
    </div>

    <div class="study-facts__group">
      <dt class="study-facts__label">{{ t('study_details.website') }}</dt>
      <dd class="study-facts__value">
        <a v-if="websiteUrl" :href="websiteUrl" target="_blank" rel="noopener" class="epfl">{{
          shortUrl(websiteUrl)
        }}</a>
        <span v-else-if="study.website">{{ study.website }}</span>
        <span v-else class="study-facts__none">{{ t('study_details.none') }}</span>
      </dd>
    </div>

    <div class="study-facts__group">
      <dt class="study-facts__label">{{ t('study_details.contributors') }}</dt>
      <dd class="study-facts__value">
        <ul v-if="contributors.length" class="study-facts__people">
          <li v-for="person in contributors" :key="person.id">
            <div class="study-facts__name">{{ person.name }}</div>
            <div v-if="person.institution" class="study-facts__muted">{{ person.institution }}</div>
            <a
              v-if="person.email_public && person.email"
              :href="`mailto:${person.email}`"
              class="epfl study-facts__email"
            >
              {{ person.email }}
            </a>
          </li>
        </ul>
        <span v-else class="study-facts__none">{{ t('study_details.none') }}</span>
      </dd>
    </div>

    <div class="study-facts__group">
      <dt class="study-facts__label">{{ t('study_details.reference') }}</dt>
      <dd class="study-facts__value">
        <template v-if="study.citation || study.doi">
          <p v-if="study.citation" class="study-facts__citation">{{ study.citation }}</p>
          <div v-if="doiUrl" class="study-facts__doi">
            <span class="study-facts__muted">{{ t('study_details.doi') }}</span>
            <a :href="doiUrl" target="_blank" rel="noopener" class="epfl">{{ study.doi }}</a>
          </div>
        </template>
        <span v-else class="study-facts__none">{{ t('study_details.none') }}</span>
      </dd>
    </div>

    <div class="study-facts__group">
      <dt class="study-facts__label">{{ t('study_details.license') }}</dt>
      <dd class="study-facts__value">
        <template v-if="license">
          <div class="study-facts__name">{{ license.label }}</div>
          <div class="study-facts__muted">{{ license.description }}</div>
        </template>
        <span v-else-if="study.license">{{ study.license }}</span>
        <span v-else class="study-facts__none">{{ t('study_details.none') }}</span>
      </dd>
    </div>

    <div class="study-facts__group">
      <dt class="study-facts__label">{{ t('study_details.iaq_id') }}</dt>
      <dd class="study-facts__value study-facts__id">
        <router-link
          :to="{ path: '/study', query: { id: study.identifier } }"
          :title="t('study_details.open_study')"
          class="study-facts__code"
          >{{ study.identifier }}</router-link
        >
        <q-btn
          flat
          dense
          round
          size="sm"
          color="grey-8"
          icon="content_copy"
          :aria-label="t('study_details.copy_id')"
          :title="t('study_details.copy_id')"
          @click="onCopyId"
        />
      </dd>
    </div>
  </dl>
</template>

<script setup lang="ts">
import { copyToClipboard } from 'quasar';
import { licenseOptions } from '@/utils/options';
import { notifyError, notifyInfo } from '@/utils/notify';
import { httpUrl, yearsRange } from '@/utils/strings';

type Status = 'not_started' | 'in_progress' | 'completed';

const catalogStore = useCatalogStore();
const { t } = useI18n();

const currentYear = new Date().getFullYear();

const study = computed(() => catalogStore.study);

const years = computed(() => yearsRange(study.value?.start_year, study.value?.end_year));

/** Where the study stands this year. None when no year is known: there is nothing to tell it from. */
const status = computed<Status | null>(() => {
  const start = study.value?.start_year;
  const end = study.value?.end_year;
  if (!start && !end) return null;
  if (start && start > currentYear) return 'not_started';
  if (!end || end > currentYear) return 'in_progress';
  return 'completed';
});

const websiteUrl = computed(() => httpUrl(study.value?.website));

const contributors = computed(() => study.value?.contributors ?? []);

const doiUrl = computed(() => {
  const doi = study.value?.doi;
  return httpUrl(doi) ?? (doi ? `https://doi.org/${doi}` : undefined);
});

const license = computed(() => licenseOptions.find((option) => option.value === study.value?.license));

/** The address as people read it: without the protocol and the last slash. */
function shortUrl(url: string) {
  return url.replace(/^https?:\/\//i, '').replace(/\/$/, '');
}

function onCopyId() {
  if (!study.value) return;
  void copyToClipboard(study.value.identifier)
    .then(() => notifyInfo(t('study_details.id_copied')))
    .catch(notifyError);
}
</script>

<style scoped lang="scss">
// a fact sheet: a small uppercase label over each value, thin lines between the groups, no bands
.study-facts {
  margin: 0;
  font-size: 0.9375rem;
  line-height: 1.5;
  color: $grey-10;
}

.study-facts__group {
  padding: 1rem 0;

  &:first-child {
    padding-top: 0;
  }

  & + & {
    border-top: 1px solid $grey-4;
  }
}

.study-facts__label {
  margin-bottom: 0.375rem;
  font-size: 0.75rem;
  font-weight: 500;
  letter-spacing: 0.04em;
  text-transform: uppercase;
  color: $grey-7;
}

.study-facts__value {
  margin: 0;
  overflow-wrap: anywhere;
}

.study-facts__period {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0.5rem 0.75rem;
}

// the years as a key number: large and light
.study-facts__years {
  font-size: 1.5rem;
  font-weight: 300;
  line-height: 1.2;
  font-variant-numeric: tabular-nums;
}

// a tag, not a button: a light pill, a dot of the state's color before its name
.study-facts__status {
  display: inline-flex;
  align-items: center;
  gap: 0.4em;
  padding: 0.15em 0.7em;
  border: 1px solid $grey-4;
  border-radius: 999px;
  background: $grey-2;
  font-size: 0.75rem;
  font-weight: 500;
  line-height: 1.4;
  color: $grey-9;

  &::before {
    content: '';
    width: 6px;
    height: 6px;
    border-radius: 50%;
    background: currentColor;
  }

  &--not_started {
    color: $grey-7;
  }

  &--in_progress {
    border-color: $figure-accent-tint;
    background: $figure-accent-tint;
    color: $figure-accent-strong;
  }
}

.study-facts__people {
  margin: 0;
  padding: 0;
  list-style: none;
}

.study-facts__name {
  font-weight: 500;
}

.study-facts__muted {
  font-size: 0.875rem;
  color: $grey-7;
}

// a line of its own, under the institution
.study-facts__email {
  display: inline-block;
  font-size: 0.875rem;
}

.study-facts__none {
  color: $grey-6;
}

.study-facts__citation {
  margin: 0 0 0.25rem;
}

.study-facts__doi {
  display: flex;
  gap: 0.375rem;
  font-size: 0.875rem;
}

.study-facts__id {
  display: flex;
  align-items: center;
  gap: 0.25rem;
}

.study-facts__code {
  min-width: 0;
  font-size: 0.875rem;
  font-variant-numeric: tabular-nums;
  color: $grey-9;

  &:hover {
    color: $primary;
    text-decoration: underline;
  }

  &:focus-visible {
    outline: 2px solid $grey-8;
    outline-offset: 2px;
  }
}
</style>
