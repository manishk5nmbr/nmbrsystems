import { Component, HostListener, computed, effect, inject, OnDestroy, OnInit, signal, untracked, viewChild } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { ActivatedRoute, Router } from '@angular/router';
import { forkJoin } from 'rxjs';
import { Spinner } from '../../../../shared/components/spinner/spinner';
import { Btn } from '../../../../shared/components/btn/btn';
import { ProtectedFileService } from '../../../../shared/components/protected-file/protected-file.service';
import { AuthService } from '../../../gpms-workspace/gpms-services/authService.service';
import {
  ProjectFacets,
  ReportProject,
  ReportsApiService,
  excelFilename,
  compareMixedText,
} from '../../reports-services/reports-api.service';
import { ProjectActivityLog } from './project-activity-log.component';
import { ProjectFinancialForecasts } from './project-financial-forecasts.component';
import { ProjectFinancialReports } from './project-financial-reports.component';
import { ProjectLifecycle } from './project-lifecycle.component';
import { ProjectMetadataFields } from './project-metadata-fields.component';
import { ProjectProgressions } from './project-progressions.component';
import { ReportsDataTabs } from '../data-tabs/reports-data-tabs.component';
import { ReportsColumnOrderService } from '../../reports-services/reports-column-order.service';
import { DistrictScopeService } from '../../reports-services/district-scope.service';
import { openGoogleMapDialog, resolveMapCoords } from '../../../../shared/components/photo-capture/photo-location';

export interface ExcelColumn {
  key: keyof ReportProject | string;
  label: string;
  editable: boolean;
  align: 'left' | 'center';
  wrap?: boolean;
  filter?: boolean;
  kind?: 'text' | 'date' | 'file' | 'note';
  group?: 'details' | 'approvals' | 'execution';
}

const DATE_FIELD_KEYS = new Set([
  'project_letter_date',
  'aa_amount_revision_date',
  'nit_publish_date',
  'tec_completed',
  'financial_complete',
  'loa_issued',
  'agreement_date',
  'work_order_date',
  'start_date',
  'completion_date',
  'actual_completion_date',
  'expected_completion',
]);

const FILE_FIELD_KEYS = new Set(['loa_issued_file']);

const LIFECYCLE_META_SEED: Record<string, Record<string, string>> = {
  'administrative-approvals': { amount: 'aa_amount', remarks: 'aa_amount_comments' },
  'administrative-revisions': {
    revised_amount: 'revised_aa_amount',
    letter_date: 'aa_amount_revision_date',
    remarks: 'revised_aa_comments',
  },
  'tender-details': {
    nit_publish_date: 'nit_publish_date',
    nit_remarks: 'nit_publish_comment',
    technical_evaluation_completed: 'tec_completed',
    tender_evaluation_remarks: 'tec_completed_comment',
    financial_bid_completed: 'financial_complete',
    financial_bid_remarks: 'financial_complete_comment',
    loa_issue_date: 'loa_issued',
    loa_issued: 'loa_issued_note',
    agency_id: 'agency',
    agreement_amount: 'agreement_amount',
    agreement_date: 'agreement_date',
    work_order_date: 'work_order_date',
    start_date: 'start_date',
    duration_months: 'duration_tentative',
    completion_date: 'completion_date',
  },
  'project-agreements': {
    agency_id: 'agency',
    agreement_amount: 'agreement_amount',
    agreement_date: 'agreement_date',
    work_order_date: 'work_order_date',
    start_date: 'start_date',
    duration_months: 'duration_tentative',
    completion_date: 'completion_date',
    actual_completion_date: 'actual_completion_date',
  },
  'supplementary-details': { expected_completion: 'expected_completion' },
};
const NOTE_FIELD_KEYS = new Set(['loa_issued_note']);

export function isDateField(key: string): boolean {
  return DATE_FIELD_KEYS.has(key);
}

export function isFileField(key: string): boolean {
  return FILE_FIELD_KEYS.has(key);
}

export function isNoteField(key: string): boolean {
  return NOTE_FIELD_KEYS.has(key);
}

export function toDateInputValue(raw: string): string {
  const text = (raw || '').trim();
  if (!text) {
    return '';
  }
  const iso = text.match(/^(\d{4})-(\d{2})-(\d{2})/);
  if (iso) {
    return `${iso[1]}-${iso[2]}-${iso[3]}`;
  }
  const dmy = text.match(/^(\d{1,2})[/\-. ](\d{1,2})[/\-. ](\d{4})/);
  if (dmy) {
    const day = Number(dmy[1]);
    const month = Number(dmy[2]);
    if (day >= 1 && day <= 31 && month >= 1 && month <= 12) {
      return `${dmy[3]}-${String(month).padStart(2, '0')}-${String(day).padStart(2, '0')}`;
    }
  }
  return '';
}

const PAGE_SIZE = 50;
const BLANK = '__blank__';
const MULTI_SEP = '||';
const FILTER_KEYS = [
  'constituency',
  'subdivision',
  'block',
  'panchayat',
  'ward_no',
  'location',
  'gps_location',
  'latitude',
  'longitude',
  'fund',
  'project_group_name',
  'project_name',
  'description',
  'project_letter_num',
  'aa_amount',
  'aa_amount_comments',
  'revised_aa_amount',
  'aa_amount_revision_date',
  'revised_aa_comments',
  'nit_publish_date',
  'nit_publish_comment',
  'tec_completed',
  'tec_completed_comment',
  'financial_complete',
  'financial_complete_comment',
  'loa_issued',
  'loa_issued_file',
  'loa_issued_note',
  'agency',
  'agency_notes',
  'agreement_amount',
  'agreement_amount_comments',
  'revised_amount',
  'agreement_date',
  'work_order_date',
  'start_date',
  'duration_tentative',
  'duration_actual',
  'completion_date',
  'physical_pct',
  'financial_pct',
  'status_label',
  'current_status',
  'remarks',
  'expected_completion',
  'actual_completion_date',
  'created_date',
  'updated_date',
] as const;

