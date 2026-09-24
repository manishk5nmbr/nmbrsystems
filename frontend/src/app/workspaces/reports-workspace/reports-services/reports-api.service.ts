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

export interface ReportStatusStat {
  completed: number;
  in_progress: number;
  not_started: number;
  tender: number;
  held: number;
  blank: number;
  unknowns?: number;
  land_issue?: number;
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

export interface ProgressMonth {
  key: string;
  label: string;
  short: string;
  projects: number;
  reports: number;
}

export interface ProgressDistrictRow {
  name: string;
  projects: number;
  reports: number;
}

export interface ProgressStatusRow {
  code: string;
  label: string;
  count: number;
}

export interface ProgressRecentRow {
  id: number;
  project_id: number;
  project_name: string;
  district: string;
  report_date: string;
  physical_pct: string;
  status: string;
  status_label: string;
  updated_date: string;
  created_by: string;
}

export interface ProgressOverview {
  month: { key: string; label: string; short: string; current: boolean };
  totals: {
    projects: number;
    reports: number;
    projects_with_report: number;
    never_updated: number;
  };
  selected: {
    projects: number;
    reports: number;
    coverage: number;
    in_progress: number;
    in_progress_updated: number;
    in_progress_missing: number;
  };
  months: ProgressMonth[];
  districts: ProgressDistrictRow[];
  statuses: ProgressStatusRow[];
  recent: ProgressRecentRow[];
}

export interface FinancialReportRow {
  id: number;
  project_id: number | null;
  project_name: string;
  district: string;
  project_group_name: string;
  linked_to: 'project' | 'group';
  bill_amount: string;
  bill_amount_hq: string;
  bill_proof: string;
  bill_proof_url: string;
  bill_date: string;
  bill_submitted_date: string;
  bill_reimbursed_date: string;
  remarks: string;
  created_date: string;
  updated_date: string;
  created_by: string;
  created_by_id?: number | null;
}

export interface FinancialForecastRow {
  id: number;
  project_id: number;
  project_name: string;
  district: string;
  expenditure: string;
  expenditure_as_of_month: string;
  expenditure_as_of_month_label: string;
  fund_required: string;
  fund_required_month: string;
  fund_required_month_label: string;
  remarks: string;
  created_date: string;
  updated_date: string;
  created_by: string;
  created_by_id?: number | null;
}

export interface FinancialMonth {
  key: string;
  label: string;
  short: string;
  reports: number;
  bill_amount_hq: string;
}

export interface FinancialGroupRow {
  name: string;
  reports: number;
  bill_amount_hq: string;
}

export interface FinancialOverview {
  month: { key: string; label: string; short: string; current: boolean };
  totals: {
    reports: number;
    projects: number;
    bill_amount_hq: string;
  };
  selected: {
    reports: number;
    projects: number;
    groups: number;
    bill_amount_hq: string;
  };
  months: FinancialMonth[];
  group_rows: FinancialGroupRow[];
  groups: string[];
  recent: FinancialReportRow[];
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
  in_progress: number;
  completed: number;
  not_started: number;
  tender: number;
  held: number;
  unknowns?: number;
  land_issue?: number;
  aa_cr: string;
}

export interface FilterOption {
  name?: string;
  code?: string;
  label?: string;
  region?: string;
  division?: string;
  district?: string;
  count: number;
}

export interface ReportFilters {
  districts: FilterOption[];
  schemes: FilterOption[];
  statuses: FilterOption[];
  facility_types: FilterOption[];
  blocks: FilterOption[];
  regions: string[];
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

export interface ProgressionPhoto {
  id: number;
  url: string;
  caption: string;
  original_name: string;
  latitude?: string;
  longitude?: string;
  address?: string;
  map_url?: string;
}

export interface ProgressionFile {
  id: number;
  url: string;
  original_name: string;
}

export interface ProgressionStatusOption {
  code: string;
  label: string;
}

export interface ProjectProgression {
  id: number;
  project_id: number;
  report_date: string;
  physical_pct: string;
  financial_pct: string;
  amount_spent: string;
  status: string;
  status_label: string;
  status_text: string;
  comments: string;
  photos: ProgressionPhoto[];
  files: ProgressionFile[];
  created_date: string;
  updated_date: string;
  created_by: string;
  created_by_id?: number | null;
}

export interface ProgressionListResponse {
  items: ProjectProgression[];
  statuses: ProgressionStatusOption[];
  photo_limit: number;
  file_limit: number;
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

export interface ReportRun {
  id: number;
  code: string;
  as_on_date: string;
  row_count: number;
  download_url: string;
  created_date?: string;
}

export interface ProjectListParams {
  id?: number | string;
  q?: string;
  district?: string;
  region?: string;
  scheme?: string;
  status?: string;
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
  filter_ops?: { number: [string, string][]; date: [string, string][] };
  max_sheets?: number;
}

export interface SetupFilters {
  text?: Record<string, string[]>;
  number?: Record<string, { op: string; value: string }>;
  date?: Record<string, { op: string; value: string }>;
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
  type: 'text' | 'number' | 'date';
  values?: SetupFacetValue[];
  selected?: string[];
  op?: string;
  value?: string;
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
}

export interface InteractiveQuery {
  as_on_date?: string;
  sheet_by: string;
  columns: string[];
  sheet?: string;
  filters?: Record<string, string>;
  setup_filters?: SetupFilters;
  sort?: string;
  dir?: string;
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
  type: 'text' | 'number' | 'date';
  values?: string[];
  op?: string;
  op_label?: string;
  value?: string;
  summary: string;
}

export interface InteractivePreset extends InteractivePresetPayload {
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
  filter_ops?: { number: [string, string][]; date: [string, string][] };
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
  rows_per_table_slide?: number;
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
}

export interface PresentationSlide {
  type: 'cover' | 'table' | 'kpi' | 'two_column' | 'section' | 'photos';
  layout?: string;
  title?: string;
  subtitle?: string;
  headers?: string[];
  rows?: string[][];
  note?: string;
  images?: PresentationPhoto[];
  left?: [string, string][] | { label?: string; headers?: string[]; rows?: string[][] };
  right?: [string, string][] | { label?: string; headers?: string[]; rows?: string[][] };
  has_logo?: boolean;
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
  template: string;
  title?: string;
  setup_filters?: SetupFilters;
  settings?: PresentationSettings;
}

export interface PresentationPresetPayload {
  title: string;
  description?: string;
  template: string;
  deck_title?: string;
  setup_filters?: SetupFilters;
  settings?: PresentationSettings;
}

export interface PresentationPreset extends PresentationPresetPayload {
  id: number;
  template_name: string;
  filter_count: number;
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

export type ProjectFacets = Record<string, string[]>;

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

