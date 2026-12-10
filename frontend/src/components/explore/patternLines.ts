/**
 * The lines of the monthly pattern (#232): one per group of the split, with
 * a point per period of the level and the share above the reference.
 */
import type { ExploreBucket, ExploreResult, ExploreStats } from '@/models';

/** a year by month, a month by day, all years by calendar month, or by season */
export type PatternBy = 'month' | 'day' | 'month_of_year' | 'season';
/** the climate groups split by those of the reader's scheme: Köppen-Geiger or ASHRAE 169 (#235) */
export type PatternSplit = 'climate_group' | 'ashrae_group' | 'hemisphere' | 'none';

/** the groups of each split, in legend order: a group's colour follows its place */
export const SPLIT_KEYS: Record<Exclude<PatternSplit, 'none'>, string[]> = {
  climate_group: ['A', 'B', 'C', 'D', 'E'],
  ashrae_group: ['0', '1', '2', '3', '4', '5', '6', '7', '8'],
  hemisphere: ['north', 'south'],
};

/** the seasons from the start of the year, as the backend keys them */
export const SEASONS = ['winter', 'spring', 'summer', 'autumn'];

/** a period of the level, on the x axis */
export interface PatternSlot {
  key: string;
  label: string;
}

export interface PatternPoint {
  stats: ExploreStats;
  /** the stats bucket, with the datasets and spaces behind the point */
  bucket: ExploreBucket;
  /** 0..1 of the periods above the reference */
  above: number | null;
}

/** how a line looks: its legend label, colour and place */
export interface LineLook {
  label: string;
  color: string;
  order: number;
}

export interface PatternLine extends LineLook {
  /** the group of the split; null for its unknown group, or without a split */
  key: string | null;
  /** one per slot, null where the slot has no point */
  points: (PatternPoint | null)[];
}

/**
 * Every period of the level, gaps included: the months or days from `from`
 * to `to`, the 12 calendar months, or the 4 seasons.
 */
export function slotsOf(
  by: PatternBy,
  period: { from: string | null; to: string | null },
  locale: string,
  seasonLabel: (key: string) => string,
): PatternSlot[] {
  if (by === 'season') return SEASONS.map((key) => ({ key, label: seasonLabel(key) }));
  const format = new Intl.DateTimeFormat(
    locale,
    by === 'day' ? { day: 'numeric', timeZone: 'UTC' } : { month: 'short', timeZone: 'UTC' },
  );
  if (by === 'month_of_year')
    return Array.from({ length: 12 }, (_, i) => ({ key: String(i + 1), label: format.format(Date.UTC(2000, i, 1)) }));
  const out: PatternSlot[] = [];
  const end = new Date(`${period.to}T00:00:00Z`);
  for (const date = new Date(`${period.from}T00:00:00Z`); date < end;) {
    out.push({ key: date.toISOString().slice(0, 10), label: format.format(date) });
    if (by === 'month') date.setUTCMonth(date.getUTCMonth() + 1);
    else date.setUTCDate(date.getUTCDate() + 1);
  }
  return out;
}

/** the slot of a bucket: a date at month or day grain, the key itself otherwise */
function slotKey(by: PatternBy, key: string | null | undefined): string {
  if (!key) return '';
  return by === 'month' || by === 'day' ? key.slice(0, 10) : key;
}

/** a point's id: its slot, then its group */
function pointId(by: PatternBy, bucket: ExploreBucket): string {
  return `${slotKey(by, bucket.key[0])}|${bucket.key[1] ?? ''}`;
}

/**
 * The lines of a level, in legend order, and the count of points hidden as
 * they have fewer spaces than the minimum (#232). A line with no point left
 * is not there.
 */
export function toLines(
  by: PatternBy,
  slots: PatternSlot[],
  stats: ExploreResult,
  exceedance: ExploreResult | null,
  look: (key: string | null) => LineLook,
): { lines: PatternLine[]; hidden: number } {
  const shares = new Map(
    (exceedance?.buckets || []).flatMap((b) => (b.exceedance ? [[pointId(by, b), b.exceedance.share] as const] : [])),
  );
  const index = new Map(slots.map((slot, i) => [slot.key, i]));
  const lines = new Map<string | null, PatternLine>();
  let hidden = 0;
  for (const bucket of stats.buckets) {
    const at = index.get(slotKey(by, bucket.key[0]));
    if (at === undefined || !bucket.stats) continue;
    if (!bucket.enough) {
      hidden += 1;
      continue;
    }
    const key = bucket.key[1] ?? null;
    const line = lines.get(key) ?? { key, ...look(key), points: slots.map(() => null) };
    lines.set(key, line);
    line.points[at] = { stats: bucket.stats, bucket, above: shares.get(pointId(by, bucket)) ?? null };
  }
  return { lines: [...lines.values()].sort((a, b) => a.order - b.order), hidden };
}

/**
 * The labels of the lines that mix the hemispheres or the climate groups
 * (#232), from the readings counted by climate group and hemisphere. Mixed
 * hemispheres matter by calendar period only: the seasons already align them.
 * An unknown group is no second group.
 */
export function mixedLines(
  by: PatternBy,
  split: PatternSplit,
  lines: PatternLine[],
  mix: ExploreResult | null,
): { hemispheres: string[]; climates: string[] } {
  const seen = new Map<string | null, { hemispheres: Set<string>; climates: Set<string> }>();
  for (const bucket of mix?.buckets || []) {
    const [climate, hemisphere] = bucket.key;
    const key = split === 'none' ? null : ((split === 'hemisphere' ? hemisphere : climate) ?? null);
    const groups = seen.get(key) ?? { hemispheres: new Set(), climates: new Set() };
    seen.set(key, groups);
    if (hemisphere) groups.hemispheres.add(hemisphere);
    if (climate) groups.climates.add(climate);
  }
  const mixing = (side: 'hemispheres' | 'climates') =>
    lines.filter((line) => (seen.get(line.key)?.[side].size ?? 0) > 1).map((line) => line.label);
  return {
    hemispheres: by === 'season' ? [] : mixing('hemispheres'),
    climates: mixing('climates'),
  };
}
