import { Injectable, inject } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { API_ORIGIN } from '../../../shared/api-origin';

export interface ReportDefinition {
  code: string;
  name: string;
  source: string;
}

export interface ReportFundStat {
  code: string;
  label: string;
  count: number;
}

/** One count per Project Status; blank counts as Others. */
export interface ReportStatusStat {
  completed: number;
  dropped: number;
  in_progress: number;
  tender: number;
  loa: number;
  others: number;
  not_started: number;
  land_issue: number;
  blank: number;
}

export interface ReportStats {
  districts: number;
  projects: number;
  schemes: number;
  batches: number;
  runs: number;
  status?: ReportStatusStat;
  funds?: ReportFundStat[];
  district_rows?: DistrictSummaryRow[];
}

export type SchemeStatusKey =
  | 'completed'
  | 'dropped'
  | 'in_progress'
  | 'tender'
  | 'loa'
  | 'others'
  | 'not_started'
  | 'land_issue';

export interface SchemeDashboardScheme {
  id: number;
  code: string;
  label: string;
  count?: number;
}

<<<<<<< Updated upstream
// TODO(extension-analytics): Under development. These types and extensionAnalytics()
// match the deployed API; the page that uses them is hidden until it is enhanced.
=======
>>>>>>> Stashed changes
export interface ExtensionCount {
  key: string;
  label: string;
  count: number;
}

export interface ExtensionProject {
  project_id: number;
  project_code: string;
  project_name: string;
  district: string;
  scheme: string;
  status: string;
  extensions: number;
  extension_days: number;
  band: string;
  reasons: string[];
  original_start: string | null;
  original_end: string | null;
  original_days: number | null;
  latest_expected_completion: string | null;
  past_due: boolean;
  days_overdue: number;
  repeat: boolean;
}

export interface ExtensionTimelineRow {
  project_id: number;
  project_name: string;
  district: string;
  original_days: number | null;
  extension_days: number;
  extensions: number;
}

export interface ExtensionAnalytics {
  as_on: string;
  district: number | null;
  districts: { id: number; name: string }[];
  cards: {
    projects_extended: number;
    extensions: number;
    total_days: number;
    average_days: number;
    repeat_projects: number;
    past_due_projects: number;
  };
  lengths: ExtensionCount[];
  reasons: ExtensionCount[];
  repeat: ExtensionCount[];
  repeat_projects: ExtensionProject[];
  past_due: ExtensionProject[];
  timeline: ExtensionTimelineRow[];
  projects: ExtensionProject[];
}

export interface SchemeDashboard {
  schemes: SchemeDashboardScheme[];
  districts: { id: number; name: string }[];
  scheme: SchemeDashboardScheme | null;
  district: number | null;
  total: number;
  status: { key: SchemeStatusKey; label: string; count: number }[];
  progress: {
    physical_avg: number | null;
    financial_avg: number | null;
    physical_reported: number;
    financial_reported: number;
    distribution: { key: string; label: string; count: number }[];
  } | null;
  trend: { month: string; counts: Record<SchemeStatusKey, number> }[];
}

export type AmountBasisKey = 'aa' | 'agreement';

export interface AmountCell {
  count: number;
  value_cr: number;
}

export interface AmountBracket {
  key: string;
  label: string;
  /** Crore, as text; null on the open end and on the "Amount not entered" bar. */
  min_cr: string | null;
  max_cr: string | null;
  missing: boolean;
  count: number;
  value_cr: number;
  count_pct: number;
  value_pct: number;
  status: Record<SchemeStatusKey, AmountCell>;
}

export interface AmountBracketDashboard {
  schemes: SchemeDashboardScheme[];
  districts: { id: number; name: string }[];
  scheme: SchemeDashboardScheme | null;
  district: number | null;
  basis: AmountBasisKey;
  bases: { key: AmountBasisKey; label: string }[];
  include_dropped: boolean;
  dropped_count: number;
  edges_cr: string[];
  statuses: { key: SchemeStatusKey; label: string }[];
  brackets: AmountBracket[];
  scheme_matrix: {
    id: number | null;
    label: string;
    total: number;
    value_cr: number;
    cells: Record<string, AmountCell>;
  }[];
  summary: {
    total: number;
    value_cr: number;
    with_amount: number;
    coverage_pct: number;
    large_threshold_cr: string;
    large_count: number;
    large_count_pct: number;
    large_value_cr: number;
    large_value_pct: number;
  };
}

export interface ReportProject {
  id: number;
  sl_no: number;
  district: string;
  constituency: string;
  subdivision: string;
  block: string;
  panchayat: string;
  ward_no?: string;
  location: string;
  facility_type?: string;
  gps_location: string;
  latitude: string;
  longitude: string;
  fund: string;
  project_group_name?: string;
  project_name: string;
  description?: string;
  project_letter_num?: string;
  project_letter_date?: string;
  aa_amount: string;
  aa_amount_comments?: string;
  revised_aa_amount?: string;
  aa_amount_revision_date?: string;
  revised_aa_comments?: string;
  nit_publish_date?: string;
  nit_publish_comment?: string;
  tec_completed?: string;
  tec_completed_comment?: string;
  financial_complete?: string;
  financial_complete_comment?: string;
  loa_issued?: string;
  loa_issued_file?: string;
  loa_issued_file_url?: string;
  loa_issued_note?: string;
  agency: string;
  agency_notes?: string;
  agreement_amount: string;
  agreement_amount_comments?: string;
  revised_amount?: string;
  agreement_date?: string;
  work_order_date?: string;
  start_date: string;
  duration_tentative?: string;
  duration_actual?: string;
  completion_date: string;
  actual_completion_date?: string;
  physical_pct: string;
  financial_pct: string;
  current_status: string;
  remarks: string;
  expected_completion: string;
  created_date?: string;
  updated_date?: string;
  region?: string;
  scheme?: string;
  status?: string;
  status_label?: string;
}

export interface DistrictSummaryRow {
  name: string;
  region: string;
  division: string;
  projects: number;
  completed: number;
  dropped: number;
  in_progress: number;
  tender: number;
  loa: number;
  others: number;
  not_started: number;
  land_issue: number;
  aa_cr: string;
}

export interface ImportIssue {
  id: number;
  source_sheet: string;
  source_row: number | null;
  column_name: string;
  raw_value: string;
  issue_type: string;
  severity: string;
  suggested_value: string;
  resolved_value: string;
  will_import: boolean;
}

export interface ImportIssueRow {
  source_sheet: string;
  source_row: number | null;
  will_import: boolean;
  issue_types: string[];
  district: string;
  block: string;
  location: string;
  project_name: string;
  fund: string;
  aa_amount: string;
  agency: string;
  agreement_amount: string;
  status: string;
}

export interface ImportColumnField {
  key: string;
  label: string;
  family?: string;
  group?: string;
  group_label?: string;
}

export interface ImportMappedColumn {
  map_key: string;
  header: string;
  index: number;
  suggested_key: string;
  confidence: string;
  reason: string;
  candidates: string[];
  needs_user: boolean;
  samples?: string[];
  sheets?: string[];
}

export interface ImportColumnMapping {
  needs_mapping: boolean;
  fields: ImportColumnField[];
  columns: ImportMappedColumn[];
  visible_columns: ImportMappedColumn[];
  suggested_map: Record<string, string>;
}

export interface IngestPreview {
  batch?: ImportBatch;
  issues?: ImportIssue[];
  issue_rows?: ImportIssueRow[];
  will_import?: number;
  will_skip?: number;
  message?: string;
  mapping?: ImportColumnMapping;
}

export interface ImportBatch {
  id: number;
  source_filename: string;
  as_on_date: string;
  status: string;
  row_count: number;
  warning_count: number;
  processed_count: number;
  created_count: number;
  updated_count: number;
  snapshot_count: number;
  skipped_count: number;
  error_message?: string;
  created_date?: string | null;
  imported_by?: string;
  column_map?: Record<string, string>;
  mapping_confirmed?: boolean;
  upload_url?: string;
}

export interface ActivityEvent {
  id: number;
  created_date: string | null;
  actor_id: number | null;
  actor_name: string;
  source: 'cell' | 'import' | 'undo';
  entity_type: string;
  entity_id: number;
  entity_label: string;
  field: string;
  field_label: string;
  old_value: string;
  new_value: string;
  meta: Record<string, unknown>;
  undone: boolean;
  can_undo: boolean;
}

export type TemplateScope = 'global' | 'all';
export type TemplateKind = 'all' | 'excel' | 'ppt';

export interface TemplateActivityParams {
  fy?: number;
  scope?: TemplateScope;
  kind?: TemplateKind;
}

