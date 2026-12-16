export interface DBModel {
  id?: number | string;
  [Key: string]: unknown;
}

export interface Person extends DBModel {
  name: string;
  email: string;
  email_public: boolean;
  institution: string;
}

export interface Certification extends DBModel {
  program: string;
  level: string;
}

export interface Location {
  long: number;
  lat: number;
  altitude?: number | undefined;
  climate_zone?: string | undefined;
  timezone?: string | undefined;
}

export interface Building extends DBModel {
  identifier: string;
  country: string;
  /** first administrative level, found from the coordinates when the study is published */
  region?: string | undefined;
  city: string;
  postcode?: string | undefined;
  timezone?: string | undefined;
  long?: number | undefined;
  lat?: number | undefined;
  altitude?: number | undefined;
  climate_zone?: string | undefined;
  /** ASHRAE 169 zone, as 4A, found from the coordinates when the study is published (#235) */
  ashrae_zone?: string | undefined;
  type?: string;
  other_type?: string | undefined;
  outdoor_env?: string;
  other_outdoor_env?: string | undefined;
  green_certified?: string;
  construction_year?: number;
  renovation?: string;
  renovation_details?: string | undefined;
  renovation_year?: number | undefined;
  mechanical_ventilation?: string;
  particle_filtration_system?: string;
  particle_filtration_rating?: number;
  operable_windows?: string;
  airtightness?: number;
  age_group?: string;
  socioeconomic_status?: string;
  smoking?: string;
  spaces?: Space[];
  certifications?: Certification[];
}

interface ListResult {
  total: number;
  skip: number | undefined;
  limit: number | undefined;
}

export interface Study extends DBModel {
  identifier: string;
  name: string;
  description: string;
  website?: string;
  start_year?: number;
  end_year?: number;
  duration?: number;
  occupant_impact?: string[];
  other_indoor_param?: string[];
  citation?: string;
  doi?: string;
  funding?: string;
  ethics?: string;
  license?: string;
  data_processing?: string;
  contributors?: Person[];
  buildings?: Building[];
  instruments?: Instrument[];
  datasets?: Dataset[];
}
export interface ParseError {
    loc: string;
    msg: string;
    severity: string;
}

export interface StudyDraftParseResult {
    study: Study | null;
    errors: ParseError[];
}

export interface StudiesResult extends ListResult {
  data: Study[];
}

export interface StudySummary extends DBModel {
  identifier: string;
  name: string | null;
  description: string | null;
  countries: string[];
  cities: string[];
  start_year: number | null;
  end_year: number | null;
  buildings_count: number;
  datasets_count: number;
}
export interface StudySummariesResult extends ListResult {
  data: StudySummary[];
}
export interface Space extends DBModel {
  identifier: string;
  type: string;
  floor_area?: number | undefined;
  space_volume?: number | undefined;
  occupancy_density?: number | undefined;
  occupancy_number?: number | undefined;
  occupancy?: string | undefined;
  mechanical_ventilation_type?: string | undefined;
  other_mechanical_ventilation_type?: string | undefined;
  cooling_type?: string | undefined;
  other_cooling_type?: string | undefined;
  heating_type?: string | undefined;
  other_heating_type?: string | undefined;
  air_filtration?: string | undefined;
  printers?: string | undefined;
  carpets?: string | undefined;
  combustion_sources?: string | undefined;
  major_combustion_sources?: string | undefined;
  minor_combustion_sources?: string | undefined;
  pets?: string | undefined;
  dampness?: string | undefined;
  mold?: string | undefined;
  detergents?: string | undefined;
}

export interface Instrument extends DBModel {
  identifier: string;
  manufacturer: string;
  model: string;
  equipment_grade_rating: string;
  placement: string;
  parameters?: InstrumentParameter[];
}

export interface InstrumentParameter extends DBModel {
  physical_parameter: string;
  analysis_method?: string;
  measurement_uncertainty?: string;
  note?: string;
}

export interface InstrumentsResult extends ListResult {
  data: Instrument[];
}

export interface Variable extends DBModel {
  name: string;
  type: string;
  unit?: string;
  format?: string;
  reference?: string;
}

export interface Dataset extends DBModel {
  name: string;
  description?: string;
  folder: FileNode;
  variables?: Variable[];
  // measurement load state, set by the backend after publish
  summary_status?: LoadStatus;
}