export const EXCEL_COLUMNS: ExcelColumn[] = [
  { key: 'sl_no', label: 'Sl. No.', editable: false, align: 'center' },
  {
    key: 'district',
    label: 'District Name',
    editable: true,
    align: 'center',
    filter: true,
    group: 'details',
  },
  {
    key: 'constituency',
    label: 'Vidhan Sabha',
    editable: true,
    align: 'center',
    filter: true,
    group: 'details',
  },
  {
    key: 'subdivision',
    label: 'Sub Division',
    editable: true,
    align: 'center',
    filter: true,
    group: 'details',
  },
  { key: 'block', label: 'Block', editable: true, align: 'center', filter: true, group: 'details' },
  {
    key: 'panchayat',
    label: 'Panchayat',
    editable: true,
    align: 'center',
    filter: true,
    group: 'details',
  },
  {
    key: 'ward_no',
    label: 'Ward No.',
    editable: true,
    align: 'center',
    filter: true,
    group: 'details',
  },
  {
    key: 'location',
    label: 'Location',
    editable: true,
    align: 'left',
    filter: true,
    group: 'details',
  },
  {
    key: 'gps_location',
    label: 'GPS Location',
    editable: true,
    align: 'left',
    filter: true,
    group: 'details',
  },
  {
    key: 'latitude',
    label: 'Latitude',
    editable: true,
    align: 'center',
    filter: true,
    group: 'details',
  },
  {
    key: 'longitude',
    label: 'Longitude',
    editable: true,
    align: 'center',
    filter: true,
    group: 'details',
  },
  {
    key: 'fund',
    label: 'Source of Fund',
    editable: true,
    align: 'center',
    filter: true,
    group: 'details',
  },
  {
    key: 'project_group_name',
    label: 'Project Group',
    editable: true,
    align: 'left',
    filter: true,
    group: 'details',
  },
  {
    key: 'project_name',
    label: 'Name of Project',
    editable: true,
    align: 'left',
    wrap: true,
    filter: true,
    group: 'details',
  },
  {
    key: 'description',
    label: 'Description',
    editable: true,
    align: 'left',
    wrap: true,
    filter: true,
    group: 'details',
  },
  {
    key: 'project_letter_num',
    label: 'Project Letter No.',
    editable: true,
    align: 'center',
    filter: true,
    group: 'details',
  },
  {
    key: 'aa_amount',
    label: 'A. A Amount (Cr)',
    editable: true,
    align: 'center',
    filter: true,
    group: 'approvals',
  },
  {
    key: 'aa_amount_comments',
    label: 'A.A. Amount Comments',
    editable: true,
    align: 'left',
    wrap: true,
    filter: true,
    group: 'approvals',
  },
  {
    key: 'revised_aa_amount',
    label: 'Revised A.A. Amount (In Cr.)',
    editable: true,
    align: 'center',
    filter: true,
    group: 'approvals',
  },
  {
    key: 'aa_amount_revision_date',
    label: 'Revised A.A. Date',
    editable: true,
    align: 'center',
    filter: true,
    kind: 'date',
    group: 'approvals',
  },
  {
    key: 'revised_aa_comments',
    label: 'Revised A.A. Comments',
    editable: true,
    align: 'left',
    wrap: true,
    filter: true,
    group: 'approvals',
  },
  {
    key: 'nit_publish_date',
    label: 'NIT Publish Date',
    editable: true,
    align: 'center',
    filter: true,
    kind: 'date',
    group: 'approvals',
  },
  {
    key: 'nit_publish_comment',
    label: 'NIT Comments',
    editable: true,
    align: 'left',
    wrap: true,
    filter: true,
    group: 'approvals',
  },
  {
    key: 'tec_completed',
    label: 'TEC Completed',
    editable: true,
    align: 'center',
    filter: true,
    kind: 'date',
    group: 'approvals',
  },
  {
    key: 'tec_completed_comment',
    label: 'TEC Comments',
    editable: true,
    align: 'left',
    wrap: true,
    filter: true,
    group: 'approvals',
  },
  {
    key: 'financial_complete',
    label: 'Financial Complete',
    editable: true,
    align: 'center',
    filter: true,
    kind: 'date',
    group: 'approvals',
  },
  {
    key: 'financial_complete_comment',
    label: 'Financial Complete Comments',
    editable: true,
    align: 'left',
    wrap: true,
    filter: true,
    group: 'approvals',
  },
  {
    key: 'loa_issued',
    label: 'LoA Issued',
    editable: true,
    align: 'center',
    filter: true,
    kind: 'date',
    group: 'approvals',
  },
  {
    key: 'loa_issued_file',
    label: 'LoA File',
    editable: true,
    align: 'left',
    filter: true,
    kind: 'file',
    group: 'approvals',
  },
  {
    key: 'loa_issued_note',
    label: 'LoA (Yes / No / comments)',
    editable: true,
    align: 'left',
    filter: true,
    kind: 'note',
    group: 'approvals',
  },
  {
    key: 'agency',
    label: 'Name of Agency',
    editable: true,
    align: 'left',
    filter: true,
    group: 'execution',
  },
  {
    key: 'agency_notes',
    label: 'Agency Notes',
    editable: true,
    align: 'left',
    wrap: true,
    filter: true,
    group: 'execution',
  },
  {
    key: 'agreement_amount',
    label: 'Agreement Amount (Cr.)',
    editable: true,
    align: 'center',
    filter: true,
    group: 'execution',
  },
  {
    key: 'agreement_amount_comments',
    label: 'Agreement Amount Comments',
    editable: true,
    align: 'left',
    wrap: true,
    filter: true,
    group: 'execution',
  },
  {
    key: 'revised_amount',
    label: 'Revised Amount (In Cr.)',
    editable: true,
    align: 'center',
    filter: true,
    group: 'execution',
  },
  {
    key: 'agreement_date',
    label: 'Agreement Date',
    editable: true,
    align: 'center',
    filter: true,
    group: 'execution',
  },
  {
    key: 'work_order_date',
    label: 'Work Order Date',
    editable: true,
    align: 'center',
    filter: true,
    group: 'execution',
  },
  {
    key: 'start_date',
    label: 'Date of Start',
    editable: true,
    align: 'center',
    filter: true,
    group: 'execution',
  },
  {
    key: 'duration_tentative',
    label: 'Tentative Duration (Months)',
    editable: true,
    align: 'center',
    filter: true,
    group: 'execution',
  },
  {
    key: 'duration_actual',
    label: 'Actual Duration (Months)',
    editable: true,
    align: 'center',
    filter: true,
    group: 'execution',
  },
  {
    key: 'completion_date',
    label: 'Date of Completion',
    editable: true,
    align: 'center',
    filter: true,
    group: 'execution',
  },
  {
    key: 'physical_pct',
    label: 'Physical (%) Progress',
    editable: false,
    align: 'center',
    filter: true,
  },
  {
    key: 'financial_pct',
    label: 'Financial (%) Progress',
    editable: false,
    align: 'center',
    filter: true,
  },
  {
    key: 'status_label',
    label: 'Status',
    editable: false,
    align: 'center',
    filter: true,
    group: 'execution',
  },
  {
    key: 'current_status',
    label: 'Current Status',
    editable: true,
    align: 'left',
    wrap: true,
    filter: true,
    group: 'execution',
  },
  {
    key: 'remarks',
    label: 'Remarks',
    editable: true,
    align: 'left',
    wrap: true,
    filter: true,
    group: 'execution',
  },
  {
    key: 'expected_completion',
    label: 'Expected date of Completion',
    editable: true,
    align: 'center',
    filter: true,
    group: 'execution',
  },
  {
    key: 'actual_completion_date',
    label: 'Actual Date of Completion',
    editable: true,
    align: 'center',
    filter: true,
    group: 'execution',
  },
  { key: 'created_date', label: 'Created', editable: false, align: 'center', filter: true },
  { key: 'updated_date', label: 'Updated', editable: false, align: 'center', filter: true },
];