export interface TemplateTypeTotals {
  total: number;
  edits: number;
  new: number;
}

export interface TemplateActivityMonth {
  label: string;
  year: number;
  month: number;
  excel: number;
  ppt: number;
  total: number;
  no_history: boolean;
  future: boolean;
  to_date: boolean;
}

export interface TemplateActivityRow {
  id: number;
  entity_type: string;
  type: 'Excel' | 'PPT';
  name: string;
  edits: number;
  new: number;
  created_on: string;
  last_updated: string;
  last_updated_by: string;
  status: 'Global' | 'Personal' | 'Deleted';
}

export interface TemplateActivityMember {
  id: number;
  name: string;
  excel_edits: number;
  ppt_edits: number;
  new: number;
  total: number;
  share_pct: number;
  last_active: string;
}

export interface TemplateActivityReport {
  fy: number;
  fy_label: string;
  fy_options: { value: number; label: string }[];
  scope: TemplateScope;
  kind: TemplateKind;
  tracking_since: string;
  totals: TemplateTypeTotals & { excel: TemplateTypeTotals; ppt: TemplateTypeTotals };
  touched: number;
  global_count: number;
  stale_count: number;
  months: TemplateActivityMonth[];
  templates: TemplateActivityRow[];
  members: TemplateActivityMember[];
}

export interface TemplateHistoryItem {
  id: number;
  action: string;
  label: string;
  detail: string;
  when: string;
  who: string;
  counted: boolean;
  same_session: boolean;
}

export interface ActivityFieldOption {
  key: string;
  label: string;
}

export interface ActivityActorOption {
  id: number;
  name: string;
}

export interface ActivityListParams {
  q?: string;
  source?: string;
  field?: string;
  actor_id?: number;
  from?: string;
  to?: string;
  project_id?: number;
  limit?: number;
  offset?: number;
}

export type ReportDownloadKind = 'excel' | 'ppt';

/** Report Downloads scope: Global reports, Personal ones (private presets, unsaved views), or both. */
export type DownloadScope = 'global' | 'personal' | 'all';

export interface ReportDownloadCards {
  total: number;
  excel: number;
  ppt: number;
  previous_total: number;
  /** Null when the previous period had no downloads. */
  change_pct: number | null;
  reports_downloaded: number;
  reports_total: number;
}

/** One point on the chart: a week, a month or a financial-year quarter. */
export interface ReportDownloadPeriod {
  /** First day of the period, ISO date. */
  start: string;
  /** Axis label, e.g. "W46", "Nov 2026" or "Q3 FY26–27". */
  label: string;
  excel: number;
  ppt: number;
}

export interface ReportDownloadWeek extends ReportDownloadPeriod {
  week_start: string;
  week: number;
}

export interface ReportDownloadReportRow {
  key: string;
  name: string;
  kind: ReportDownloadKind;
  downloads: number;
  users: number;
  last: string | null;
}

export interface ReportDownloadEntry {
  id: number;
  created_date: string;
  user_id: number | null;
  user_name: string;
  kind: ReportDownloadKind;
  report_key: string;
  report_name: string;
  file_name: string;
  filters_text: string;
  /** Global when the download happened; Personal otherwise. */
  is_global: boolean;
}

export interface ReportDownloadUserRow {
  user_id: number | null;
  name: string;
  downloads: number;
  excel: number;
  ppt: number;
  /** Distinct reports / presets this user downloaded. */
  reports: number;
  last: string | null;
}

export interface ReportDownloadStats {
  scope: DownloadScope;
  range: { from: string; to: string };
  cards: ReportDownloadCards;
  weekly: ReportDownloadWeek[];
  monthly: ReportDownloadPeriod[];
  /** Financial-year quarters (April to March). */
  quarterly: ReportDownloadPeriod[];
  reports: ReportDownloadReportRow[];
  users: ReportDownloadUserRow[];
  recent: { count: number; limit: number; offset: number; items: ReportDownloadEntry[] };
}

export interface ReportDownloadParams {
  from?: string;
  to?: string;
  /** 'global' (default), 'personal', or 'all' (both). */
  scope?: DownloadScope;
  report_key?: string;
  user_id?: number;
  limit?: number;
  offset?: number;
}

export interface ReportRun {
  id: number;
  code: string;
  as_on_date: string;
  row_count: number;
  download_url: string;
  created_date?: string;
}

export interface DashboardSummary {
  aa_amount_cr: number;
  physical_avg: number | null;
  financial_avg: number | null;
}

export interface ProjectListParams {
  id?: number | string;
  q?: string;
  district?: string;
  region?: string;
  scheme?: string;
  status?: string;
  scheme_id?: string;
  status_key?: string;
  physical_band?: string;
  reported?: string;
  amount_band?: string;
  exclude_dropped?: string;
  facility_type?: string;
  block?: string;
  major?: string;
  limit?: number;
  offset?: number;
  sort?: string;
  dir?: string;
  constituency?: string;
  location?: string;
  fund?: string;
  project_group_name?: string;
  project_name?: string;
  description?: string;
  project_letter_num?: string;
  filters?: string;
  aa_amount?: string;
  aa_amount_comments?: string;
  revised_aa_amount?: string;
  aa_amount_revision_date?: string;
  revised_aa_comments?: string;
  nit_publish_date?: string;
  nit_publish_comment?: string;
  tec_completed?: string;
  tec_completed_comment?: string;
  financial_complete?: string;
  financial_complete_comment?: string;
  loa_issued?: string;
  loa_issued_file?: string;
  loa_issued_note?: string;
  agency?: string;
  agency_notes?: string;
  agreement_amount?: string;
  agreement_amount_comments?: string;
  revised_amount?: string;
  agreement_date?: string;
  work_order_date?: string;
  start_date?: string;
  duration_tentative?: string;
  duration_actual?: string;
  completion_date?: string;
  actual_completion_date?: string;
  physical_pct?: string;
  financial_pct?: string;
  current_status?: string;
  remarks?: string;
  expected_completion?: string;
}

export interface ReportColumn {
  key: string;
  label: string;
  /** Column-picker section id; sent with presentation glance columns. */
  group?: string;
}

export interface ReportSheet {
  code: string;
  name: string;
  sanctioned: number;
  completed: number;
  progress: number;
  has_cost?: boolean;
  kind?: string;
  row_count?: number;
}

export interface ReportPreviewRow {
  id: number;
  sheet_code: string;
  sheet_name: string;
  sl_no: number;
  name?: string;
  district?: string;
  remarks?: string;
  [key: string]: string | number | undefined;
}

export interface AbstractLegendItem {
  column: string;
  description: string;
}

export interface AbstractStatusMap {
  bucket: string;
  key: string;
  statuses: string;
}

export interface ReportPreview {
  code: string;
  name: string;
  how: string;
  significance: string;
  sheet_axis?: 'class' | 'district' | 'abstract';
  sheet_by?: string;
  sheet_by_label?: string;
  columns: ReportColumn[];
  count_columns?: ReportColumn[];
  nested_columns?: ReportColumn[];
  legend?: AbstractLegendItem[];
  status_map?: AbstractStatusMap[];
  grouping?: string;
  cost_rule?: string;
  as_on_rule?: string;
  sheets: ReportSheet[];
  rows: ReportPreviewRow[];
  total: number;
  split_by_district?: boolean;
  districts?: string[];
}

export interface InteractiveMeta {
  sheet_by: ReportColumn[];
  columns: ReportColumn[];
  defaults: {
    sheet_by: string;
    columns: string[];
    order_by?: string;
    order_dir?: 'asc' | 'desc';
  };
  order_by?: ReportColumn[];
  filter_ops?: {
    number: [string, string][];
    date: [string, string][];
    text?: [string, string][];
  };
  max_sheets?: number;
}

export type SetupRuleJoin = 'and' | 'or';

/**
 * A field rule. With several conditions, `conditions` holds all of them (joined by
 * `join`) and the top-level op/value mirror the first one for older readers.
 */
export interface SetupRangeRule {
  op: string;
  value: string;
  /** Upper bound when op is "between" / "not_between". */
  value_to?: string;
  join?: SetupRuleJoin;
  conditions?: SetupRangeRule[];
}

export interface SetupTextRule {
  op: string;
  value: string;
  join?: SetupRuleJoin;
  conditions?: SetupTextRule[];
}

export interface SetupKeyword {
  value: string;
  /** Column key to search in; empty searches every column. */
  field?: string;
  mode?: 'all' | 'any';
}

export interface SetupFilters {
  text?: Record<string, string[]>;
  number?: Record<string, SetupRangeRule>;
  date?: Record<string, SetupRangeRule>;
  text_match?: Record<string, SetupTextRule>;
  keyword?: SetupKeyword | null;
}