export type LoadStatus = 'pending' | 'ready' | 'failed';

/** Where every row of a dataset's files went (backend LoadReport). */
export interface LoadReport {
  loaded: number;
  missing: number;
  statistical: number;
  unknown_parameter: Record<string, number>;
  unknown_statistic: Record<string, number>;
  unknown_unit: Record<string, number>;
  unparseable_value: Record<string, number>;
  unparseable_timestamp: number;
  unlinked_building: number;
  unlinked_space: number;
  unlinked_instrument: number;
}

/** Measurement load state of a dataset (admin). */
export interface DatasetLoad {
  id: number;
  name: string;
  study_id: number;
  study_identifier: string;
  study_name?: string;
  summary_status: LoadStatus;
  summary_error?: string;
  load_report?: LoadReport;
  load_started_at?: string;
  load_finished_at?: string;
}

export interface DatasetLoadsResult extends ListResult {
  data: DatasetLoad[];
}

export interface FileNode {
  name: string;
  path: string;
  size: number | undefined;
  alt_name: string | undefined;
  alt_path: string | undefined;
  alt_size: number | undefined;
  is_file: boolean;
  children: FileNode[] | undefined;
}

export interface UploadResult {
  files: FileNode[];
}

// ---- Explore charts API (/stats/*), mirrors backend api/models/explore.py

export type ExploreEntity = 'studies' | 'buildings' | 'spaces' | 'datasets' | 'instruments';
/** `space`: one mean per (dataset, space) over the period, for long-term references */
export type ExploreGrain = 'day' | 'hour' | 'raw' | 'space';
export type ExploreSource = 'metadata' | 'measurements' | 'relationships';
export type ExploreAgg =
  | 'count'
  | 'availability'
  | 'coverage'
  | 'stats'
  | 'exceedance'
  | 'sample'
  | 'pairs'
  | 'matrix'
  | 'partners'
  | 'partnered';

export interface ExploreDimension {
  key: string;
  label: string;
  entity: 'study' | 'building' | 'space' | 'dataset' | 'instrument' | 'parameter' | 'time';
  filter_path: string | null;
  drill_to: string | null;
  kind: 'category' | 'time';
}

/** A reference value of a pollutant, from the science team's benchmark workbook. */
export interface ExploreBenchmark {
  id: string;
  parameter: string;
  /** exactly one reference per pollutant is its default */
  is_default: boolean;
  source: string;
  institution: string;
  year: number | null;
  region: string;
  limit_type: string;
  legal_status: string | null;
  setting: string | null;
  averaging: 'hour' | 'day' | 'long_term';
  /** the query grain whose values compare with the reference */
  grain: 'hour' | 'day' | 'space';
  /** the averaging period as the source words it, e.g. "8-hour TWA" */
  period: string;
  value: number;
  unit: string;
  qualifier: string | null;
  url: string | null;
  note: string | null;
}

/** A unit to the canonical unit of a parameter: value * factor + offset (#234). */
export interface ExploreConversion {
  factor: number;
  offset: number;
}

export interface ExploreParameter {
  slug: string;
  label: string;
  reference: string;
  unit: string;
  /** each accepted unit to the canonical unit, as the data upload converts it */
  conversions: Record<string, ExploreConversion>;
  benchmarks: ExploreBenchmark[];
}

export interface ExploreSchema {
  dimensions: ExploreDimension[];
  parameters: ExploreParameter[];
  metrics: string[];
  version: number;
}

/** Same dialect as /catalog/*, anchored on the study. */
export interface ExploreFilter {
  [key: string]: unknown;
  $building?: Record<string, unknown>;
  $space?: Record<string, unknown>;
  $dataset?: Record<string, unknown>;
  $instrument?: Record<string, unknown>;
}

export interface ExploreParams {
  filter?: ExploreFilter;
  from?: string;
  to?: string;
  parameters?: string[];
  by?: string[];
  agg?: ExploreAgg;
  grain?: ExploreGrain;
  qualifier?: string[];
  threshold?: number;
  entity?: ExploreEntity;
  fields?: string[];
  x?: string;
  y?: string;
  method?: 'pearson' | 'spearman';
}