/** Projects register columns — matches Total Projects 18-09-2026.xlsx (All Projects). */
export const MASTER_EXCEL_COLUMNS: ExcelColumn[] = [
  { key: 'sl_no', label: 'Sl. No.', editable: false, align: 'center' },
  {
    key: 'district',
    label: 'District Name',
    editable: false,
    align: 'center',
    filter: true,
    group: 'details',
  },
  {
    key: 'constituency',
    label: 'Vidhan Sabha',
    editable: false,
    align: 'center',
    filter: true,
    group: 'details',
  },
  {
    key: 'subdivision',
    label: 'Subdivision',
    editable: false,
    align: 'center',
    filter: true,
    group: 'details',
  },
  { key: 'block', label: 'Block', editable: false, align: 'center', filter: true, group: 'details' },
  {
    key: 'panchayat',
    label: 'Panchayat',
    editable: false,
    align: 'center',
    filter: true,
    group: 'details',
  },
  {
    key: 'ward_no',
    label: 'Ward',
    editable: false,
    align: 'center',
    filter: true,
    group: 'details',
  },
  {
    key: 'location',
    label: 'Location',
    editable: false,
    align: 'left',
    filter: true,
    group: 'details',
  },
  {
    key: 'project_name',
    label: 'Name of Project',
    editable: false,
    align: 'left',
    wrap: true,
    filter: true,
    group: 'details',
  },
  {
    key: 'fund',
    label: 'Source of Fund',
    editable: false,
    align: 'center',
    filter: true,
    group: 'details',
  },
  {
    key: 'aa_amount',
    label: 'A. A Amount (Cr)',
    editable: false,
    align: 'center',
    filter: true,
    group: 'approvals',
  },
  {
    key: 'aa_amount_comments',
    label: 'A.A Comments',
    editable: false,
    align: 'left',
    wrap: true,
    filter: true,
    group: 'approvals',
  },
  {
    key: 'revised_aa_amount',
    label: 'Revised A.A. Amount (In Cr.)',
    editable: false,
    align: 'center',
    filter: true,
    group: 'approvals',
  },
  {
    key: 'nit_publish_date',
    label: 'NIT Publish Date',
    editable: false,
    align: 'center',
    filter: true,
    kind: 'date',
    group: 'approvals',
  },
  {
    key: 'tec_completed',
    label: 'TEC Completed',
    editable: false,
    align: 'center',
    filter: true,
    kind: 'date',
    group: 'approvals',
  },
  {
    key: 'financial_complete',
    label: 'Financial Complete',
    editable: false,
    align: 'center',
    filter: true,
    kind: 'date',
    group: 'approvals',
  },
  {
    key: 'loa_issued',
    label: 'LoA Issued',
    editable: false,
    align: 'center',
    filter: true,
    group: 'approvals',
  },
  {
    key: 'agency',
    label: 'Name of Agency',
    editable: false,
    align: 'left',
    filter: true,
    group: 'execution',
  },
  {
    key: 'agency_notes',
    label: 'Agency Notes',
    editable: false,
    align: 'left',
    wrap: true,
    filter: true,
    group: 'execution',
  },
  {
    key: 'agreement_amount',
    label: 'Agreement Amount (Cr.)',
    editable: false,
    align: 'center',
    filter: true,
    group: 'execution',
  },
  {
    key: 'agreement_amount_comments',
    label: 'Agreement Amount Comments',
    editable: false,
    align: 'left',
    wrap: true,
    filter: true,
    group: 'execution',
  },
  {
    key: 'revised_amount',
    label: 'Revised Amount (In Cr.)',
    editable: false,
    align: 'center',
    filter: true,
    group: 'execution',
  },
  {
    key: 'agreement_date',
    label: 'Agreement Date',
    editable: false,
    align: 'center',
    filter: true,
    kind: 'date',
    group: 'execution',
  },
  {
    key: 'work_order_date',
    label: 'Work Order Date',
    editable: false,
    align: 'center',
    filter: true,
    kind: 'date',
    group: 'execution',
  },
  {
    key: 'start_date',
    label: 'Date of Start',
    editable: false,
    align: 'center',
    filter: true,
    kind: 'date',
    group: 'execution',
  },
  {
    key: 'duration_tentative',
    label: 'Duration In Month',
    editable: false,
    align: 'center',
    filter: true,
    group: 'execution',
  },
  {
    key: 'completion_date',
    label: 'Date of Completion',
    editable: false,
    align: 'center',
    filter: true,
    kind: 'date',
    group: 'execution',
  },
  {
    key: 'physical_pct',
    label: 'Present Physical (%)',
    editable: false,
    align: 'center',
    filter: true,
  },
  {
    key: 'financial_pct',
    label: 'Present Financial (%)',
    editable: false,
    align: 'center',
    filter: true,
  },
  {
    key: 'previous_physical_pct',
    label: 'Previous Physical (%)',
    editable: false,
    align: 'center',
    filter: true,
  },
  {
    key: 'previous_financial_pct',
    label: 'Previous Financial (%)',
    editable: false,
    align: 'center',
    filter: true,
  },
  {
    key: 'difference_physical_pct',
    label: 'Difference in Physical (%)',
    editable: false,
    align: 'center',
    filter: true,
  },
  {
    key: 'difference_financial_pct',
    label: 'Difference in Financial (%)',
    editable: false,
    align: 'center',
    filter: true,
  },
  {
    key: 'current_status',
    label: 'Current Status',
    editable: false,
    align: 'left',
    wrap: true,
    filter: true,
    group: 'execution',
  },
  {
    key: 'remarks',
    label: 'Remarks',
    editable: false,
    align: 'left',
    wrap: true,
    filter: true,
    group: 'execution',
  },
  {
    key: 'expected_completion',
    label: 'Expected date of Completion',
    editable: false,
    align: 'center',
    filter: true,
    kind: 'date',
    group: 'execution',
  },
  {
    key: 'actual_completion_date',
    label: 'Actual Date of Completion',
    editable: false,
    align: 'center',
    filter: true,
    kind: 'date',
    group: 'execution',
  },
  {
    key: 'land_issue_details',
    label: 'Land Issue Details',
    editable: false,
    align: 'left',
    wrap: true,
    filter: true,
    group: 'execution',
  },
  {
    key: 'bill_amount_hq',
    label: 'Bill Amount Submitted in (HQ)',
    editable: false,
    align: 'center',
    filter: true,
    group: 'execution',
  },
  {
    key: 'bill_submitted_date',
    label: 'Date of Bill Submitted',
    editable: false,
    align: 'center',
    filter: true,
    kind: 'date',
    group: 'execution',
  },
  {
    key: 'expenditure',
    label: 'Financial expenditure incurred (in Cr.)',
    editable: false,
    align: 'center',
    filter: true,
    group: 'execution',
  },
  {
    key: 'fund_requirement',
    label: 'Up to Date Fund required in current month (In Cr)',
    editable: false,
    align: 'center',
    filter: true,
    group: 'execution',
  },
  {
    key: 'fund_requirement_2026_09',
    label: "Fund requirement for September'26 (In Cr)",
    editable: false,
    align: 'center',
    filter: true,
    group: 'execution',
  },
  {
    key: 'fund_requirement_2026_10',
    label: "Fund requirement for October'26 (In Cr)",
    editable: false,
    align: 'center',
    filter: true,
    group: 'execution',
  },
  {
    key: 'fund_requirement_2026_11',
    label: "Fund requirement for November'26 (In Cr)",
    editable: false,
    align: 'center',
    filter: true,
    group: 'execution',
  },
  {
    key: 'fund_requirement_2026_12',
    label: "Fund requirement for December'26 (In Cr)",
    editable: false,
    align: 'center',
    filter: true,
    group: 'execution',
  },
];