export interface SetupFacetValue {
  value: string;
  label: string;
  count: number;
}

export interface SetupFacet {
  key: string;
  label: string;
  group: string;
  type: 'text' | 'number' | 'date' | 'match';
  values?: SetupFacetValue[];
  selected?: string[];
  match?: SetupTextRule;
  op?: string;
  value?: string;
  value_to?: string;
}

export interface InteractiveSetup {
  sheet_by: string;
  row_count: number;
  sheet_count: number;
  max_sheets: number;
  too_many: boolean;
  message: string;
  split_by_district: boolean;
  facets: SetupFacet[];
  ops: [string, string][];
  text_ops?: [string, string][];
  keyword?: SetupKeyword;
}

export interface InteractiveQuery {
  as_on_date?: string;
  /** Saved report this view was opened from; only used to name the download in the statistics. */
  preset_id?: number;
  sheet_by: string;
  columns: string[];
  sheet?: string;
  filters?: Record<string, string>;
  setup_filters?: SetupFilters;
  register_view?: Record<string, string | undefined>;
  sort?: string;
  dir?: string;
  include_district_summary?: boolean;
  /** Download only: heading on every sheet / PDF page. */
  title?: string;
  /** Download only: PDF, grouped Excel (default) or every row on one Excel sheet. */
  file?: 'xlsx' | 'xlsx_single' | 'pdf';
}

export interface InteractivePresetPayload {
  title: string;
  description?: string;
  sheet_by: string;
  columns: string[];
  setup_filters?: SetupFilters;
}

export interface InteractivePresetFilterItem {
  key: string;
  label: string;
  type: 'text' | 'number' | 'date' | 'match' | 'keyword';
  values?: string[];
  op?: string;
  op_label?: string;
  value?: string;
  value_to?: string;
  summary: string;
}

/** Ownership flags the backend adds to every saved Excel / PPT report. */
export interface PresetSharing {
  is_global: boolean;
  owner_id: number | null;
  is_mine: boolean;
  can_manage: boolean;
  /** Mine, or I already have a copy with the same settings. */
  in_my_reports: boolean;
}

export interface PresetList<T> {
  items: T[];
  is_admin: boolean;
}

export interface InteractivePreset extends InteractivePresetPayload, PresetSharing {
  id: number;
  sheet_by_label: string;
  column_count: number;
  filter_count: number;
  column_items?: ReportColumn[];
  filter_items?: InteractivePresetFilterItem[];
  created_by: string;
  created_date: string;
  updated_date: string;
}

export interface PresentationTemplate {
  key: string;
  name: string;
  description: string;
  blocks?: string[];
}

export interface PresentationDesignTemplate {
  key: string;
  name: string;
  description: string;
  theme: PresentationTheme;
  /** Defaults applied when the design is chosen; absent on designs using the standard ones. */
  rows_limit?: number;
  min_rows?: number;
  logo_height_in?: number;
  default_columns?: string[];
  kpi_left?: string[];
  kpi_right?: string[];
}

export interface PresentationTheme {
  title_color?: string;
  text_color?: string;
  accent_color?: string;
  table_header_color?: string;
  table_header_text_color?: string;
  title_font_size?: number;
  body_font_size?: number;
  cover_title_size?: number;
  as_on_font_size?: number;
}

export interface PresentationCoverLayout {
  key: string;
  name: string;
  description: string;
}

export interface PresentationSlideLayout {
  key: string;
  name: string;
  slots: number;
  description: string;
}

export interface PresentationContentSource {
  key: string;
  name: string;
  description: string;
}

export interface PresentationInteractivePresetRef {
  id: number;
  title: string;
  sheet_by_label?: string;
  column_count?: number;
  filter_count?: number;
}

export interface PresentationMeta {
  templates: PresentationTemplate[];
  design_templates?: PresentationDesignTemplate[];
  cover_layouts?: PresentationCoverLayout[];
  slide_layouts?: PresentationSlideLayout[];
  content_sources?: PresentationContentSource[];
  interactive_presets?: PresentationInteractivePresetRef[];
  default_logo?: {
    logo_data_url?: string;
    logo_name?: string;
    logo_set?: boolean;
  };
  defaults: { template: string; title: string; settings?: PresentationSettings };
  limits?: {
    max_flagship_projects?: number;
    max_table_rows?: number;
    min_table_rows?: number;
    max_slides?: number;
    max_logo_bytes?: number;
    max_photos_per_slide?: number;
    max_selected_photos?: number;
    min_logo_height_in?: number;
    max_logo_height_in?: number;
  };
  glance_columns?: ReportColumn[];
  kpi_fields?: { key: string; label: string; kind: string }[];
  block_options?: Record<string, { key: string; label: string; required?: boolean }[]>;
  /** Full column catalog, used by the keyword "Search in" picker. */
  columns?: ReportColumn[];
  filter_ops?: {
    number: [string, string][];
    date: [string, string][];
    text?: [string, string][];
  };
}

export interface PresentationSlideSource {
  type: string;
  preset_id?: number | null;
  columns?: string[];
  label?: string;
}

export interface PresentationSlideSpec {
  id: string;
  enabled?: boolean;
  title: string;
  layout: string;
  rows_limit?: number;
  sources?: PresentationSlideSource[];
  kpi_left?: string[];
  kpi_right?: string[];
  link_label?: string;
  link_slide_id?: string;
  logo_data_url?: string;
  logo_name?: string;
  photo_mode?: 'selected' | 'from_filters';
  photo_ids?: number[];
  photos_per_slide?: number;
  max_photos?: number;
  photo_filters?: { q?: string; date_from?: string; date_to?: string };
}

export interface PresentationPhoto {
  id: number;
  url: string;
  caption?: string;
  original_name?: string;
  project_id: number;
  project_name: string;
  district?: string;
  report_date?: string;
  physical_pct?: string;
}

export interface PresentationSettings {
  title?: string;
  subtitle?: string;
  design_template?: string;
  cover_layout?: string;
  logo_data_url?: string;
  logo_name?: string;
  logo_set?: boolean;
  logo_height_in?: number;
  slide_count?: number;
  max_projects?: number;
  theme?: PresentationTheme;
  default_columns?: string[];
  slides?: PresentationSlideSpec[];
  // legacy
  include_cover?: boolean;
  include_thank_you?: boolean;
  include_summary?: boolean;
  include_project_kpi?: boolean;
  rows_limit?: number;
  max_slides?: number;
  glance_columns?: string[];
  kpi_left?: string[];
  kpi_right?: string[];
}

export interface PresentationSetup {
  row_count: number;
  max_sheets?: number;
  facets: SetupFacet[];
  ops: [string, string][];
  text_ops?: [string, string][];
}

export interface PresentationSlide {
  type: 'cover' | 'table' | 'kpi' | 'two_column' | 'section' | 'photos' | 'project_photos';
  layout?: string;
  variant?: string;
  title?: string;
  subtitle?: string;
  headers?: string[];
  rows?: string[][];
  /** Measured table layout (inches / pt), shared with the downloaded PowerPoint. */
  col_widths?: number[];
  font_size?: number;
  /** [row, column] cells holding continuation identifiers rather than cell content. */
  identifier_cells?: [number, number][];
  /** Source row and piece shown on each table row ("(contd.)" rows have piece > 0). */
  row_refs?: { index: number; piece: number; pieces: number }[];
  caption?: string;
  note?: string;
  images?: PresentationPhoto[];
  photo?: PresentationPhoto | null;
  /** Inauguration photos design: a project's two photos, and its one table row under them. */
  photos?: PresentationPhoto[];
  row?: string[];
  left?: [string, string][] | { label?: string; headers?: string[]; rows?: string[][] };
  right?: [string, string][] | { label?: string; headers?: string[]; rows?: string[][] };
  has_logo?: boolean;
  logo_data_url?: string;
  link_label?: string;
  link_slide_index?: number | null;
}

export interface PresentationPreview {
  template: string;
  template_name: string;
  title: string;
  as_on_date: string;
  row_count: number;
  slides: PresentationSlide[];
  too_many: boolean;
  message: string;
  setup_filters?: SetupFilters;
  settings?: PresentationSettings;
  has_logo?: boolean;
  how?: string;
}

export interface PresentationQuery {
  as_on_date?: string;
  /** Saved report this deck was opened from; only used to name the download in the statistics. */
  preset_id?: number;
  template: string;
  title?: string;
  setup_filters?: SetupFilters;
  settings?: PresentationSettings;
  /** 'blocks' = one slide per block of the filtered projects; omitted = full deck. */
  export_mode?: 'blocks';
}

export interface PresentationPresetPayload {
  title: string;
  description?: string;
  template: string;
  deck_title?: string;
  setup_filters?: SetupFilters;
  settings?: PresentationSettings;
}

