<template>
  <div class="compare-format">
    <p>{{ t('compare.format.lead') }}</p>

    <div class="compare-format__columns" role="table" :aria-label="t('compare.format.columns_label')">
      <div class="compare-format__column compare-format__column--head" role="row">
        <span role="columnheader">{{ t('compare.format.column') }}</span>
        <span role="columnheader">{{ t('compare.format.holds') }}</span>
        <span role="columnheader">{{ t('compare.format.example') }}</span>
      </div>
      <div v-for="(name, i) in FILE_COLUMNS" :key="name" class="compare-format__column" role="row">
        <code role="cell">{{ name }}</code>
        <span role="cell">{{ t(`compare.format.columns.${name}`) }}</span>
        <code role="cell">{{ TEMPLATE_ROWS[0]![i] }}</code>
      </div>
    </div>

    <div class="text-weight-medium q-mt-md q-mb-xs">{{ t('compare.format.sample') }}</div>
    <pre class="compare-format__sample">{{ sample }}</pre>
    <q-btn
      outline
      no-caps
      icon="download"
      class="compare-format__download q-mt-sm"
      :label="t('compare.format.download')"
      @click="download"
    />

    <ul class="compare-format__rules">
      <li>{{ t('compare.format.rules.space') }}</li>
      <li>{{ t('compare.format.rules.missing') }}</li>
      <li>{{ t('compare.format.rules.time') }}</li>
      <li>{{ t('compare.format.rules.extra') }}</li>
    </ul>

    <q-expansion-item
      dense
      dense-toggle
      class="compare-format__parameters"
      icon="list"
      :label="t('compare.format.parameters', { count: parameters.length })"
    >
      <div class="compare-format__parameter compare-format__parameter--head">
        <span>{{ t('compare.format.parameter') }}</span>
        <span>{{ t('compare.format.units') }}</span>
      </div>
      <div v-for="p in parameters" :key="p.slug" class="compare-format__parameter">
        <span
          ><code>{{ p.slug }}</code> {{ p.label }}</span
        >
        <span>{{ Object.keys(p.conversions).join(', ') }}</span>
      </div>
    </q-expansion-item>
  </div>
</template>

<script setup lang="ts">
/**
 * The file layout of "Compare my data" (#234): the five columns, the first
 * rows of the template, the template as a download and the pollutants with
 * their units. The layout is the long layout of the data upload.
 */
import { exportFile } from 'quasar';
import { FILE_COLUMNS } from '@/utils/compare/parse';
import { TEMPLATE_NAME, TEMPLATE_ROWS, templateCsv } from '@/utils/compare/template';
import type { ExploreParameter } from '@/models';

defineProps<{ parameters: ExploreParameter[] }>();

/** the rows of the template that the sample shows */
const SAMPLE_ROWS = 4;

const { t } = useI18n();

const sample = [FILE_COLUMNS.join(','), ...TEMPLATE_ROWS.slice(0, SAMPLE_ROWS).map((row) => row.join(',')), '…'].join(
  '\n',
);

function download(): void {
  exportFile(TEMPLATE_NAME, templateCsv(), { mimeType: 'text/csv;charset=utf-8' });
}
</script>

<style scoped lang="scss">
.compare-format__columns {
  display: grid;
  gap: 4px;
}

.compare-format__column {
  display: grid;
  grid-template-columns: 110px minmax(0, 1fr) 180px;
  gap: 12px;
  align-items: baseline;
}

.compare-format__column--head,
.compare-format__parameter--head {
  color: $grey-8;
  font-size: 12px;
}

.compare-format__sample {
  margin: 0;
  padding: 8px 12px;
  border-radius: 4px;
  background: $grey-2;
  font-size: 12px;
  overflow-x: auto;
}

.compare-format__download {
  color: $figure-mine;
}

.compare-format__rules {
  margin: 12px 0;
  padding-left: 20px;
}

.compare-format__parameters {
  border: 1px solid $grey-4;
  border-radius: 4px;
}

.compare-format__parameter {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(0, 1fr);
  gap: 12px;
  padding: 2px 16px;
  font-size: 13px;
}

@media (max-width: $breakpoint-xs-max) {
  .compare-format__column {
    grid-template-columns: 90px minmax(0, 1fr);
  }

  .compare-format__column > :last-child {
    display: none;
  }
}
</style>