/** The Explore selection a download covers (filter as JSON). */
export interface DownloadSelection {
  filter?: string;
  parameters?: string[];
  from?: string;
  to?: string;
  x?: string;
  y?: string;
}

export interface RelationshipDownloadSelection {
  filter?: string;
  x: string;
  y: string;
  from?: string;
  to?: string;
}

export interface DownloadForm extends DownloadSelection {
  email: string;
  title: string;
  description: string;
}

export interface DownloadDatasetPreview {
  dataset_id: number;
  dataset: string;
  study: string;
  study_name?: string | null;
  n_records: number;
}

export interface DownloadEstimate {
  n_records: number;
  n_datasets: number;
  n_embargoed_studies: number;
  max_records: number;
  datasets: DownloadDatasetPreview[];
  embargoed_datasets: DownloadDatasetPreview[];
}

export interface DownloadRequest {
  id: number;
  email: string;
  title: string;
  description: string;
  query: DownloadSelection;
  status: 'pending' | 'running' | 'ready' | 'failed' | 'expired';
  error?: string;
  attempts: number;
  n_records: number;
  size?: number;
  client_ip?: string;
  created_at: string;
  ready_at?: string;
  notified_at?: string;
  expires_at?: string;
}

export interface DownloadRequestsResult {
  total: number;
  skip: number;
  limit: number;
  data: DownloadRequest[];
}

export interface ExploreStats {
  mean: number;
  sd?: number;
  min: number;
  p05: number;
  p25: number;
  p50: number;
  p75: number;
  p95: number;
  max: number;
}

export interface ExploreBucket {
  key: (string | null)[];
  n: number;
  n_records?: number;
  stats?: ExploreStats;
  exceedance?: { threshold: number; n_above: number; share: number };
  coverage?: { n_datasets: number; n_missing: number; first_at?: string; last_at?: string };
  availability?: { present: number; total: number };
  fit?: { slope: number | null; intercept: number | null; r2: number | null; r: number | null };
  points?: [number, number][];
  sampled?: boolean;
  /** stats and exceedance (#232): the datasets behind n */
  n_datasets?: number;
  /** stats and exceedance (#232): the buildings behind n */
  n_buildings?: number;
  /** relationships, stats and exceedance: the spaces behind n */
  n_spaces?: number;
  /**
   * relationships: false below the minimum sample size, with no r and no fit;
   * stats and exceedance (#232): false below `meta.min_spaces`, the charts hide the group
   */
  enough?: boolean;
  /** relationships: the studies behind n */
  n_studies?: number;
  /** relationships: the studies behind n, and the median of their r */
  within?: ExploreWithin;
}

/**
 * The studies behind a relationship bucket (#229): the ones with an r first,
 * by r ascending, then the others by n descending; the median of their r,
 * with no median without one.
 */
export interface ExploreWithin {
  median?: number;
  studies: ExploreStudyFit[];
}

/** One study behind a relationship bucket, its pairs alone. */
export interface ExploreStudyFit {
  /** the identifier, as the study dimension keys a study */
  study: string;
  n: number;
  n_spaces: number;
  /** whether the study reaches the minimum sample size by itself */
  enough: boolean;
  /** only if enough, and if neither variable is constant in the study */
  r?: number;
}

export interface ExploreMeta {
  source: ExploreSource;
  agg: ExploreAgg;
  grain: ExploreGrain | 'entity';
  dimensions: string[];
  parameters: string[];
  unit?: string;
  from?: string;
  to?: string;
  n: number;
  n_records?: number;
  version: number;
  available_parameters?: string[];
  /** stats and exceedance (#232): the spaces a bucket needs for `enough` */
  min_spaces?: number;
}

export interface ExploreResult {
  meta: ExploreMeta;
  buckets: ExploreBucket[];
}

export interface Contribution extends DBModel {
  created_at?: string;
  created_by?: string;
  updated_at?: string;
  updated_by?: string;
  published_at?: string;
  published_by?: string;
  data_embargo?: string;
}

export interface StudyBundle {
  study: Study;
  contribution?: Contribution;
}

export interface StudyBundlesQuery {
  q?: string;
  published?: boolean;
  sort?: string;
  desc?: boolean;
  skip: number;
  limit: number;
}