export interface PresentationPreset extends PresentationPresetPayload, PresetSharing {
  id: number;
  template_name: string;
  filter_count: number;
  filter_items?: InteractivePresetFilterItem[];
  created_by: string;
  created_date: string;
  updated_date: string;
}

export interface CleanupColumn {
  key: string;
  label: string;
  can_merge: boolean;
  master: boolean;
}

export interface CleanupValue {
  value: string;
  label: string;
  count: number;
  pct: number;
  alias: boolean;
  aliases: string[];
  blank: boolean;
}

export interface CleanupProfile {
  column: CleanupColumn;
  total: number;
  filled: number;
  blanks: number;
  unique: number;
  alias_groups: number;
  alias_values: number;
  values: CleanupValue[];
}

export interface ReportColumnLayoutColumn {
  key: string;
  label: string;
  pinned?: boolean;
  visible?: boolean;
}

export interface ReportColumnLayout {
  code: string;
  name: string;
  group: string;
  column_keys: string[];
  hidden_keys?: string[];
  columns: ReportColumnLayoutColumn[];
  can_edit?: boolean;
  /** Where the layout comes from: the login's own, the shared default, or the built-in order. */
  source?: 'personal' | 'global' | 'built-in';
  /** Set when an Admin/Super User is looking at another login's layout. */
  read_only?: boolean;
  user_id?: number;
}

/** Project View preferences a login can save with "Save My View". */
export interface ProjectViewPrefs {
  filters: Record<string, string>;
  sort: string;
  dir: 'asc' | 'desc';
  district: string;
  /** Column widths in px, by column key. Absent when none were resized. */
  widths?: Record<string, number>;
  /** Wrap the text of every column. */
  wrap_all?: boolean;
  /** Columns whose text wraps (unused when `wrap_all` is on). */
  wrap_cols?: string[];
}

/** A login and the personal layouts it has saved (Admin/Super User view). */
export interface ColumnLayoutUser {
  user_id: number;
  username: string;
  email: string;
  full_name: string;
  role: string;
  layouts: { code: string; updated_date: string }[];
}

export interface AgencyType {
  id: number;
  name: string;
  code: string;
  sort_order: number;
  is_active: boolean;
  agencies: number;
  seeded?: boolean;
}

export interface ConsultantType {
  id: number;
  name: string;
  is_active: boolean;
  consultants: number;
  seeded?: boolean;
}

export interface EventType {
  id: number;
  name: string;
  is_active: boolean;
  events: number;
  seeded?: boolean;
}

export interface WorkType {
  id: number;
  name: string;
  is_active: boolean;
  progress_rows: number;
}

export interface FactType {
  id: number;
  name: string;
  is_active: boolean;
  facts: number;
  seeded?: boolean;
}

export interface UnitMaster {
  id: number;
  name: string;
  is_active: boolean;
  facts: number;
  seeded?: boolean;
}

export interface IssueCategory {
  id: number;
  name: string;
  is_active: boolean;
  issues: number;
  seeded?: boolean;
}

@Injectable({ providedIn: 'root' })
export class ReportsApiService {
  private readonly http = inject(HttpClient);
  private readonly apiUrl = `${API_ORIGIN}/api/app/report-gen`;

  private params(values: object) {
    const cleaned: Record<string, string> = {};
    for (const [key, value] of Object.entries(values)) {
      if (value === undefined || value === null) {
        continue;
      }
      cleaned[key] = String(value);
    }
    return cleaned;
  }

  definitions() {
    return this.http.get<{ master: string; reports: ReportDefinition[] }>(
      `${this.apiUrl}/definitions/`,
      { withCredentials: true },
    );
  }

  stats() {
    return this.http.get<ReportStats>(`${this.apiUrl}/stats/`, { withCredentials: true });
  }

  schemeDashboard(query: { scheme?: number | null; district?: number | null }) {
    return this.http.get<SchemeDashboard>(`${this.apiUrl}/scheme-dashboard/`, {
      params: this.params(query),
      withCredentials: true,
    });
  }

  amountBrackets(query: {
    basis?: AmountBasisKey;
    scheme?: number | null;
    district?: number | null;
    include_dropped?: boolean;
  }) {
    return this.http.get<AmountBracketDashboard>(`${this.apiUrl}/amount-brackets/`, {
      params: this.params({ ...query, include_dropped: query.include_dropped ? 1 : null }),
      withCredentials: true,
    });
  }

<<<<<<< Updated upstream
  // TODO(extension-analytics): Not called while the Extension Analytics page is hidden.
=======
>>>>>>> Stashed changes
  extensionAnalytics(query: { district?: number | null }) {
    return this.http.get<ExtensionAnalytics>(`${this.apiUrl}/extension-analytics/`, {
      params: this.params(query),
      withCredentials: true,
    });
  }

  seed() {
    return this.http.post<{ message: string; districts: number; schemes: number }>(
      `${this.apiUrl}/seed/`,
      {},
      { withCredentials: true },
    );
  }

  districtSummary() {
    return this.http.get<{
      districts: DistrictSummaryRow[];
      unassigned: DistrictSummaryRow | null;
      total_projects: number;
    }>(`${this.apiUrl}/districts/`, { withCredentials: true });
  }

  projectMaster(query: ProjectListParams = {}) {
    return this.http.get<{
      count: number;
      limit: number;
      offset: number;
      districts: { name: string; count: number }[];
      dashboard_filters?: { param: string; label: string }[];
      dashboard_summary?: DashboardSummary | null;
      projects: ReportProject[];
    }>(`${this.apiUrl}/project-master/`, {
      params: this.params(query),
      withCredentials: true,
    });
  }

  projectMasterExport(file: 'xlsx' | 'xlsx_single' | 'pdf', query: ProjectListParams = {}) {
    return this.http.get(`${this.apiUrl}/project-master/export/`, {
      params: this.params({ ...query, file }),
      responseType: 'blob',
      withCredentials: true,
    });
  }

  projectMasterFacet(facet: string, query: ProjectListParams = {}) {
    return this.http.get<{ facet: string; values: string[] }>(
      `${this.apiUrl}/project-master/`,
      { params: this.params({ ...query, facet }), withCredentials: true },
    );
  }

  createProjectMaster(payload: Record<string, string>) {
    return this.http.post<{ project: ReportProject }>(
      `${this.apiUrl}/project-master/create/`,
      payload,
      { withCredentials: true },
    );
  }

  updateProjectMaster(id: number, payload: Record<string, string>) {
    return this.http.post<{ project: ReportProject }>(
      `${this.apiUrl}/project-master/${id}/`,
      payload,
      { withCredentials: true },
    );
  }

  deleteProjectMaster(id: number, reason: string) {
    return this.http.post<{ message: string; id: number }>(
      `${this.apiUrl}/project-master/${id}/delete/`,
      { confirm: 'DELETE', reason },
      { withCredentials: true },
    );
  }

  ingestBatches() {
    return this.http.get<{ count: number; batches: ImportBatch[] }>(`${this.apiUrl}/ingest/`, {
      withCredentials: true,
    });
  }

  ingestBatch(id: number) {
    return this.http.get<IngestPreview>(`${this.apiUrl}/ingest/${id}/`, {
      withCredentials: true,
    });
  }

  remapBatch(id: number, columnMap: Record<string, string>) {
    return this.http.post<IngestPreview>(
      `${this.apiUrl}/ingest/${id}/map/`,
      { column_map: columnMap },
      { withCredentials: true },
    );
  }

  upload(file: File, asOnDate: string) {
    const body = new FormData();
    body.append('file', file);
    body.append('as_on_date', asOnDate);
    return this.http.post<IngestPreview>(`${this.apiUrl}/ingest/`, body, {
      withCredentials: true,
      // Large All-Projects workbooks can take minutes to parse + warn after a clear.
      timeout: 600_000,
    });
  }

  downloadImportTemplate() {
    return this.http.get(`${this.apiUrl}/ingest/template/`, {
      responseType: 'blob',
      withCredentials: true,
    });
  }

  downloadFullDataExport(layout: 'total' | 'district' = 'total') {
    return this.http.get(`${this.apiUrl}/ingest/export/`, {
      params: layout === 'district' ? { layout } : {},
      responseType: 'blob',
      withCredentials: true,
    });
  }

  downloadBatchUpload(batchId: number) {
    return this.http.get(`${this.apiUrl}/ingest/${batchId}/file/`, {
      responseType: 'blob',
      withCredentials: true,
    });
  }