@Component({
  selector: 'app-reports-projects',
  imports: [
    FormsModule,
    Spinner,
    Btn,
    ProjectActivityLog,
    ProjectProgressions,
    ProjectFinancialReports,
    ProjectFinancialForecasts,
    ProjectLifecycle,
    ProjectMetadataFields,
    ReportsDataTabs,
  ],
  templateUrl: './reports-projects.component.html',
  styleUrl: './reports-projects.component.scss',
})
export class ReportsProjectsComponent implements OnInit, OnDestroy {
  private readonly api = inject(ReportsApiService);
  private readonly route = inject(ActivatedRoute);
  private readonly router = inject(Router);
  private readonly auth = inject(AuthService);
  protected readonly files = inject(ProtectedFileService);
  private readonly columnOrder = inject(ReportsColumnOrderService);
  private readonly scope = inject(DistrictScopeService);
  private readonly reloadOnScope = effect(() => {
    this.scope.revision();
    untracked(() => {
      this.loadFacets();
      this.load();
    });
  });

  protected readonly columns = computed(() => this.columnOrder.order('projects', EXCEL_COLUMNS));
  protected readonly createFields = EXCEL_COLUMNS.filter((col) => col.editable);
  protected readonly editFields = EXCEL_COLUMNS.filter((col) => col.editable);
  protected readonly pageSize = PAGE_SIZE;
  protected readonly isAdmin = this.auth.isAdmin();
  protected district = '';
  protected focusId = '';
  protected q = '';
  protected searchInput = '';
  protected page = 1;
  protected pageInput = 1;
  protected sort = '';
  protected dir: 'asc' | 'desc' = 'asc';
  protected columnFilters: Record<string, string> = {};
  protected openFilter: string | null = null;
  protected filterSearch = '';
  protected filterPos = { top: 0, left: 0 };
  protected selectedKey: string | null = null;