  private financialForm(payload: Record<string, string>, file?: File | null, removeProof = false) {
    const form = new FormData();
    for (const [key, value] of Object.entries(payload)) {
      form.append(key, value ?? '');
    }
    if (file) {
      form.append('bill_proof', file);
    }
    if (removeProof) {
      form.append('remove_bill_proof', '1');
    }
    return form;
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

  progressOverview(month?: string) {
    return this.http.get<ProgressOverview>(`${this.apiUrl}/progress/`, {
      params: this.params({ month }),
      withCredentials: true,
    });
  }

  financialOverview(month?: string) {
    return this.http.get<FinancialOverview>(`${this.apiUrl}/financial/`, {
      params: this.params({ month }),
      withCredentials: true,
    });
  }

  financialReports(group?: string) {
    return this.http.get<{ items: FinancialReportRow[] }>(`${this.apiUrl}/financial-reports/`, {
      params: this.params({ group }),
      withCredentials: true,
    });
  }

  updateFinancialReport(
    reportId: number,
    payload: Record<string, string>,
    file?: File | null,
    removeProof = false,
  ) {
    return this.http.post<{ item: FinancialReportRow }>(
      `${this.apiUrl}/financial-reports/${reportId}/`,
      this.financialForm(payload, file, removeProof),
      { withCredentials: true },
    );
  }

  deleteFinancialReport(reportId: number) {
    return this.http.post<{ message: string }>(
      `${this.apiUrl}/financial-reports/${reportId}/delete/`,
      {},
      { withCredentials: true },
    );
  }

  projectFinancialReports(projectId: number) {
    return this.http.get<{ items: FinancialReportRow[]; project_group_name: string }>(
      `${this.apiUrl}/projects/${projectId}/financial-reports/`,
      { withCredentials: true },
    );
  }

  createProjectFinancialReport(
    projectId: number,
    payload: Record<string, string>,
    file?: File | null,
  ) {
    return this.http.post<{ item: FinancialReportRow }>(
      `${this.apiUrl}/projects/${projectId}/financial-reports/`,
      this.financialForm(payload, file),
      { withCredentials: true },
    );
  }

  projectFinancialForecasts(projectId: number) {
    return this.http.get<{ items: FinancialForecastRow[] }>(
      `${this.apiUrl}/projects/${projectId}/financial-forecasts/`,
      { withCredentials: true },
    );
  }

  createProjectFinancialForecast(projectId: number, payload: Record<string, string>) {
    return this.http.post<{ item: FinancialForecastRow }>(
      `${this.apiUrl}/projects/${projectId}/financial-forecasts/`,
      payload,
      { withCredentials: true },
    );
  }

  updateFinancialForecast(forecastId: number, payload: Record<string, string>) {
    return this.http.post<{ item: FinancialForecastRow }>(
      `${this.apiUrl}/financial-forecasts/${forecastId}/`,
      payload,
      { withCredentials: true },
    );
  }

  deleteFinancialForecast(forecastId: number) {
    return this.http.post<{ message: string }>(
      `${this.apiUrl}/financial-forecasts/${forecastId}/delete/`,
      {},
      { withCredentials: true },
    );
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

  filters(district?: string) {
    return this.http.get<ReportFilters>(`${this.apiUrl}/filters/`, {
      params: this.params({ district }),
      withCredentials: true,
    });
  }

  projects(query: ProjectListParams = {}) {
    return this.http.get<{
      count: number;
      limit: number;
      offset: number;
      projects: ReportProject[];
    }>(`${this.apiUrl}/projects/`, { params: this.params(query), withCredentials: true });
  }

  projectMaster(query: ProjectListParams = {}) {
    return this.http.get<{
      count: number;
      limit: number;
      offset: number;
      districts: { name: string; count: number }[];
      projects: ReportProject[];
    }>(`${this.apiUrl}/project-master/`, {
      params: this.params(query),
      withCredentials: true,
    });
  }

  facets(district?: string) {
    return this.http.get<ProjectFacets>(`${this.apiUrl}/projects/facets/`, {
      params: this.params({ district }),
      withCredentials: true,
    });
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

  deleteProjectMaster(id: number) {
    return this.http.post<{ message: string; id: number }>(
      `${this.apiUrl}/project-master/${id}/delete/`,
      { confirm: 'DELETE' },
      { withCredentials: true },
    );
  }

  updateProject(id: number, field: string, value: string, slNo?: number) {
    return this.http.post<{ project: ReportProject }>(
      `${this.apiUrl}/projects/${id}/`,
      { field, value, sl_no: slNo },
      { withCredentials: true },
    );
  }

  createProject(payload: Record<string, string>) {
    return this.http.post<{ project: ReportProject }>(`${this.apiUrl}/projects/create/`, payload, {
      withCredentials: true,
    });
  }

  deleteProject(id: number) {
    return this.http.post<{ message: string; id: number }>(
      `${this.apiUrl}/projects/${id}/delete/`,
      { confirm: 'DELETE' },
      { withCredentials: true },
    );
  }

  uploadLoaFile(projectId: number, file: File) {
    const body = new FormData();
    body.append('file', file);
    return this.http.post<{ project: ReportProject }>(
      `${this.apiUrl}/projects/${projectId}/loa-file/`,
      body,
      { withCredentials: true },
    );
  }

  deleteLoaFile(projectId: number) {
    return this.http.post<{ project: ReportProject }>(
      `${this.apiUrl}/projects/${projectId}/loa-file/delete/`,
      {},
      { withCredentials: true },
    );
  }

  progressions(projectId: number) {
    return this.http.get<ProgressionListResponse>(
      `${this.apiUrl}/projects/${projectId}/progressions/`,
      { withCredentials: true },
    );
  }

  createProgression(projectId: number, payload: Record<string, string>) {
    return this.http.post<{ item: ProjectProgression }>(
      `${this.apiUrl}/projects/${projectId}/progressions/`,
      payload,
      { withCredentials: true },
    );
  }

  updateProgression(projectId: number, progressionId: number, payload: Record<string, string>) {
    return this.http.post<{ item: ProjectProgression }>(
      `${this.apiUrl}/projects/${projectId}/progressions/${progressionId}/`,
      payload,
      { withCredentials: true },
    );
  }

  deleteProgression(projectId: number, progressionId: number) {
    return this.http.post<{ message: string }>(
      `${this.apiUrl}/projects/${projectId}/progressions/${progressionId}/delete/`,
      {},
      { withCredentials: true },
    );
  }

  uploadProgressionPhoto(
    projectId: number,
    progressionId: number,
    file: File,
    caption = '',
    location?: { latitude?: string; longitude?: string; address?: string },
  ) {
    const body = new FormData();
    body.append('file', file);
    if (caption) {
      body.append('caption', caption);
    }
    if (location?.latitude) {
      body.append('latitude', location.latitude);
    }
    if (location?.longitude) {
      body.append('longitude', location.longitude);
    }
    if (location?.address) {
      body.append('address', location.address);
    }
    return this.http.post<{ item: ProjectProgression; photo: ProgressionPhoto }>(
      `${this.apiUrl}/projects/${projectId}/progressions/${progressionId}/photos/`,
      body,
      { withCredentials: true },
    );
  }

  deleteProgressionPhoto(projectId: number, progressionId: number, photoId: number) {
    return this.http.post<{ item: ProjectProgression }>(
      `${this.apiUrl}/projects/${projectId}/progressions/${progressionId}/photos/${photoId}/delete/`,
      {},
      { withCredentials: true },
    );
  }

  uploadProgressionFile(projectId: number, progressionId: number, file: File) {
    const body = new FormData();
    body.append('file', file);
    return this.http.post<{ item: ProjectProgression; file: ProgressionFile }>(
      `${this.apiUrl}/projects/${projectId}/progressions/${progressionId}/files/`,
      body,
      { withCredentials: true },
    );
  }

  deleteProgressionFile(projectId: number, progressionId: number, fileId: number) {
    return this.http.post<{ item: ProjectProgression }>(
      `${this.apiUrl}/projects/${projectId}/progressions/${progressionId}/files/${fileId}/delete/`,
      {},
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

  exportFilteredProjects(query: ProjectListParams) {
    return this.http.get(`${this.apiUrl}/projects/export/`, {
      params: this.params(query),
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
    return this.http.get<{ items: InteractivePreset[] }>(`${this.apiUrl}/interactive/presets/`, {
      withCredentials: true,
    });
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
    return this.http.get<{ items: PresentationPreset[] }>(`${this.apiUrl}/presentations/presets/`, {
      withCredentials: true,
    });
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
    return this.http.get<{ items: NameRow[] }>(`${this.apiUrl}/names/${kind}/`, {
      withCredentials: true,
    });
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
  can_edit: boolean;
}

export interface ProjectLifecycleBundle {
  project_id: number;
  modules: Record<string, ProjectLifecycleModule>;
  agencies?: TenderAgencyOption[];
  consultant_types?: ConsultantTypeOption[];
  consultants?: ConsultantOption[];
  event_types?: EventTypeOption[];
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

/** Default grid order: ongoing → land issues → tender → completed → others. */
const STATUS_DISPLAY_RANK: Record<string, number> = {
  IN_PROGRESS: 0,
  'In progress': 0,
  LAND_ISSUE: 1,
  'Land Issue': 1,
  'Land issue': 1,
  IN_TENDER: 2,
  'In tender': 2,
  TENDER_FINALISED: 2,
  'Tender finalised': 2,
  COMPLETED: 3,
  Completed: 3,
  HANDED_OVER: 3,
  'Handed over': 3,
};

export const STATUS_PRIORITY_SORT_KEY = 'status_priority';

export function statusDisplayRank(status: string | null | undefined): number {
  const key = String(status || '').trim();
  return STATUS_DISPLAY_RANK[key] ?? 4;
}