  apply(batchId: number) {
    return this.http.post<{
      message: string;
      done: boolean;
      batch: ImportBatch;
      created: number;
      updated: number;
      snapshots: number;
      skipped: number;
      processed: number;
      row_count: number;
    }>(`${this.apiUrl}/ingest/${batchId}/apply/`, {}, { withCredentials: true });
  }

  clearRegister(password: string) {
    return this.http.post<{
      message: string;
      projects: number;
      contracts: number;
      snapshots: number;
      batches: number;
      runs: number;
      events: number;
      unused_masters?: Record<string, number>;
    }>(`${this.apiUrl}/ingest/clear/`, { password }, { withCredentials: true });
  }

  cleanupColumns() {
    return this.http.get<{ columns: CleanupColumn[] }>(`${this.apiUrl}/cleanup/`, {
      withCredentials: true,
    });
  }

  cleanupProfile(column: string) {
    return this.http.get<CleanupProfile>(`${this.apiUrl}/cleanup/`, {
      params: this.params({ column }),
      withCredentials: true,
    });
  }

  cleanupMerge(column: string, fromValue: string, toValue: string) {
    return this.http.post<{
      message: string;
      updated: number;
      column: CleanupColumn;
      from: string;
      to: string;
    }>(
      `${this.apiUrl}/cleanup/merge/`,
      { column, from_value: fromValue, to_value: toValue },
      { withCredentials: true },
    );
  }

  activity(query: ActivityListParams = {}) {
    return this.http.get<{
      count: number;
      limit: number;
      offset: number;
      events: ActivityEvent[];
      fields: ActivityFieldOption[];
      actors: ActivityActorOption[];
    }>(`${this.apiUrl}/activity/`, {
      params: this.params(query),
      withCredentials: true,
    });
  }

  templateActivity(query: TemplateActivityParams = {}) {
    return this.http.get<TemplateActivityReport>(`${this.apiUrl}/template-activity/`, {
      params: this.params(query),
      withCredentials: true,
    });
  }

  reportDownloadStats(query: ReportDownloadParams = {}) {
    return this.http.get<ReportDownloadStats>(`${this.apiUrl}/report-downloads/stats/`, {
      params: this.params(query),
      withCredentials: true,
    });
  }

  templateActivityHistory(entityType: string, entityId: number, scope: TemplateScope) {
    return this.http.get<{ items: TemplateHistoryItem[] }>(
      `${this.apiUrl}/template-activity/${entityType}/${entityId}/history/`,
      { params: { scope }, withCredentials: true },
    );
  }

  exportReportDownloadStats(query: ReportDownloadParams = {}) {
    return this.http.get(`${this.apiUrl}/report-downloads/export/`, {
      params: this.params(query),
      responseType: 'blob',
      withCredentials: true,
    });
  }

  undoActivity(eventId: number) {
    return this.http.post<{ message: string; event: ActivityEvent }>(
      `${this.apiUrl}/activity/${eventId}/undo/`,
      {},
      { withCredentials: true },
    );
  }

  generate(code: string, asOnDate: string) {
    return this.http.post<{ message: string; run: ReportRun }>(
      `${this.apiUrl}/generate/`,
      { code, as_on_date: asOnDate },
      { withCredentials: true },
    );
  }

  preview(code: string, asOnDate?: string) {
    return this.http.get<ReportPreview>(`${this.apiUrl}/preview/${code}/`, {
      params: this.params({ as_on_date: asOnDate }),
      withCredentials: true,
    });
  }

  runs() {
    return this.http.get<{ runs: ReportRun[] }>(`${this.apiUrl}/runs/`, { withCredentials: true });
  }

  download(run: ReportRun) {
    return this.http.get(`${API_ORIGIN}${run.download_url}`, {
      responseType: 'blob',
      withCredentials: true,
    });
  }

  exportFilteredPreview(
    code: string,
    payload: {
      as_on_date?: string;
      sheet?: string;
      filters?: Record<string, string>;
      sort?: string;
      dir?: string;
      include_leaf?: boolean;
    },
  ) {
    return this.http.post(`${this.apiUrl}/preview/${code}/export/`, payload, {
      responseType: 'blob',
      withCredentials: true,
    });
  }

  interactiveMeta() {
    return this.http.get<InteractiveMeta>(`${this.apiUrl}/interactive/`, {
      withCredentials: true,
    });
  }

  interactiveSetup(payload: {
    as_on_date?: string;
    sheet_by: string;
    setup_filters?: SetupFilters;
    register_view?: Record<string, string | undefined>;
  }) {
    return this.http.post<InteractiveSetup>(`${this.apiUrl}/interactive/setup/`, payload, {
      withCredentials: true,
    });
  }

  interactivePreview(payload: InteractiveQuery) {
    return this.http.post<ReportPreview>(`${this.apiUrl}/interactive/preview/`, payload, {
      withCredentials: true,
    });
  }

  interactiveExport(payload: InteractiveQuery) {
    return this.http.post(`${this.apiUrl}/interactive/export/`, payload, {
      responseType: 'blob',
      withCredentials: true,
    });
  }

  interactivePresets() {
    return this.http.get<PresetList<InteractivePreset>>(`${this.apiUrl}/interactive/presets/`, {
      withCredentials: true,
    });
  }

  shareInteractivePreset(id: number, isGlobal: boolean) {
    return this.http.post<{ item: InteractivePreset }>(
      `${this.apiUrl}/interactive/presets/${id}/share/`,
      { is_global: isGlobal },
      { withCredentials: true },
    );
  }

  copyInteractivePreset(id: number) {
    return this.http.post<{ item: InteractivePreset }>(
      `${this.apiUrl}/interactive/presets/${id}/copy/`,
      {},
      { withCredentials: true },
    );
  }

  saveInteractivePreset(payload: InteractivePresetPayload) {
    return this.http.post<{ item: InteractivePreset }>(
      `${this.apiUrl}/interactive/presets/`,
      payload,
      { withCredentials: true },
    );
  }

  updateInteractivePreset(id: number, payload: InteractivePresetPayload) {
    return this.http.post<{ item: InteractivePreset }>(
      `${this.apiUrl}/interactive/presets/${id}/`,
      payload,
      { withCredentials: true },
    );
  }

  deleteInteractivePreset(id: number) {
    return this.http.post<{ message: string; id: number }>(
      `${this.apiUrl}/interactive/presets/${id}/delete/`,
      {},
      { withCredentials: true },
    );
  }

  presentationsMeta() {
    return this.http.get<PresentationMeta>(`${this.apiUrl}/presentations/`, {
      withCredentials: true,
    });
  }

  presentationsSetup(payload: { as_on_date?: string; setup_filters?: SetupFilters }) {
    return this.http.post<PresentationSetup>(`${this.apiUrl}/presentations/setup/`, payload, {
      withCredentials: true,
    });
  }

  presentationsPhotos(payload: {
    as_on_date?: string;
    setup_filters?: SetupFilters;
    photo_filters?: { q?: string; date_from?: string; date_to?: string };
    limit?: number;
  }) {
    return this.http.post<{ items: PresentationPhoto[]; count: number; project_count: number }>(
      `${this.apiUrl}/presentations/photos/`,
      payload,
      { withCredentials: true },
    );
  }

  presentationsPreview(payload: PresentationQuery) {
    return this.http.post<PresentationPreview>(`${this.apiUrl}/presentations/preview/`, payload, {
      withCredentials: true,
    });
  }

  presentationsExport(payload: PresentationQuery) {
    return this.http.post(`${this.apiUrl}/presentations/export/`, payload, {
      responseType: 'blob',
      withCredentials: true,
    });
  }

  presentationPresets() {
    return this.http.get<PresetList<PresentationPreset>>(`${this.apiUrl}/presentations/presets/`, {
      withCredentials: true,
    });
  }

  sharePresentationPreset(id: number, isGlobal: boolean) {
    return this.http.post<{ item: PresentationPreset }>(
      `${this.apiUrl}/presentations/presets/${id}/share/`,
      { is_global: isGlobal },
      { withCredentials: true },
    );
  }

  copyPresentationPreset(id: number) {
    return this.http.post<{ item: PresentationPreset }>(
      `${this.apiUrl}/presentations/presets/${id}/copy/`,
      {},
      { withCredentials: true },
    );
  }

  savePresentationPreset(payload: PresentationPresetPayload) {
    return this.http.post<{ item: PresentationPreset }>(
      `${this.apiUrl}/presentations/presets/`,
      payload,
      { withCredentials: true },
    );
  }

  updatePresentationPreset(id: number, payload: PresentationPresetPayload) {
    return this.http.post<{ item: PresentationPreset }>(
      `${this.apiUrl}/presentations/presets/${id}/`,
      payload,
      { withCredentials: true },
    );
  }