  protected readonly loading = signal(false);
  protected readonly exporting = signal(false);
  protected readonly creating = signal(false);
  protected readonly createOpen = signal(false);
  protected readonly editOpen = signal(false);
  protected readonly editSaving = signal(false);
  protected readonly editProject = signal<ReportProject | null>(null);
  protected readonly expandedId = signal<number | null>(null);
  protected editTab: 'metadata' | 'records' | 'progress' | 'financial' | 'activity' = 'metadata';
  private readonly lifecyclePanel = viewChild(ProjectLifecycle);
  protected readonly count = signal(0);
  protected readonly rows = signal<ReportProject[]>([]);
  protected readonly districts = signal<{ name: string; count: number }[]>([]);
  protected readonly facets = signal<ProjectFacets>({});
  protected createDraft: Record<string, string> = {};
  protected createError = '';
  protected createLoaFile: File | null = null;
  protected editDraft: Record<string, string> = {};
  protected editError = '';
  protected editLoaFile: File | null = null;
  protected editLoaRemove = false;
  protected deleteConfirmOpen = false;
  protected deleteConfirmText = '';

  private lastQuery = '';
  private searchTimer: ReturnType<typeof setTimeout> | null = null;

  protected get pageCount(): number {
    return Math.max(1, Math.ceil(this.count() / PAGE_SIZE));
  }

  protected get sheetTitle(): string {
    if (this.focusId) {
      const row = this.rows()[0];
      return row?.project_name || 'Opened record';
    }
    const names = this.district.split(MULTI_SEP).filter(Boolean);
    if (!names.length) {
      return 'Project';
    }
    if (names.length === 1) {
      return `District - ${names[0]}`;
    }
    return `${names.length} districts`;
  }

  protected get rangeLabel(): string {
    const total = this.count();
    if (!total) {
      return '0 rows';
    }
    const start = (this.page - 1) * PAGE_SIZE + 1;
    const end = Math.min(this.page * PAGE_SIZE, total);
    return `${start}–${end} of ${total}`;
  }

  protected get districtTotal(): number {
    return this.districts().reduce((sum, item) => sum + item.count, 0);
  }

  protected get filterCount(): number {
    return (
      Object.keys(this.columnFilters).length +
      (this.district ? 1 : 0) +
      (this.focusId ? 1 : 0) +
      (this.q ? 1 : 0)
    );
  }

  ngOnInit(): void {
    this.loadDistrictChips();
    this.route.queryParamMap.subscribe((params) => {
      this.focusId = params.get('id') ?? '';
      this.district = params.get('district') ?? '';
      this.q = params.get('q') ?? '';
      this.searchInput = this.q;
      this.page = Math.max(1, Number(params.get('page') || 1) || 1);
      this.pageInput = this.page;
      this.sort = params.get('sort') ?? '';
      this.dir = params.get('dir') === 'desc' ? 'desc' : 'asc';
      const nextFilters: Record<string, string> = {};
      for (const key of FILTER_KEYS) {
        if (params.has(key)) {
          nextFilters[key] = params.get(key) ?? '';
        }
      }
      this.columnFilters = nextFilters;
      this.loadFacets();
      this.load();
    });
  }

  ngOnDestroy(): void {
    if (this.searchTimer) {
      clearTimeout(this.searchTimer);
    }
  }

  protected onSearchInput(): void {
    if (this.searchTimer) {
      clearTimeout(this.searchTimer);
    }
    this.searchTimer = setTimeout(() => this.commitSearch(), 300);
  }

  protected commitSearch(): void {
    if (this.searchTimer) {
      clearTimeout(this.searchTimer);
      this.searchTimer = null;
    }
    const next = this.searchInput.trim();
    if (next === this.q) {
      return;
    }
    this.q = next;
    this.focusId = '';
    this.page = 1;
    this.writeQuery();
  }

  protected clearSearch(): void {
    this.searchInput = '';
    this.commitSearch();
  }

  @HostListener('document:click')
  protected closeMenus(): void {
    this.openFilter = null;
  }

  @HostListener('document:keydown.escape')
  protected onEscape(): void {
    if (this.lifecyclePanel()?.closeTopOverlay()) {
      return;
    }
    if (this.createOpen()) {
      this.closeCreate();
      return;
    }
    if (this.editOpen()) {
      this.closeEdit();
      return;
    }
    this.openFilter = null;
  }

  protected toggleDistrict(name: string): void {
    this.focusId = '';
    this.page = 1;
    if (!name) {
      this.district = '';
      this.writeQuery();
      return;
    }
    const current = this.district.split(MULTI_SEP).filter(Boolean);
    const next = current.includes(name)
      ? current.filter((item) => item !== name)
      : [...current, name];
    this.district = next.join(MULTI_SEP);
    this.writeQuery();
  }

  protected toggleFilter(key: string, event: Event): void {
    event.stopPropagation();
    this.filterSearch = '';
    if (this.openFilter === key) {
      this.openFilter = null;
      return;
    }
    this.placeFilterMenu(event);
    this.openFilter = key;
  }

  protected keepFilterOpen(event: Event): void {
    event.stopPropagation();
  }

  protected facetOptions(key: string): string[] {
    const search = this.filterSearch.trim().toLowerCase();
    const source =
      key === 'district' && this.districts().length
        ? this.districts().map((item) => item.name)
        : this.facets()[key] || [];
    return source
      .filter((value) => {
        const label = value === '' ? '(blanks)' : value;
        return !search || label.toLowerCase().includes(search);
      })
      .sort((a, b) => {
        if (a === '' && b !== '') {
          return -1;
        }
        if (b === '' && a !== '') {
          return 1;
        }
        return compareMixedText(a, b);
      });
  }

  protected isDistrictChipActive(name: string): boolean {
    return this.district.split(MULTI_SEP).includes(name);
  }

