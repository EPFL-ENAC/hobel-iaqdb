/**
 * The reader's own line on the monthly pattern (#234): the median of the
 * daily means of the file in each period of the view, with no band. It
 * follows the view: the calendar months or the seasons of all years, the
 * months or seasons of one year, the days of one month.
 */
import type { Ref } from 'vue';
import type { PatternBy, PatternSlot } from '@/components/explore/patternLines';
import { FIGURE_MINE, shortParameterName } from '@/components/plots/charts';
import { useChartFormat } from '@/composables/useChartFormat';
import type { Levels, Window } from '@/utils/compare/levels';

/** the reader's line as the chart draws it */
export interface MyLine {
  label: string;
  color: string;
  /** the median per slot, null where the file has no day in it */
  values: (number | null)[];
}

/** a request's date, `YYYY-MM-DD`, as ms wall clock in UTC */
function dayMs(date: string): number {
  return Date.parse(`${date}T00:00:00Z`);
}

export function useMyPatternLine(
  parameter: Ref<string | null>,
  level: Ref<{ by: PatternBy; from: string | null; to: string | null } | null>,
  slots: Ref<PatternSlot[]>,
) {
  const { t } = useI18n();
  const { formatValue } = useChartFormat();
  const compareStore = useCompareStore();

  /** the file has the pollutant shown */
  const inFile = computed(() => compareStore.active && !!parameter.value && compareStore.has(parameter.value));

  /** the levels of the file per slot of the view */
  const points = computed<(Levels | null)[]>(() => {
    const slug = parameter.value;
    const current = level.value;
    if (!inFile.value || !slug || !current) return [];
    const window: Window | undefined =
      current.from && current.to ? { from: dayMs(current.from), to: dayMs(current.to) } : undefined;
    const levels = compareStore.pattern(slug, current.by, window);
    return slots.value.map((slot) => levels.get(slot.key) ?? null);
  });

  const line = computed<MyLine | null>(() =>
    points.value.some(Boolean)
      ? { label: t('compare.mine'), color: FIGURE_MINE, values: points.value.map((p) => p?.p50 ?? null) }
      : null,
  );

  /** why the line is not there: the file has no such pollutant, or no day in the view */
  const note = computed(() => {
    if (!compareStore.active || !parameter.value || !level.value) return '';
    if (!inFile.value) return t('compare.not_in_file', { pollutant: shortParameterName(parameter.value) });
    return line.value ? t('compare.mine_reading') : t('compare.pattern_none');
  });

  /** the tooltip row of a slot: the median, the middle half and the days */
  function tipOf(index: number, unit: string): string {
    const p = points.value[index];
    if (!p) return '';
    const u = unit ? ` ${unit}` : '';
    return t('compare.pattern_tip', {
      value: `${formatValue(p.p50)}${u}`,
      low: formatValue(p.p25),
      high: formatValue(p.p75),
      days: t('compare.days', p.n),
    });
  }

  return { line, note, tipOf };
}