  deletePresentationPreset(id: number) {
    return this.http.post<{ message: string; id: number }>(
      `${this.apiUrl}/presentations/presets/${id}/delete/`,
      {},
      { withCredentials: true },
    );
  }

  columnLayouts() {
    return this.http.get<{ items: ReportColumnLayout[]; can_edit: boolean }>(
      `${this.apiUrl}/column-layouts/`,
      { withCredentials: true },
    );
  }

  projectView() {
    return this.http.get<{ view: ProjectViewPrefs | null }>(`${this.apiUrl}/project-view/`, {
      withCredentials: true,
    });
  }

  saveProjectView(view: ProjectViewPrefs) {
    return this.http.post<{ view: ProjectViewPrefs | null }>(`${this.apiUrl}/project-view/`, view, {
      withCredentials: true,
    });
  }

  resetProjectView() {
    return this.http.post<{ view: null }>(
      `${this.apiUrl}/project-view/reset/`,
      {},
      { withCredentials: true },
    );
  }

  columnLayoutUsers() {
    return this.http.get<{ items: ColumnLayoutUser[] }>(`${this.apiUrl}/column-layouts/users/`, {
      withCredentials: true,
    });
  }

  /** Admin/Super User: another login's layout, read-only. */
  columnLayoutForUser(code: string, userId: number) {
    return this.http.get<ReportColumnLayout>(
      `${this.apiUrl}/column-layouts/${code}/?user_id=${userId}`,
      { withCredentials: true },
    );
  }

  /** Admin/Super User: delete one login's personal layout so it falls back to the default. */
  resetColumnLayout(code: string, userId: number) {
    return this.http.post<{ code: string; user_id: number; deleted: number }>(
      `${this.apiUrl}/column-layouts/${code}/reset/`,
      { user_id: userId },
      { withCredentials: true },
    );
  }

  saveColumnLayout(code: string, columnKeys: string[], hiddenKeys: string[] = []) {
    return this.http.post<ReportColumnLayout>(
      `${this.apiUrl}/column-layouts/${code}/`,
      { column_keys: columnKeys, hidden_keys: hiddenKeys },
      { withCredentials: true },
    );
  }

  softwareSettings() {
    return this.http.get<SoftwareSettings>(`${this.apiUrl}/software-settings/`, {
      withCredentials: true,
    });
  }

  saveSoftwareSettings(payload: {
    tender_agency_statuses?: string[];
    max_image_mb?: number;
    max_pdf_mb?: number;
    presentation_logo_data_url?: string;
    presentation_logo_name?: string;
    clear_presentation_logo?: boolean;
    amount_bracket_edges?: string[];
  }) {
    return this.http.post<SoftwareSettings>(`${this.apiUrl}/software-settings/`, payload, {
      withCredentials: true,
    });
  }

  agencyTypes() {
    return this.http.get<{ items: AgencyType[]; can_edit: boolean }>(
      `${this.apiUrl}/agency-types/`,
      {
        withCredentials: true,
      },
    );
  }

  saveAgencyType(payload: { name: string; code?: string; is_active?: boolean }) {
    return this.http.post<{ item: AgencyType }>(`${this.apiUrl}/agency-types/`, payload, {
      withCredentials: true,
    });
  }

  updateAgencyType(
    id: number,
    payload: { name: string; code?: string; is_active?: boolean; sort_order?: number },
  ) {
    return this.http.post<{ item: AgencyType }>(`${this.apiUrl}/agency-types/${id}/`, payload, {
      withCredentials: true,
    });
  }

  deleteAgencyType(id: number) {
    return this.http.post<{ message: string; id: number }>(
      `${this.apiUrl}/agency-types/${id}/delete/`,
      {},
      { withCredentials: true },
    );
  }

  consultantTypes() {
    return this.http.get<{ items: ConsultantType[]; can_edit: boolean }>(
      `${this.apiUrl}/consultant-types/`,
      { withCredentials: true },
    );
  }

  saveConsultantType(payload: { name: string; is_active?: boolean }) {
    return this.http.post<{ item: ConsultantType }>(`${this.apiUrl}/consultant-types/`, payload, {
      withCredentials: true,
    });
  }

  updateConsultantType(id: number, payload: { name: string; is_active?: boolean }) {
    return this.http.post<{ item: ConsultantType }>(
      `${this.apiUrl}/consultant-types/${id}/`,
      payload,
      {
        withCredentials: true,
      },
    );
  }

  deleteConsultantType(id: number) {
    return this.http.post<{ message: string; id: number }>(
      `${this.apiUrl}/consultant-types/${id}/delete/`,
      {},
      { withCredentials: true },
    );
  }

  eventTypes() {
    return this.http.get<{ items: EventType[]; can_edit: boolean }>(
      `${this.apiUrl}/event-types/`,
      { withCredentials: true },
    );
  }

  saveEventType(payload: { name: string; is_active?: boolean }) {
    return this.http.post<{ item: EventType }>(`${this.apiUrl}/event-types/`, payload, {
      withCredentials: true,
    });
  }

  updateEventType(id: number, payload: { name: string; is_active?: boolean }) {
    return this.http.post<{ item: EventType }>(`${this.apiUrl}/event-types/${id}/`, payload, {
      withCredentials: true,
    });
  }

  deleteEventType(id: number) {
    return this.http.post<{ message: string; id: number }>(
      `${this.apiUrl}/event-types/${id}/delete/`,
      {},
      { withCredentials: true },
    );
  }

  workTypes() {
    return this.http.get<{ items: WorkType[]; can_edit: boolean }>(`${this.apiUrl}/work-types/`, {
      withCredentials: true,
    });
  }

  saveWorkType(payload: { name: string; is_active?: boolean }) {
    return this.http.post<{ item: WorkType }>(`${this.apiUrl}/work-types/`, payload, {
      withCredentials: true,
    });
  }

  updateWorkType(id: number, payload: { name: string; is_active?: boolean }) {
    return this.http.post<{ item: WorkType }>(`${this.apiUrl}/work-types/${id}/`, payload, {
      withCredentials: true,
    });
  }

  deleteWorkType(id: number) {
    return this.http.post<{ message: string; id: number }>(
      `${this.apiUrl}/work-types/${id}/delete/`,
      {},
      { withCredentials: true },
    );
  }

  factTypes() {
    return this.http.get<{ items: FactType[]; can_edit: boolean }>(
      `${this.apiUrl}/fact-types/`,
      { withCredentials: true },
    );
  }

  saveFactType(payload: { name: string; is_active?: boolean }) {
    return this.http.post<{ item: FactType }>(`${this.apiUrl}/fact-types/`, payload, {
      withCredentials: true,
    });
  }

  updateFactType(id: number, payload: { name: string; is_active?: boolean }) {
    return this.http.post<{ item: FactType }>(`${this.apiUrl}/fact-types/${id}/`, payload, {
      withCredentials: true,
    });
  }

  deleteFactType(id: number) {
    return this.http.post<{ message: string; id: number }>(
      `${this.apiUrl}/fact-types/${id}/delete/`,
      {},
      { withCredentials: true },
    );
  }

  units() {
    return this.http.get<{ items: UnitMaster[]; can_edit: boolean }>(`${this.apiUrl}/units/`, {
      withCredentials: true,
    });
  }

  saveUnit(payload: { name: string; is_active?: boolean }) {
    return this.http.post<{ item: UnitMaster }>(`${this.apiUrl}/units/`, payload, {
      withCredentials: true,
    });
  }

  updateUnit(id: number, payload: { name: string; is_active?: boolean }) {
    return this.http.post<{ item: UnitMaster }>(`${this.apiUrl}/units/${id}/`, payload, {
      withCredentials: true,
    });
  }

  deleteUnit(id: number) {
    return this.http.post<{ message: string; id: number }>(
      `${this.apiUrl}/units/${id}/delete/`,
      {},
      { withCredentials: true },
    );
  }

  issueCategories() {
    return this.http.get<{ items: IssueCategory[]; can_edit: boolean }>(
      `${this.apiUrl}/issue-categories/`,
      { withCredentials: true },
    );
  }

  saveIssueCategory(payload: { name: string; is_active?: boolean }) {
    return this.http.post<{ item: IssueCategory }>(
      `${this.apiUrl}/issue-categories/`,
      payload,
      { withCredentials: true },
    );
  }

  updateIssueCategory(id: number, payload: { name: string; is_active?: boolean }) {
    return this.http.post<{ item: IssueCategory }>(
      `${this.apiUrl}/issue-categories/${id}/`,
      payload,
      { withCredentials: true },
    );
  }

  deleteIssueCategory(id: number) {
    return this.http.post<{ message: string; id: number }>(
      `${this.apiUrl}/issue-categories/${id}/delete/`,
      {},
      { withCredentials: true },
    );
  }