  protected isFiltered(key: string): boolean {
    if (key === 'district') {
      return !!this.district;
    }
    return Object.prototype.hasOwnProperty.call(this.columnFilters, key);
  }

  protected isFilterValueActive(key: string, value: string): boolean {
    const encoded = value === '' ? BLANK : value;
    if (key === 'district') {
      return this.district.split(MULTI_SEP).includes(value);
    }
    const raw = this.columnFilters[key];
    if (raw === undefined) {
      return false;
    }
    return raw.split(MULTI_SEP).includes(encoded);
  }

  protected matchingCount(key: string): number {
    return this.filterSearch.trim() ? this.facetOptions(key).length : 0;
  }

  protected selectMatching(key: string): void {
    const values = this.facetOptions(key);
    if (!values.length) {
      return;
    }
    if (key === 'district') {
      this.district = values.filter((value) => value).join(MULTI_SEP);
      this.page = 1;
      this.writeQuery();
      return;
    }
    this.columnFilters[key] = values.map((value) => (value === '' ? BLANK : value)).join(MULTI_SEP);
    this.page = 1;
    this.writeQuery();
  }

  protected toggleColumnFilter(key: string, value: string): void {
    this.focusId = '';
    const encoded = value === '' ? BLANK : value;
    if (key === 'district') {
      const current = this.district.split(MULTI_SEP).filter(Boolean);
      const next = current.includes(value)
        ? current.filter((item) => item !== value)
        : [...current, value];
      this.district = next.join(MULTI_SEP);
      this.page = 1;
      this.writeQuery();
      return;
    }
    const current = this.columnFilters[key] ? this.columnFilters[key].split(MULTI_SEP) : [];
    const next = current.includes(encoded)
      ? current.filter((item) => item !== encoded)
      : [...current, encoded];
    if (!next.length) {
      delete this.columnFilters[key];
    } else {
      this.columnFilters[key] = next.join(MULTI_SEP);
    }
    this.page = 1;
    this.writeQuery();
  }

  protected applyColumnFilter(key: string, value: string | null): void {
    this.focusId = '';
    if (key === 'district') {
      this.district = '';
      this.page = 1;
      this.writeQuery();
      return;
    }
    if (value === null) {
      delete this.columnFilters[key];
    }
    this.page = 1;
    this.writeQuery();
  }

  protected sortBy(key: string, dir: 'asc' | 'desc'): void {
    this.sort = key;
    this.dir = dir;
    this.openFilter = null;
    this.writeQuery();
  }

  protected selectCell(row: ReportProject, col: ExcelColumn, event: Event): void {
    event.stopPropagation();
    this.openFilter = null;
    this.selectedKey = `${row.id}:${col.key}`;
  }

  protected isSelected(row: ReportProject, col: ExcelColumn): boolean {
    return this.selectedKey === `${row.id}:${col.key}`;
  }

  protected isRowSelected(row: ReportProject): boolean {
    return (
      !!this.selectedKey?.startsWith(`${row.id}:`) ||
      this.editProject()?.id === row.id ||
      this.expandedId() === row.id
    );
  }

  protected isExpanded(row: ReportProject): boolean {
    return this.expandedId() === row.id;
  }

  protected toggleExpand(row: ReportProject, event: Event): void {
    event.stopPropagation();
    event.preventDefault();
    this.openFilter = null;
    this.expandedId.update((id) => (id === row.id ? null : row.id));
  }

  protected refreshRow(row: ReportProject): void {
    this.api.projects({ id: row.id, limit: 1 }).subscribe({
      next: (res) => {
        const updated = res.projects[0];
        if (!updated) {
          return;
        }
        const next = { ...updated, sl_no: row.sl_no };
        this.rows.update((rows) => rows.map((item) => (item.id === row.id ? next : item)));
        const editing = this.editProject();
        if (editing?.id === next.id) {
          this.editProject.set(next);
          this.fillEditDraft(next);
        }
      },
    });
  }

  protected openMetadataModule(kind: string): void {
    const seed: Record<string, string> = {};
    for (const [moduleKey, metaKey] of Object.entries(LIFECYCLE_META_SEED[kind] || {})) {
      seed[moduleKey] = this.editDraft[metaKey] || '';
    }
    this.lifecyclePanel()?.openLinkedModule(kind, seed);
  }

  protected pctWidth(row: ReportProject, key: string): string {
    const raw = String(this.cell(row, key) ?? '').replace('%', '');
    const n = Number(raw);
    if (!Number.isFinite(n) || n <= 0) {
      return '0%';
    }
    return `${Math.min(100, n)}%`;
  }

  protected clearAll(): void {
    this.district = '';
    this.focusId = '';
    this.q = '';
    this.searchInput = '';
    this.columnFilters = {};
    this.sort = '';
    this.page = 1;
    this.writeQuery();
  }

  protected cell(row: ReportProject, key: string): string | number {
    return (row as unknown as Record<string, string | number | undefined>)[key] ?? '';
  }

  protected hasGpsMap(row: ReportProject): boolean {
    return !!resolveMapCoords(row.latitude, row.longitude, row.gps_location);
  }

  protected openGpsMap(row: ReportProject, event: Event): void {
    event.preventDefault();
    event.stopPropagation();
    const coords = resolveMapCoords(row.latitude, row.longitude, row.gps_location);
    if (!coords) {
      return;
    }
    openGoogleMapDialog(coords.latitude, coords.longitude, row.location || '');
  }

  protected facetLabel(value: string): string {
    return value === '' ? '(Blanks)' : value;
  }

  protected prevPage(): void {
    if (this.page > 1) {
      this.page -= 1;
      this.writeQuery();
    }
  }

  protected nextPage(): void {
    if (this.page < this.pageCount) {
      this.page += 1;
      this.writeQuery();
    }
  }

  protected goToPage(): void {
    const page = Math.min(this.pageCount, Math.max(1, Number(this.pageInput) || 1));
    this.page = page;
    this.pageInput = page;
    this.writeQuery();
  }