  tenderAgencyPicker(includeId?: number | null) {
    const params = includeId ? `?include_id=${includeId}` : '';
    return this.http.get<{ items: TenderAgencyOption[] } & SoftwareSettings>(
      `${this.apiUrl}/agencies/picker/${params}`,
      { withCredentials: true },
    );
  }

  saveBlob(blob: Blob, filename: string) {
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = filename;
    link.rel = 'noopener';
    document.body.appendChild(link);
    link.click();
    link.remove();
    window.setTimeout(() => URL.revokeObjectURL(url), 1500);
  }

  nameRows(kind: string) {
    return this.http.get<{ items: NameRow[]; can_manage?: boolean }>(
      `${this.apiUrl}/names/${kind}/`,
      {
      withCredentials: true,
      },
    );
  }

  officialGeo() {
    return this.http.get<OfficialGeo>(`${this.apiUrl}/names/official-geo/`, {
      withCredentials: true,
    });
  }

  saveName(kind: string, payload: Record<string, string | number | null>) {
    return this.http.post<{ item: NameRow }>(`${this.apiUrl}/names/${kind}/`, payload, {
      withCredentials: true,
    });
  }

  updateName(kind: string, id: number, payload: Record<string, string | number | null>) {
    return this.http.post<{ item: NameRow }>(`${this.apiUrl}/names/${kind}/${id}/`, payload, {
      withCredentials: true,
    });
  }

  deleteName(kind: string, id: number) {
    return this.http.post<{ message: string; id: number }>(
      `${this.apiUrl}/names/${kind}/${id}/delete/`,
      {},
      { withCredentials: true },
    );
  }

  deleteUnusedNames(kind: string, payload: { confirm: string; district_id?: number | null }) {
    return this.http.post<{ message: string; deleted: number; ids: number[] }>(
      `${this.apiUrl}/names/${kind}/delete-unused/`,
      payload,
      { withCredentials: true },
    );
  }

  agencyStatusEvents(agencyId: number) {
    return this.http.get<AgencyStatusHistory>(
      `${this.apiUrl}/names/agencies/${agencyId}/status-events/`,
      { withCredentials: true },
    );
  }

  addAgencyStatusEvent(
    agencyId: number,
    payload: Record<string, string | number | null>,
    file?: File | null,
  ) {
    const body = new FormData();
    Object.entries(payload).forEach(([key, value]) => {
      if (value !== null && value !== undefined) {
        body.append(key, String(value));
      }
    });
    if (file) {
      body.append('order_file', file);
    }
    return this.http.post<AgencyStatusHistory>(
      `${this.apiUrl}/names/agencies/${agencyId}/status-events/`,
      body,
      { withCredentials: true },
    );
  }

  projectLifecycle(projectId: number) {
    return this.http.get<ProjectLifecycleBundle>(
      `${this.apiUrl}/projects/${projectId}/lifecycle/`,
      { withCredentials: true },
    );
  }

  projectConsultantAllocations(projectId: number) {
    return this.http.get<ProjectConsultantAllocations>(
      `${this.apiUrl}/projects/${projectId}/consultant-allocations/`,
      { withCredentials: true },
    );
  }

  decideProjectConsultantAllocation(
    projectId: number,
    allocationId: number,
    decision: 'ACCEPTED' | 'DENIED',
    denialReason = '',
  ) {
    return this.http.post<ProjectConsultantAllocationDecision>(
      `${this.apiUrl}/projects/${projectId}/consultant-allocations/${allocationId}/decision/`,
      { decision, denial_reason: denialReason },
      { withCredentials: true },
    );
  }

  saveLifecycleRow(
    projectId: number,
    kind: string,
    payload: Record<string, string | number | null>,
    files: Record<string, File | null | undefined>,
    rowId?: number | null,
  ) {
    const body = new FormData();
    Object.entries(payload).forEach(([key, value]) => {
      if (value !== null && value !== undefined) {
        body.append(key, String(value));
      }
    });
    Object.entries(files).forEach(([key, file]) => {
      if (file) {
        body.append(key, file);
      }
    });
    const path = rowId
      ? `${this.apiUrl}/projects/${projectId}/lifecycle/${kind}/${rowId}/`
      : `${this.apiUrl}/projects/${projectId}/lifecycle/${kind}/`;
    return this.http.post<{ item: LifecycleRecord }>(path, body, { withCredentials: true });
  }

  lifecycleReuseOptions(projectId: number, kind: string, query = '') {
    return this.http.get<{ items: LifecycleReuseOption[] }>(
      `${this.apiUrl}/projects/${projectId}/lifecycle/${kind}/reuse-options/`,
      { params: query ? { q: query } : {}, withCredentials: true },
    );
  }

  uploadPhysicalProgressPhoto(
    projectId: number,
    rowId: number,
    file: File,
    location?: { latitude?: string; longitude?: string; address?: string },
  ) {
    const body = new FormData();
    body.append('file', file);
    if (location?.latitude) {
      body.append('latitude', location.latitude);
    }
    if (location?.longitude) {
      body.append('longitude', location.longitude);
    }
    if (location?.address) {
      body.append('address', location.address);
    }
    return this.http.post<{ item: LifecycleRecord }>(
      `${this.apiUrl}/projects/${projectId}/lifecycle/physical-progress/${rowId}/photos/`,
      body,
      { withCredentials: true },
    );
  }

  deletePhysicalProgressPhoto(projectId: number, rowId: number, photoId: number) {
    return this.http.post<{ item: LifecycleRecord }>(
      `${this.apiUrl}/projects/${projectId}/lifecycle/physical-progress/${rowId}/photos/${photoId}/delete/`,
      {},
      { withCredentials: true },
    );
  }

  uploadPhysicalProgressWorkPhoto(projectId: number, rowId: number, file: File) {
    const body = new FormData();
    body.append('file', file);
    return this.http.post<{ item: LifecycleRecord }>(
      `${this.apiUrl}/projects/${projectId}/lifecycle/physical-progress-work/${rowId}/photos/`,
      body,
      { withCredentials: true },
    );
  }

  exportPhysicalProgressBlocks(projectId: number) {
    return this.http.get(
      `${this.apiUrl}/projects/${projectId}/lifecycle/physical-progress-work/export-blocks/`,
      { responseType: 'blob', withCredentials: true },
    );
  }

  deletePhysicalProgressWorkPhoto(projectId: number, rowId: number, photoId: number) {
    return this.http.post<{ item: LifecycleRecord }>(
      `${this.apiUrl}/projects/${projectId}/lifecycle/physical-progress-work/${rowId}/photos/${photoId}/delete/`,
      {},
      { withCredentials: true },
    );
  }

  uploadProjectEventImage(projectId: number, rowId: number, file: File) {
    const body = new FormData();
    body.append('file', file);
    return this.http.post<{ item: LifecycleRecord }>(
      `${this.apiUrl}/projects/${projectId}/lifecycle/project-events/${rowId}/images/`,
      body,
      { withCredentials: true },
    );
  }

  deleteProjectEventImage(projectId: number, rowId: number, imageId: number) {
    return this.http.post<{ item: LifecycleRecord }>(
      `${this.apiUrl}/projects/${projectId}/lifecycle/project-events/${rowId}/images/${imageId}/delete/`,
      {},
      { withCredentials: true },
    );
  }

  deleteLifecycleRow(projectId: number, kind: string, rowId: number) {
    return this.http.post<{ ok: boolean }>(
      `${this.apiUrl}/projects/${projectId}/lifecycle/${kind}/${rowId}/delete/`,
      {},
      { withCredentials: true },
    );
  }
}

export interface LifecycleReuseOption {
  id: number;
  project_id: number;
  project_name: string;
  district: string;
  same_project: boolean;
  report_date: string | null;
  amount: string | null;
  files: Record<string, string>;
}

export interface LifecycleRecord {
  id: number;
  project_id: number;
  created_on?: string | null;
  updated_on?: string | null;
  created_by_id?: number | null;
  can_edit?: boolean;
  can_delete?: boolean;
  photos?: unknown;
  photo_count?: number;
  [key: string]: unknown;
}

export interface ProjectConsultantAllocation {
  id: number;
  project_id: number;
  consultant_id: number;
  consultant_name: string;
  serial_number: number;
  attempt_number: number;
  status: 'PENDING' | 'ACCEPTED' | 'DENIED';
  denial_reason: string;
  assigned_at: string;
  decided_at: string | null;
  decided_by_id: number | null;
  decided_by_name?: string | null;
  reassigned_from_id: number | null;
}

export interface ProjectConsultantAllocations {
  items: ProjectConsultantAllocation[];
  can_decide: boolean;
}