  protected loaFileUrl(row: ReportProject | null | undefined): string {
    return row?.loa_issued_file_url || '';
  }

  protected onCreateLoaFile(file: File | null): void {
    this.createLoaFile = file;
  }

  protected onEditLoaPicked(file: File | null): void {
    this.editLoaFile = file;
    this.editLoaRemove = false;
  }

  protected onEditLoaFile(event: Event): void {
    const input = event.target as HTMLInputElement;
    this.onEditLoaPicked(input.files?.[0] ?? null);
  }

  protected clearEditLoaFile(): void {
    this.editLoaFile = null;
    this.editLoaRemove = true;
  }

  private revisedCommentsMissing(draft: Record<string, string>): boolean {
    return !!(draft['revised_aa_amount'] || '').trim() && !(draft['revised_aa_comments'] || '').trim();
  }

  private fillEditDraft(row: ReportProject): void {
    const next: Record<string, string> = {};
    for (const col of this.editFields) {
      if (FILE_FIELD_KEYS.has(col.key)) {
        continue;
      }
      const value = String(this.cell(row, col.key) ?? '');
      next[col.key] = isDateField(col.key) ? toDateInputValue(value) : value;
    }
    this.editDraft = next;
  }

  protected openStages(row: ReportProject, event?: Event): void {
    event?.stopPropagation();
    event?.preventDefault();
    this.router.navigate(['/reports/districts', row.id, 'stages']);
  }

  protected openRecord(row: ReportProject, event?: Event): void {
    event?.stopPropagation();
    event?.preventDefault();
    this.openFilter = null;
    this.createOpen.set(false);
    this.editError = '';
    this.editLoaFile = null;
    this.editLoaRemove = false;
    this.editProject.set(row);
    this.fillEditDraft(row);
    this.selectedKey = `${row.id}:project_name`;
    this.editTab = 'metadata';
    this.editOpen.set(true);
  }

  protected closeEdit(): void {
    if (this.editSaving()) {
      return;
    }
    this.editOpen.set(false);
    this.editTab = 'metadata';
    this.editProject.set(null);
    this.editDraft = {};
    this.editError = '';
    this.editLoaFile = null;
    this.editLoaRemove = false;
    this.deleteConfirmOpen = false;
    this.deleteConfirmText = '';
  }

  protected saveEdit(): void {
    const project = this.editProject();
    if (!this.isAdmin || !project || this.editSaving()) {
      return;
    }
    const changes = this.editFields.filter((col) => {
      if (FILE_FIELD_KEYS.has(col.key)) {
        return false;
      }
      const current = String(this.cell(project, col.key) ?? '');
      const next = this.editDraft[col.key] ?? '';
      if (isDateField(col.key)) {
        return next !== toDateInputValue(current);
      }
      return next !== current;
    });
    if (
      changes.some((col) => col.key === 'revised_aa_amount' || col.key === 'revised_aa_comments') &&
      this.revisedCommentsMissing(this.editDraft)
    ) {
      this.editError = 'Revised A.A. comments are required when a revised amount is entered';
      return;
    }
    const ops = changes.map((col) =>
      this.api.updateProject(
        project.id,
        String(col.key),
        this.editDraft[col.key] ?? '',
        project.sl_no,
      ),
    );
    if (this.editLoaRemove && !this.editLoaFile) {
      ops.push(this.api.deleteLoaFile(project.id));
    }
    if (this.editLoaFile) {
      ops.push(this.api.uploadLoaFile(project.id, this.editLoaFile));
    }
    if (!ops.length) {
      this.closeEdit();
      return;
    }
    this.editSaving.set(true);
    this.editError = '';
    forkJoin(ops).subscribe({
      next: (results) => {
        const updated = results[results.length - 1]?.project ?? project;
        this.rows.update((rows) =>
          rows.map((item) =>
            item.id === project.id ? { ...updated, sl_no: project.sl_no } : item,
          ),
        );
        this.editSaving.set(false);
        this.editOpen.set(false);
        this.editProject.set(null);
        this.editDraft = {};
        this.editLoaFile = null;
        this.editLoaRemove = false;
        this.loadFacets();
        this.loadDistrictChips();
      },
      error: (err) => {
        this.editSaving.set(false);
        this.editError = err?.error?.error || 'Could not save changes.';
      },
    });
  }

  protected openDelete(): void {
    if (!this.isAdmin || this.editSaving() || !this.editProject()) {
      return;
    }
    this.deleteConfirmText = '';
    this.editError = '';
    this.deleteConfirmOpen = true;
  }

  protected cancelDelete(): void {
    if (this.editSaving()) {
      return;
    }
    this.deleteConfirmOpen = false;
    this.deleteConfirmText = '';
  }

  protected deleteProject(): void {
    const project = this.editProject();
    if (!this.isAdmin || !project || this.editSaving()) {
      return;
    }
    if (this.deleteConfirmText.trim().toUpperCase() !== 'DELETE') {
      this.editError = 'Type DELETE to confirm removing this project.';
      return;
    }
    this.editSaving.set(true);
    this.editError = '';
    this.api.deleteProject(project.id).subscribe({
      next: () => {
        this.editSaving.set(false);
        this.deleteConfirmOpen = false;
        this.deleteConfirmText = '';
        this.editOpen.set(false);
        this.editProject.set(null);
        this.editDraft = {};
        this.editLoaFile = null;
        this.editLoaRemove = false;
        if (this.focusId && Number(this.focusId) === project.id) {
          this.router.navigate([], {
            relativeTo: this.route,
            queryParams: { id: null },
            queryParamsHandling: 'merge',
          });
        } else {
          this.load();
          this.loadFacets();
          this.loadDistrictChips();
        }
      },
      error: (err) => {
        this.editSaving.set(false);
        this.editError = err?.error?.error || 'Could not remove this project.';
      },
    });
  }