export interface ProjectConsultantAllocationDecision {
  allocation: ProjectConsultantAllocation;
  reassignment: ProjectConsultantAllocation | null;
  reassignment_error?: string;
}

export interface ProjectLifecycleModule {
  key: string;
  label: string;
  items: LifecycleRecord[];
}

export interface TenderAgencyOption {
  id: number;
  name: string;
  current_status: string;
  current_status_label: string;
  registration_number?: string;
  registration_valid_to?: string | null;
}

export interface ConsultantTypeOption {
  id: number;
  name: string;
}

export interface ConsultantOption {
  id: number;
  name: string;
  consultant_type_id: number;
}

export interface EventTypeOption {
  id: number;
  name: string;
}

export interface WorkTypeOption {
  id: number;
  name: string;
}

export interface FactTypeOption {
  id: number;
  name: string;
}

export interface UnitOption {
  id: number;
  name: string;
}

export interface IssueCategoryOption {
  id: number;
  name: string;
}

export interface SoftwareSettings {
  tender_agency_statuses: string[];
  status_options: { value: string; label: string; required: boolean }[];
  max_image_mb: number;
  max_pdf_mb: number;
  max_image_bytes?: number;
  max_pdf_bytes?: number;
  min_file_limit_mb?: number;
  max_file_limit_mb?: number;
  image_types?: string[];
  document_types?: string[];
  image_accept?: string;
  document_accept?: string;
  presentation_logo_data_url?: string;
  presentation_logo_name?: string;
  presentation_logo_set?: boolean;
  presentation_logo_max_bytes?: number;
  amount_bracket_edges?: string[];
  default_amount_bracket_edges?: string[];
  max_amount_bracket_edges?: number;
  can_edit: boolean;
}

export interface ProjectLifecycleBundle {
  project_id: number;
  modules: Record<string, ProjectLifecycleModule>;
  agencies?: TenderAgencyOption[];
  consultant_types?: ConsultantTypeOption[];
  consultants?: ConsultantOption[];
  event_types?: EventTypeOption[];
  work_types?: WorkTypeOption[];
  block_name?: string;
  fact_types?: FactTypeOption[];
  units?: UnitOption[];
  issue_categories?: IssueCategoryOption[];
  can_add: boolean;
  can_edit: boolean;
  can_delete: boolean;
}

export interface OfficialMatch {
  ok: boolean;
  issue: string;
  stored: string;
  stored_district: string;
  suggested: string;
  suggested_district: string;
  note: string;
}

export interface OfficialGeoPlace {
  district: string;
  name: string;
}

export interface OfficialGeo {
  district_aliases: Record<string, string>;
  block_aliases?: { district_key: string; name_key: string; official: string }[];
  constituencies: OfficialGeoPlace[];
  blocks: OfficialGeoPlace[];
}

export interface AgencyStatusEventRow {
  id: number;
  from_status: string;
  from_status_label: string;
  to_status: string;
  to_status_label: string;
  effected_from: string | null;
  effected_to: string | null;
  order_no: string;
  order_date: string | null;
  order_file?: string;
  order_file_url?: string;
  remarks: string;
  changed_by: string;
  created_date: string | null;
}

export interface AgencyStatusHistory {
  agency_id: number;
  blacklist_count: number;
  events: AgencyStatusEventRow[];
  item?: NameRow;
}

export interface NameRow {
  id: number;
  name: string;
  code?: string;
  division?: string;
  region?: string;
  report_code?: string;
  district?: string;
  district_id?: number;
  major_project_class?: string;
  projects: number;
  seeded?: boolean;
  official?: OfficialMatch;
  registration_number?: string;
  company_type_id?: number | null;
  company_type?: string;
  consultant_type_id?: number | null;
  consultant_type?: string;
  serial_number?: number | null;
  contact_no1?: string;
  contact_no2?: string;
  email_id?: string;
  address?: string;
  city?: string;
  state?: string;
  pin_code?: string;
  country_id?: number | null;
  country_code?: string;
  country?: string;
  cin_no?: string;
  pan_no?: string;
  gst_no?: string;
  aadhar_no?: string;
  registration_valid_from?: string | null;
  registration_valid_to?: string | null;
  current_status?: string;
  current_status_label?: string;
  status_effected_from?: string | null;
  status_effected_to?: string | null;
  is_jv?: boolean;
  is_blacklisted?: boolean;
  blacklist_count?: number;
  is_active?: boolean;
  status_events?: AgencyStatusEventRow[];
}

export function localIsoDate(value = new Date()): string {
  const year = value.getFullYear();
  const month = String(value.getMonth() + 1).padStart(2, '0');
  const day = String(value.getDate()).padStart(2, '0');
  return `${year}-${month}-${day}`;
}

export function excelFilename(reportName: string, isoDate?: string | null): string {
  let year = '';
  let month = '';
  let day = '';
  if (isoDate) {
    [year, month, day] = isoDate.slice(0, 10).split('-');
  } else {
    const now = new Date();
    year = String(now.getFullYear());
    month = String(now.getMonth() + 1).padStart(2, '0');
    day = String(now.getDate()).padStart(2, '0');
  }
  const dated = year && month && day ? `${day}-${month}-${year}` : isoDate || '';
  return `${reportName}-${dated}.xlsx`;
}

const MIXED_UNIT_NUMBER =
  /([-+]?(?:\d{1,3}(?:,\d{2,3})+|\d+)(?:\.\d+)?|[-+]?\.\d+)\s*(?:crores?|crs?|lakhs?|lacs?|%)\b/i;
const MIXED_DATE_TOKEN = /\b\d{1,2}[-/.]\d{1,2}[-/.]\d{2,4}\b|\b\d{4}[-/.]\d{1,2}[-/.]\d{1,2}\b/g;
const MIXED_PLAIN_NUMBER = /[-+]?(?:\d+\.?\d*|\.\d+)/;

export function parseMixedNumber(value: string): number | null {
  const masked = String(value || '').replace(MIXED_DATE_TOKEN, ' ');
  const unit = masked.match(MIXED_UNIT_NUMBER);
  const raw = (unit?.[1] || masked.replace(/,/g, '').match(MIXED_PLAIN_NUMBER)?.[0] || '').replace(
    /,/g,
    '',
  );
  if (!raw) {
    return null;
  }
  const amount = Number(raw);
  return Number.isFinite(amount) ? amount : null;
}

export function compareMixedText(left: string, right: string): number {
  const a = parseMixedNumber(left);
  const b = parseMixedNumber(right);
  if (a !== null && b !== null && a !== b) {
    return a < b ? -1 : 1;
  }
  return left.localeCompare(right, undefined, { numeric: true, sensitivity: 'base' });
}

/** Default grid order. Keep in sync with report_gen/abstract.py::STATUS_DISPLAY_RANK. */
const STATUS_DISPLAY_RANK: Record<string, number> = {
  IN_PROGRESS: 0,
  'In-Progress': 0,
  NOT_STARTED: 1,
  'Work Not Started': 1,
  LAND_ISSUE: 2,
  'Land Issue': 2,
  DROPPED: 3,
  Dropped: 3,
  OTHERS: 4,
  Others: 4,
  LOA_ISSUED: 5,
  'LoA/Agreement': 5,
  COMPLETED: 6,
  Completed: 6,
  IN_TENDER: 7,
  'In-Tender': 7,
};

export const STATUS_PRIORITY_LABEL =
  'Status priority (In Progress by A.A. Amount → … → Completed → In-tender)';

export const STATUS_PRIORITY_SORT_KEY = 'status_priority';

export function statusDisplayRank(status: string | null | undefined): number {
  const key = String(status || '').trim();
  return STATUS_DISPLAY_RANK[key] ?? 4;
}

/** Same order as report_gen/abstract.py::status_priority_row_key. */
export function compareStatusPriority(
  a: Record<string, unknown>,
  b: Record<string, unknown>,
): number {
  const text = (row: Record<string, unknown>, key: string) => String(row[key] ?? '').trim();
  const rank = statusDisplayRank(text(a, 'status')) - statusDisplayRank(text(b, 'status'));
  if (rank) {
    return rank;
  }
  const amount = (row: Record<string, unknown>) =>
    statusDisplayRank(text(row, 'status')) === 0 ? parseMixedNumber(text(row, 'aa_amount')) : null;
  const x = amount(a);
  const y = amount(b);
  if (x !== y) {
    if (x === null) {
      return 1; // blank amount last
    }
    if (y === null) {
      return -1;
    }
    return y - x; // highest first
  }
  return (
    compareMixedText(text(a, 'district'), text(b, 'district')) ||
    compareMixedText(text(a, 'project_name'), text(b, 'project_name'))
  );
}