  protected openCreate(): void {
    if (!this.isAdmin) {
      return;
    }
    this.openFilter = null;
    this.closeEdit();
    this.createError = '';
    this.createLoaFile = null;
    this.createDraft = {};
    for (const col of this.createFields) {
      if (!FILE_FIELD_KEYS.has(col.key)) {
        this.createDraft[col.key] = '';
      }
    }
    const names = this.district.split(MULTI_SEP).filter(Boolean);
    if (names.length === 1) {
      this.createDraft['district'] = names[0];
    }
    this.createOpen.set(true);
  }

  protected closeCreate(): void {
    if (this.creating()) {
      return;
    }
    this.createOpen.set(false);
    this.createDraft = {};
    this.createError = '';
    this.createLoaFile = null;
  }

  protected saveCreate(): void {
    if (!this.isAdmin || this.creating()) {
      return;
    }
    const district = (this.createDraft['district'] || '').trim();
    const projectName = (this.createDraft['project_name'] || '').trim();
    if (!district) {
      this.createError = 'District Name is required';
      return;
    }
    if (!projectName) {
      this.createError = 'Name of Project is required';
      return;
    }
    if (this.revisedCommentsMissing(this.createDraft)) {
      this.createError = 'Revised A.A. comments are required when a revised amount is entered';
      return;
    }
    const payload: Record<string, string> = {};
    for (const col of this.createFields) {
      if (FILE_FIELD_KEYS.has(col.key)) {
        continue;
      }
      const value = (this.createDraft[col.key] ?? '').trim();
      if (value) {
        payload[col.key] = value;
      }
    }
    this.creating.set(true);
    this.createError = '';
    this.api.createProject(payload).subscribe({
      next: (res) => {
        const finish = () => {
          this.creating.set(false);
          this.createOpen.set(false);
          this.createDraft = {};
          this.createLoaFile = null;
          this.focusId = String(res.project.id);
          this.q = '';
          this.searchInput = '';
          this.district = '';
          this.columnFilters = {};
          this.sort = '';
          this.page = 1;
          this.lastQuery = '';
          this.writeQuery();
          this.loadDistrictChips();
        };
        if (!this.createLoaFile) {
          finish();
          return;
        }
        this.api.uploadLoaFile(res.project.id, this.createLoaFile).subscribe({
          next: () => finish(),
          error: (err) => {
            this.creating.set(false);
            this.createError =
              err?.error?.error || 'Project was added, but the LoA file could not be uploaded.';
          },
        });
      },
      error: (err) => {
        this.creating.set(false);
        this.createError = err?.error?.error || 'Could not add this project.';
      },
    });
  }

  protected downloadFiltered(): void {
    if (!this.filterCount || this.exporting()) {
      return;
    }
    this.exporting.set(true);
    this.api
      .exportFilteredProjects({
        id: this.focusId || undefined,
        q: this.focusId ? undefined : this.q || undefined,
        district: this.focusId ? undefined : this.district,
        sort: this.sort,
        dir: this.sort ? this.dir : undefined,
        ...(this.focusId ? {} : this.columnFilters),
      })
      .subscribe({
        next: (blob) => {
          this.api.saveBlob(blob, excelFilename('Project metadata'));
          this.exporting.set(false);
        },
        error: () => this.exporting.set(false),
      });
  }

  private placeFilterMenu(event: Event): void {
    const trigger = event.currentTarget as HTMLElement;
    const rect = trigger.getBoundingClientRect();
    const host = trigger.closest('.workbook')?.getBoundingClientRect();
    const width = 280;
    const pad = 8;
    const minLeft = (host?.left ?? pad) + pad;
    const maxLeft = Math.max(minLeft, (host?.right ?? window.innerWidth) - width - pad);
    const estimatedHeight = 320;
    let top = rect.bottom + 8;
    if (top + estimatedHeight > window.innerHeight - pad) {
      top = Math.max(pad, rect.top - estimatedHeight - 8);
    }
    this.filterPos = {
      top,
      left: Math.min(Math.max(rect.left, minLeft), maxLeft),
    };
  }

  private writeQuery(): void {
    void this.router.navigate([], {
      relativeTo: this.route,
      queryParams: {
        id: this.focusId || null,
        q: this.q || null,
        district: this.district || null,
        page: this.page > 1 ? this.page : null,
        sort: this.sort || null,
        dir: this.sort ? this.dir : null,
        ...this.columnFilters,
      },
    });
  }

  private loadDistrictChips(): void {
    this.api.filters().subscribe({
      next: (res) => {
        const items = res.districts
          .map((item) => ({ name: item.name || '', count: item.count || 0 }))
          .filter((item) => item.name)
          .sort((a, b) => a.name.localeCompare(b.name));
        this.districts.set(items);
      },
    });
  }

  private loadFacets(): void {
    this.api.facets(this.district || undefined).subscribe({
      next: (res) => this.facets.set(res),
    });
  }

  private load(): void {
    const query = JSON.stringify({
      id: this.focusId,
      q: this.q,
      district: this.district,
      page: this.page,
      sort: this.sort,
      dir: this.dir,
      filters: this.columnFilters,
    });
    if (query === this.lastQuery) {
      return;
    }
    this.lastQuery = query;
    this.loading.set(true);
    this.api
      .projects({
        id: this.focusId || undefined,
        q: this.focusId ? undefined : this.q || undefined,
        district: this.focusId ? undefined : this.district,
        sort: this.sort,
        dir: this.sort ? this.dir : undefined,
        limit: PAGE_SIZE,
        offset: this.focusId ? 0 : (this.page - 1) * PAGE_SIZE,
        ...(this.focusId ? {} : this.columnFilters),
      })
      .subscribe({
        next: (res) => {
          this.count.set(res.count);
          this.rows.set(res.projects);
          this.loading.set(false);
          if (this.focusId && res.projects.length === 1) {
            this.selectedKey = `${res.projects[0].id}:project_name`;
          }
        },
        error: () => this.loading.set(false),
      });
  }
}
