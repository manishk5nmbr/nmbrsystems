import { Component, effect, inject, input, output, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { concatMap, forkJoin, from, map, of, switchMap, toArray } from 'rxjs';
import { AuthService } from '../../../gpms-workspace/gpms-services/authService.service';
import { Btn } from '../../../../shared/components/btn/btn';
import {
  PhotoCapture,
  PhotoCaptureResult,
} from '../../../../shared/components/photo-capture/photo-capture';
import { openGoogleMapDialog } from '../../../../shared/components/photo-capture/photo-location';
import { PhotoSlideshow } from '../../../../shared/components/photo-capture/photo-slideshow';
import {
  newPhotoKey,
  photosFromRow,
  revokePhotoUrl,
  type SitePhoto,
} from '../../../../shared/components/photo-capture/site-photo';
import { Spinner } from '../../../../shared/components/spinner/spinner';
import { UploadHint } from '../../../../shared/components/upload-hint/upload-hint';
import {
  ConsultantOption,
  ConsultantTypeOption,
  EventTypeOption,
  FactTypeOption,
  UnitOption,
  IssueCategoryOption,
  LifecycleRecord,
  ProjectConsultantAllocation,
  ProjectLifecycleBundle,
  ReportsApiService,
  TenderAgencyOption,
} from '../../reports-services/reports-api.service';
import { dateInputValue, displayReportDate, isReportDateValue } from '../../reports-services/reports-date';
import { FileLimitsService } from '../../reports-services/file-limits.service';
import { ProtectedFileService } from '../../../../shared/components/protected-file/protected-file.service';
import { ProtectedSrcPipe } from '../../../../shared/components/protected-file/protected-src.pipe';
import { AsyncPipe } from '@angular/common';
import {
  applyLifecycleReuse,
  clearLifecycleReuse,
  LIFECYCLE_REUSE,
  LifecycleReusePick,
  LifecycleReusePicker,
  reusedFileKeys,
} from './lifecycle-reuse-picker.component';

export type FieldType =
  | 'text'
  | 'date'
  | 'decimal'
  | 'int'
  | 'file'
  | 'textarea'
  | 'select'
  | 'fk'
  | 'agency'
  | 'consultant_type'
  | 'consultant'
  | 'event_type'
  | 'work_type'
  | 'fact_type'
  | 'unit'
  | 'issue_category'
  | 'map';

export interface LifecycleField {
  key: string;
  label: string;
  type: FieldType;
  group: string;
  wide?: boolean;
  capture?: 'image';
  readonly?: boolean;
  options?: { value: string; label: string }[];
}

export interface LifecycleModuleDef {
  key: string;
  title: string;
  columns: { key: string; label: string }[];
  gridColumns?: { key: string; label: string }[];
  groups: { key: string; title: string }[];
  fields: LifecycleField[];
  /** Many rows — keep table + Add / Edit dialog. */
  rowGrid?: boolean;
  /** At most one row — show fields inline, prefilled (no grid / Edit click). */
  singleRecord?: boolean;
  readonly?: boolean;
}

export interface LifecycleGroupDef {
  key: string;
  title: string;
  modules: LifecycleModuleDef[];
}

interface SingleEditorState {
  row: LifecycleRecord | null;
  draft: Record<string, string>;
  files: Record<string, File | null>;
  cleared: Record<string, boolean>;
}

export const GROUPS: LifecycleGroupDef[] = [
  {
    key: 'project',
    title: 'Project',
    modules: [
      {
        key: 'project-key-facts',
        title: 'Key Facts',
        rowGrid: true,
        columns: [
          { key: 'fact_type', label: 'Fact' },
          { key: 'value', label: 'Value' },
          { key: 'unit', label: 'Unit' },
        ],
        groups: [{ key: 'fact', title: 'Key Fact' }],
        fields: [
          { key: 'fact_type_id', label: 'Fact type', type: 'fact_type', group: 'fact' },
          { key: 'value', label: 'Quantity / value', type: 'decimal', group: 'fact' },
          { key: 'unit_id', label: 'Unit', type: 'unit', group: 'fact' },
        ],
      },
      {
        key: 'project-issues',
        title: 'Project Issues',
        rowGrid: true,
        columns: [
          { key: 'issue_type', label: 'Issue type' },
          { key: 'reported_on', label: 'Reported on' },
          { key: 'responsible_department', label: 'Responsible department' },
          { key: 'resolution_status', label: 'Status' },
          { key: 'resolved_on', label: 'Resolved on' },
        ],
        groups: [
          { key: 'issue', title: 'Issue' },
          { key: 'resolution', title: 'Resolution' },
        ],
        fields: [
          {
            key: 'issue_type_id',
            label: 'Issue category',
            type: 'issue_category',
            group: 'issue',
          },
          { key: 'reported_on', label: 'Reported on', type: 'date', group: 'issue' },
          {
            key: 'responsible_department',
            label: 'Responsible department',
            type: 'select',
            group: 'issue',
            options: [
              { value: '', label: 'Select department' },
              { value: 'Forest Department', label: 'Forest Department' },
              { value: 'Fire Department', label: 'Fire Department' },
              { value: 'Environment Department', label: 'Environment Department' },
              { value: 'Pollution Department', label: 'Pollution Department' },
              { value: 'Other', label: 'Other' },
            ],
          },
          {
            key: 'issue_details',
            label: 'Issue details',
            type: 'textarea',
            group: 'issue',
            wide: true,
          },
          {
            key: 'resolution_status',
            label: 'Resolution status',
            type: 'select',
            group: 'resolution',
            options: [
              { value: 'OPEN', label: 'Open' },
              { value: 'IN_PROGRESS', label: 'In Progress' },
              { value: 'RESOLVED', label: 'Resolved' },
              { value: 'CLOSED', label: 'Closed' },
            ],
          },
          { key: 'resolved_on', label: 'Resolved on', type: 'date', group: 'resolution' },
          {
            key: 'resolution_remarks',
            label: 'Resolution remarks',
            type: 'textarea',
            group: 'resolution',
            wide: true,
          },
        ],
      },
    ],
  },
  {
    key: 'planning',
    title: 'Planning',
    modules: [
      {
        key: 'project-consultants',
        title: 'Project Consultants',
        rowGrid: true,
        columns: [
          { key: 'consultant_type', label: 'Consultant type' },
          { key: 'consultant_name', label: 'Consultant' },
          { key: 'date_of_appointment', label: 'Appointed' },
          { key: 'appointment_letter_no', label: 'Letter no.' },
          { key: 'appointment_letter_file', label: 'Appointment letter' },
        ],
        groups: [{ key: 'appointment', title: 'Appointment' }],
        fields: [
          {
            key: 'consultant_type_id',
            label: 'Consultant type',
            type: 'consultant_type',
            group: 'appointment',
          },
          { key: 'consultant_id', label: 'Consultant', type: 'consultant', group: 'appointment' },
          {
            key: 'date_of_appointment',
            label: 'Date of appointment',
            type: 'date',
            group: 'appointment',
          },
          {
            key: 'appointment_letter_no',
            label: 'Appointment letter no.',
            type: 'text',
            group: 'appointment',
          },
          {
            key: 'appointment_letter_file',
            label: 'Upload appointment letter',
            type: 'file',
            group: 'appointment',
            wide: true,
          },
        ],
      },
      {
        key: 'preliminary-project-details',
        title: 'Preliminary Project Report',
        singleRecord: true,
        columns: [
          { key: 'report_date', label: 'PPR date' },
          { key: 'amount', label: 'PPR amount (₹)' },
          { key: 'attachment', label: 'Attachment' },
        ],
        groups: [{ key: 'ppr', title: 'PPR' }],
        fields: [
          { key: 'report_date', label: 'PPR date', type: 'date', group: 'ppr' },
          { key: 'amount', label: 'PPR amount (₹)', type: 'decimal', group: 'ppr' },
          { key: 'attachment', label: 'PPR attachment', type: 'file', group: 'ppr', wide: true },
        ],
      },
      {
        key: 'project-dpr',
        title: 'Project DPR',
        singleRecord: true,
        columns: [
          { key: 'report_date', label: 'DPR date' },
          { key: 'amount', label: 'DPR amount (₹)' },
          { key: 'attachment', label: 'Attachment' },
          { key: 'drawing_attachment', label: 'Drawing' },
        ],
        groups: [{ key: 'dpr', title: 'DPR' }],
        fields: [
          { key: 'report_date', label: 'DPR date', type: 'date', group: 'dpr' },
          { key: 'amount', label: 'DPR amount (₹)', type: 'decimal', group: 'dpr' },
          { key: 'attachment', label: 'DPR attachment', type: 'file', group: 'dpr', wide: true },
          {
            key: 'drawing_attachment',
            label: 'Drawing attachment',
            type: 'file',
            group: 'dpr',
            wide: true,
          },
        ],
      },
      {
        key: 'boq-details',
        title: 'BOQ Details',
        singleRecord: true,
        columns: [
          { key: 'amount', label: 'BOQ amount (₹)' },
          { key: 'attachment', label: 'Attachment' },
        ],
        groups: [{ key: 'boq', title: 'Bill of Quantity' }],
        fields: [
          { key: 'amount', label: 'BOQ amount (₹)', type: 'decimal', group: 'boq' },
          { key: 'attachment', label: 'BOQ attachment', type: 'file', group: 'boq', wide: true },
        ],
      },
    ],
  },
  {
    key: 'approvals',
    title: 'Approvals & revisions',
    modules: [
      {
        key: 'technical-approvals',
        title: 'Technical Approval',
        singleRecord: true,
        columns: [
          { key: 'letter_no', label: 'Letter no.' },
          { key: 'approval_date', label: 'Date' },
          { key: 'amount', label: 'Amount' },
          { key: 'attachment', label: 'Attach Letter' },
          { key: 'estimate_attachment', label: 'Attach Estimate' },
        ],
        groups: [{ key: 'letter', title: 'Letter' }],
        fields: [
          { key: 'letter_no', label: 'Letter no.', type: 'text', group: 'letter' },
          { key: 'approval_date', label: 'Approval date', type: 'date', group: 'letter' },
          { key: 'amount', label: 'Approved amount', type: 'decimal', group: 'letter' },
          { key: 'attachment', label: 'Attach Letter', type: 'file', group: 'letter', wide: true },
          {
            key: 'estimate_attachment',
            label: 'Attach Estimate',
            type: 'file',
            group: 'letter',
            wide: true,
          },
        ],
      },
      {
        key: 'administrative-approvals',
        title: 'Administrative Approval',
        singleRecord: true,
        columns: [
          { key: 'letter_no', label: 'Letter no.' },
          { key: 'approval_date', label: 'Date' },
          { key: 'amount', label: 'Amount' },
          { key: 'attachment', label: 'Attachment' },
          { key: 'remarks', label: 'Remarks' },
        ],
        groups: [{ key: 'letter', title: 'Letter' }],
        fields: [
          { key: 'letter_no', label: 'Letter no.', type: 'text', group: 'letter' },
          { key: 'approval_date', label: 'Approval date', type: 'date', group: 'letter' },
          { key: 'amount', label: 'A.A. amount', type: 'decimal', group: 'letter' },
          { key: 'remarks', label: 'Remarks', type: 'textarea', group: 'letter', wide: true },
          { key: 'attachment', label: 'Attachment', type: 'file', group: 'letter', wide: true },
        ],
      },
      {
        key: 'technical-sanctions',
        title: 'Technical Sanction',
        singleRecord: true,
        columns: [
          { key: 'letter_no', label: 'Letter no.' },
          { key: 'sanction_date', label: 'Date' },
          { key: 'amount', label: 'Amount' },
          { key: 'attachment', label: 'Attach Letter' },
        ],
        groups: [{ key: 'letter', title: 'Letter' }],
        fields: [
          { key: 'letter_no', label: 'Letter no.', type: 'text', group: 'letter' },
          { key: 'sanction_date', label: 'Sanction date', type: 'date', group: 'letter' },
          { key: 'amount', label: 'Sanction amount', type: 'decimal', group: 'letter' },
          { key: 'attachment', label: 'Attach Letter', type: 'file', group: 'letter', wide: true },
        ],
      },
      {
        key: 'administrative-revisions',
        title: 'Administrative Revision',
        singleRecord: true,
        columns: [
          { key: 'letter_no', label: 'Letter no.' },
          { key: 'letter_date', label: 'Date' },
          { key: 'revised_amount', label: 'Revised amount' },
          { key: 'attachment', label: 'Attachment' },
          { key: 'remarks', label: 'Remarks' },
        ],
        groups: [{ key: 'letter', title: 'Revised A.A.' }],
        fields: [
          { key: 'letter_no', label: 'Revised letter no.', type: 'text', group: 'letter' },
          { key: 'letter_date', label: 'Letter date', type: 'date', group: 'letter' },
          { key: 'revised_amount', label: 'Revised A.A. amount', type: 'decimal', group: 'letter' },
          { key: 'remarks', label: 'Remarks', type: 'textarea', group: 'letter', wide: true },
          { key: 'attachment', label: 'Attachment', type: 'file', group: 'letter', wide: true },
        ],
      },
      {
        key: 'technical-revisions',
        title: 'Technical Revision',
        singleRecord: true,
        columns: [
          { key: 'letter_no', label: 'Letter no.' },
          { key: 'letter_date', label: 'Date' },
          { key: 'revised_amount', label: 'Revised amount' },
          { key: 'request_attachment', label: 'Requested (BMSICL)' },
          { key: 'attachment', label: 'Provided (department)' },
        ],
        groups: [{ key: 'letter', title: 'Revised sanction' }],
        fields: [
          { key: 'letter_no', label: 'Revised letter no.', type: 'text', group: 'letter' },
          { key: 'letter_date', label: 'Letter date', type: 'date', group: 'letter' },
          { key: 'revised_amount', label: 'Revised TS amount', type: 'decimal', group: 'letter' },
          {
            key: 'request_attachment',
            label: 'Letter requested from BMSICL',
            type: 'file',
            group: 'letter',
            wide: true,
          },
          {
            key: 'attachment',
            label: 'Letter provided by department',
            type: 'file',
            group: 'letter',
            wide: true,
          },
        ],
      },
      {
        key: 'project-milestones',
        title: 'Project Milestones',
        rowGrid: true,
        columns: [
          { key: 'as_on_date', label: 'As on' },
          { key: 'physical_pct', label: 'Physical %' },
          { key: 'financial_pct', label: 'Financial %' },
        ],
        gridColumns: [
          { key: 'as_on_date', label: 'As on' },
          { key: 'work_details', label: 'Work to be completed' },
          { key: 'physical_pct', label: 'Physical %' },
          { key: 'financial_pct', label: 'Financial %' },
          { key: 'expenditure_amount', label: 'Expenditure' },
        ],
        groups: [
          { key: 'work', title: 'Work' },
          { key: 'progress', title: 'Achievement' },
        ],
        fields: [
          { key: 'as_on_date', label: 'As on date', type: 'date', group: 'work' },
          {
            key: 'work_details',
            label: 'Work to be completed',
            type: 'textarea',
            group: 'work',
            wide: true,
          },
          {
            key: 'physical_pct',
            label: 'Physical achievement %',
            type: 'decimal',
            group: 'progress',
          },
          {
            key: 'financial_pct',
            label: 'Financial achievement %',
            type: 'decimal',
            group: 'progress',
          },
          {
            key: 'expenditure_amount',
            label: 'Expenditure amount',
            type: 'decimal',
            group: 'progress',
          },
        ],
      },
    ],
  },
  {
    key: 'tender',
    title: 'Tender & agreement',
    modules: [
      {
        key: 'tender-details',
        title: 'Tender Details',
        singleRecord: true,
        columns: [
          { key: 'nit_number', label: 'NIT no.' },
          { key: 'nit_publish_date', label: 'Published' },
          { key: 'loa_attachment', label: 'LoA' },
        ],
        groups: [
          { key: 'nit', title: 'NIT' },
          { key: 'eval', title: 'Evaluation' },
          { key: 'loa', title: 'Letter of Acceptance' },
        ],
        fields: [
          { key: 'nit_number', label: 'NIT number', type: 'text', group: 'nit' },
          { key: 'nit_date', label: 'NIT date', type: 'date', group: 'nit' },
          { key: 'nit_group', label: 'NIT group', type: 'text', group: 'nit' },
          { key: 'nit_publish_date', label: 'Publish date', type: 'date', group: 'nit' },
          { key: 'nit_remarks', label: 'NIT remarks', type: 'textarea', group: 'nit', wide: true },
          {
            key: 'nit_iprd_attachment',
            label: 'NIT on IPRD letter',
            type: 'file',
            group: 'nit',
            wide: true,
          },
          {
            key: 'nit_newspaper_attachment',
            label: 'NIT on newspaper',
            type: 'file',
            group: 'nit',
            wide: true,
          },
          {
            key: 'nit_cgm_attachment',
            label: 'NIT signed by CGM',
            type: 'file',
            group: 'nit',
            wide: true,
          },
          {
            key: 'technical_evaluation_completed',
            label: 'Technical evaluation completed',
            type: 'date',
            group: 'eval',
          },
          {
            key: 'tender_evaluation_remarks',
            label: 'Tender evaluation remarks',
            type: 'textarea',
            group: 'eval',
            wide: true,
          },
          {
            key: 'financial_bid_completed',
            label: 'Financial bid completed on',
            type: 'date',
            group: 'eval',
          },
          {
            key: 'financial_bid_remarks',
            label: 'Financial bid remarks',
            type: 'textarea',
            group: 'eval',
            wide: true,
          },
          {
            key: 'evaluation_attachment',
            label: 'Tender evaluation report / document',
            type: 'file',
            group: 'eval',
            wide: true,
          },
          {
            key: 'loa_issued',
            label: 'LoA issued',
            type: 'select',
            group: 'loa',
            options: [
              { value: '', label: 'Select' },
              { value: 'Yes', label: 'Yes' },
              { value: 'No', label: 'No' },
            ],
          },
          { key: 'loa_issue_date', label: 'LoA date', type: 'date', group: 'loa' },
          {
            key: 'loa_attachment',
            label: 'LoA attachment',
            type: 'file',
            group: 'loa',
            wide: true,
          },
        ],
      },
      {
        key: 'project-agreements',
        title: 'Project Agreements',
        singleRecord: true,
        columns: [
          { key: 'agency_name', label: 'Agency' },
          { key: 'agreement_date', label: 'Agreement date' },
          { key: 'agreement_amount', label: 'Agreement amount (₹)' },
          { key: 'completion_date', label: 'Completion date' },
          { key: 'actual_completion_date', label: 'Actual completion' },
        ],
        groups: [
          { key: 'agreement', title: 'Agency & agreement' },
          { key: 'schedule', title: 'Schedule' },
          { key: 'security', title: 'Security deposit' },
          { key: 'work', title: 'Work order' },
        ],
        fields: [
          {
            key: 'agency_id',
            label: 'Name of agency',
            type: 'agency',
            group: 'agreement',
            wide: true,
          },
          {
            key: 'agency_registration_number',
            label: 'Agency registration no.',
            type: 'text',
            group: 'agreement',
            readonly: true,
          },
          {
            key: 'agency_registration_valid_to',
            label: 'Registration maturity date',
            type: 'text',
            group: 'agreement',
            readonly: true,
          },
          { key: 'agreement_date', label: 'Agreement date', type: 'date', group: 'agreement' },
          {
            key: 'agreement_amount',
            label: 'Agreement amount (₹)',
            type: 'decimal',
            group: 'agreement',
          },
          {
            key: 'agreement_attachment',
            label: 'Agreement copy',
            type: 'file',
            group: 'agreement',
            wide: true,
          },
          {
            key: 'agreement_amount_comments',
            label: 'Agreement amount comments',
            type: 'textarea',
            group: 'agreement',
            wide: true,
          },
          {
            key: 'agency_notes',
            label: 'Agency notes',
            type: 'textarea',
            group: 'agreement',
            wide: true,
          },
          {
            key: 'bid_check',
            label: 'Bid check',
            type: 'select',
            group: 'agreement',
            options: [
              { value: '', label: 'Select' },
              { value: 'SBD', label: 'SBD' },
              { value: 'Others', label: 'Others' },
            ],
          },
          {
            key: 'bid_check_remarks',
            label: 'Bid check remarks',
            type: 'textarea',
            group: 'agreement',
            wide: true,
          },
          {
            key: 'start_date',
            label: 'Start Date as per agreement',
            type: 'date',
            group: 'schedule',
          },
          { key: 'duration_months', label: 'Duration (in month)', type: 'int', group: 'schedule' },
          {
            key: 'completion_date',
            label: 'Date of Completion as per agreement',
            type: 'date',
            group: 'schedule',
          },
          {
            key: 'actual_completion_date',
            label: 'Actual Date of Completion',
            type: 'date',
            group: 'schedule',
          },
          {
            key: 'security_deposit_amount',
            label: 'Deposit amount',
            type: 'decimal',
            group: 'security',
          },
          {
            key: 'mode_of_deposit',
            label: 'Mode of deposit',
            type: 'select',
            group: 'security',
            options: [
              { value: '', label: 'Select' },
              { value: 'Online', label: 'Online' },
              { value: 'BG', label: 'BG' },
            ],
          },
          {
            key: 'bg_maturity_date',
            label: 'BG maturity date',
            type: 'date',
            group: 'security',
          },
          {
            key: 'security_deposit_doc_no',
            label: 'Document no.',
            type: 'text',
            group: 'security',
          },
          {
            key: 'security_deposit_returned_on',
            label: 'Returned on',
            type: 'date',
            group: 'security',
          },
          {
            key: 'security_deposit_attachment',
            label: 'Deposit document',
            type: 'file',
            group: 'security',
            wide: true,
          },
          { key: 'work_order_no', label: 'Work order no.', type: 'text', group: 'work' },
          { key: 'work_order_date', label: 'Work order date', type: 'date', group: 'work' },
          {
            key: 'work_order_attachment',
            label: 'Work order copy',
            type: 'file',
            group: 'work',
            wide: true,
          },
        ],
      },
      {
        key: 'supplementary-details',
        title: 'Supplementary Agreement',
        singleRecord: true,
        columns: [
          { key: 'letter_no', label: 'Letter no.' },
          { key: 'letter_date', label: 'Date' },
          { key: 'expected_completion', label: 'Expected completion' },
          { key: 'attachment', label: 'Attachment' },
        ],
        groups: [
          { key: 'letter', title: 'Supplementary agreement' },
          { key: 'time', title: 'Time' },
        ],
        fields: [
          { key: 'letter_no', label: 'Letter no.', type: 'text', group: 'letter' },
          { key: 'letter_date', label: 'Letter date', type: 'date', group: 'letter' },
          { key: 'attachment', label: 'Attachment', type: 'file', group: 'letter', wide: true },
          { key: 'expected_completion', label: 'Expected completion', type: 'date', group: 'time' },
          { key: 'extension_till', label: 'Extension granted till', type: 'date', group: 'time' },
        ],
      },
    ],
  },
  {
    key: 'progress',
    title: 'Progress',
    modules: [
      {
        key: 'physical-progress-work',
        title: 'Physical progress of work',
        rowGrid: true,
        columns: [
          { key: 'report_date', label: 'Report date' },
          { key: 'block_name', label: 'Block/Building Name' },
          { key: 'work_type', label: 'Work type' },
          { key: 'progress_percent', label: 'Progress %' },
          { key: 'photos', label: 'Photos' },
        ],
        gridColumns: [
          { key: 'report_date', label: 'Report date' },
          { key: 'block_name', label: 'Block' },
          { key: 'work_type', label: 'Work type' },
          { key: 'progress_percent', label: 'Progress %' },
          { key: 'progress_remarks', label: 'Remarks' },
          { key: 'photos', label: 'Photos' },
          { key: 'created_by', label: 'Created by' },
          { key: 'created_on', label: 'Created on' },
        ],
        groups: [{ key: 'report', title: 'Progress of work' }],
        fields: [
          { key: 'report_date', label: 'Report date', type: 'date', group: 'report' },
          { key: 'block_name', label: 'Block/Building Name', type: 'text', group: 'report' },
          { key: 'work_type_id', label: 'Work type', type: 'work_type', group: 'report' },
          { key: 'progress_percent', label: 'Progress %', type: 'decimal', group: 'report' },
          {
            key: 'progress_remarks',
            label: 'Progress remarks',
            type: 'textarea',
            group: 'report',
            wide: true,
          },
          {
            key: 'photo',
            label: 'Photos',
            type: 'file',
            group: 'report',
            wide: true,
            capture: 'image',
          },
        ],
      },
      {
        key: 'physical-progress',
        title: 'Physical Progress',
        rowGrid: true,
        columns: [
          { key: 'report_date', label: 'Report date' },
          { key: 'physical_pct', label: 'Physical %' },
          { key: 'photos', label: 'Photos' },
        ],
        gridColumns: [
          { key: 'report_date', label: 'Report date' },
          { key: 'physical_pct', label: 'Physical %' },
          { key: 'remarks', label: 'Current Status' },
          { key: 'update_remarks', label: 'Remarks' },
          { key: 'photos', label: 'Photos' },
          { key: 'address', label: 'Address' },
          { key: 'map_url', label: 'Google Map' },
          { key: 'latitude', label: 'Latitude' },
          { key: 'longitude', label: 'Longitude' },
        ],
        groups: [
          { key: 'report', title: 'Report' },
          { key: 'site', title: 'Site' },
        ],
        fields: [
          { key: 'report_date', label: 'Report date', type: 'date', group: 'report' },
          { key: 'physical_pct', label: 'Physical progress %', type: 'decimal', group: 'report' },
          {
            key: 'remarks',
            label: 'Current Status',
            type: 'textarea',
            group: 'report',
            wide: true,
          },
          {
            key: 'photo',
            label: 'Photo',
            type: 'file',
            group: 'site',
            wide: true,
            capture: 'image',
          },
          { key: 'latitude', label: 'Latitude', type: 'decimal', group: 'site' },
          { key: 'longitude', label: 'Longitude', type: 'decimal', group: 'site' },
          { key: 'address', label: 'Address', type: 'textarea', group: 'site', wide: true },
          { key: 'map_url', label: 'Google Map', type: 'map', group: 'site', wide: true },
          {
            key: 'update_remarks',
            label: 'Remarks',
            type: 'textarea',
            group: 'site',
            wide: true,
          },
        ],
      },
      {
        key: 'financial-progress',
        title: 'Financial Progress',
        rowGrid: true,
        columns: [
          { key: 'report_date', label: 'Report date' },
          { key: 'financial_pct', label: 'Financial %' },
        ],
        gridColumns: [
          { key: 'report_date', label: 'Report date' },
          { key: 'financial_pct', label: 'Financial %' },
          { key: 'remarks', label: 'Remarks' },
          { key: 'update_remarks', label: 'Update remarks' },
        ],
        groups: [{ key: 'report', title: 'Report' }],
        fields: [
          { key: 'report_date', label: 'Report date', type: 'date', group: 'report' },
          { key: 'financial_pct', label: 'Financial progress %', type: 'decimal', group: 'report' },
          {
            key: 'remarks',
            label: 'Progress remarks',
            type: 'textarea',
            group: 'report',
            wide: true,
          },
          {
            key: 'update_remarks',
            label: 'Update remarks',
            type: 'textarea',
            group: 'report',
            wide: true,
          },
        ],
      },
      {
        key: 'extension-of-time',
        title: 'Extension of Time',
        rowGrid: true,
        columns: [
          { key: 'extension_granted', label: 'Granted' },
          { key: 'extension_days', label: 'Extension (days)' },
          { key: 'expected_completion_date', label: 'Expected completion' },
          { key: 'reason', label: 'Reason' },
        ],
        groups: [{ key: 'eot', title: 'Extension of time' }],
        fields: [
          {
            key: 'extension_granted',
            label: 'Extension of time granted',
            type: 'select',
            group: 'eot',
            options: [
              { value: '', label: 'Select' },
              { value: 'Yes', label: 'Yes' },
              { value: 'No', label: 'No' },
            ],
          },
          { key: 'extension_days', label: 'Extension period (days)', type: 'int', group: 'eot' },
          {
            key: 'expected_completion_date',
            label: 'Expected date of completion',
            type: 'date',
            group: 'eot',
          },
          {
            key: 'reason',
            label: 'Reason for extension',
            type: 'textarea',
            group: 'eot',
            wide: true,
          },
        ],
      },
      {
        key: 'financial-projections',
        title: 'Expenditure Projection',
        rowGrid: true,
        columns: [
          { key: 'as_on_date', label: 'As on date' },
          { key: 'assumed_expenditure_amount', label: 'Assumed expenditure (₹)' },
          { key: 'actual_expenditure_amount', label: 'Actual expenditure (₹)' },
          { key: 'difference_amount', label: 'Required / difference (₹)' },
        ],
        groups: [{ key: 'projection', title: 'Monthly projection' }],
        fields: [
          { key: 'as_on_date', label: 'As on date', type: 'date', group: 'projection' },
          {
            key: 'assumed_expenditure_amount',
            label: 'Assumed expenditure (₹)',
            type: 'decimal',
            group: 'projection',
          },
          {
            key: 'actual_expenditure_amount',
            label: 'Actual expenditure (₹)',
            type: 'decimal',
            group: 'projection',
          },
          {
            key: 'difference_amount',
            label: 'Required / difference (₹)',
            type: 'decimal',
            group: 'projection',
            readonly: true,
          },
        ],
      },
      {
        key: 'project-events',
        title: 'Project Key Events',
        rowGrid: true,
        columns: [
          { key: 'event_type', label: 'Event type' },
          { key: 'event_completed', label: 'Completed' },
          { key: 'event_date', label: 'Event date' },
          { key: 'images', label: 'Images' },
          { key: 'attachment', label: 'PDF' },
        ],
        groups: [{ key: 'event', title: 'Event' }],
        fields: [
          { key: 'event_type_id', label: 'Event type', type: 'event_type', group: 'event' },
          {
            key: 'event_completed',
            label: 'Event completed',
            type: 'select',
            group: 'event',
            options: [
              { value: 'false', label: 'No' },
              { value: 'true', label: 'Yes' },
            ],
          },
          { key: 'event_date', label: 'Event date', type: 'date', group: 'event' },
          {
            key: 'images',
            label: 'Event images',
            type: 'file',
            capture: 'image',
            group: 'event',
            wide: true,
          },
          {
            key: 'attachment',
            label: 'Utilization certificate (PDF)',
            type: 'file',
            group: 'event',
            wide: true,
          },
        ],
      },
    ],
  },
  {
    key: 'bills',
    title: 'Bills & payments',
    modules: [
      {
        key: 'project-bills',
        title: 'Project Bills',
        rowGrid: true,
        columns: [
          { key: 'ra_bill_number', label: 'RA bill' },
          { key: 'ra_bill_date', label: 'Bill date' },
          { key: 'amount_with_gst', label: 'Amount with GST' },
          { key: 'attachment', label: 'Attachment' },
        ],
        groups: [
          { key: 'identity', title: 'Bill' },
          { key: 'amounts', title: 'Amounts' },
        ],
        fields: [
          { key: 'ra_bill_number', label: 'RA bill number', type: 'text', group: 'identity' },
          { key: 'ra_bill_date', label: 'RA bill date', type: 'date', group: 'identity' },
          { key: 'submitted_date', label: 'Date submitted', type: 'date', group: 'identity' },
          {
            key: 'attachment',
            label: 'RA bill detail',
            type: 'file',
            group: 'identity',
            wide: true,
          },
          {
            key: 'amount_submitted_hq',
            label: 'Amount submitted at HQ',
            type: 'decimal',
            group: 'amounts',
          },
          { key: 'basic_amount', label: 'Basic amount', type: 'decimal', group: 'amounts' },
          { key: 'gst_percent', label: 'GST %', type: 'decimal', group: 'amounts' },
          { key: 'gst_amount', label: 'GST amount', type: 'decimal', group: 'amounts' },
          {
            key: 'amount_with_gst',
            label: 'Bill amount with GST',
            type: 'decimal',
            group: 'amounts',
          },
          { key: 'remarks', label: 'Remarks', type: 'textarea', group: 'identity', wide: true },
        ],
      },
      {
        key: 'project-bill-payments',
        title: 'Bill Payments',
        rowGrid: true,
        columns: [
          { key: 'ra_bill_number', label: 'RA bill' },
          { key: 'payment_date', label: 'Paid on' },
          { key: 'amount_paid', label: 'Amount paid' },
        ],
        groups: [
          { key: 'bill', title: 'Bill' },
          { key: 'gross', title: 'Gross' },
          { key: 'it', title: 'IT TDS' },
          { key: 'gst', title: 'GST TDS' },
          { key: 'other', title: 'Other adjustments' },
          { key: 'centage', title: 'Centage' },
          { key: 'payment', title: 'Payment' },
        ],
        fields: [
          { key: 'bill_id', label: 'Project bill', type: 'fk', group: 'bill', wide: true },
          { key: 'ra_bill_number', label: 'RA bill number', type: 'text', group: 'bill' },
          { key: 'gross_amount', label: 'Gross amount', type: 'decimal', group: 'gross' },
          { key: 'it_tds_percent', label: 'IT TDS %', type: 'decimal', group: 'it' },
          { key: 'it_tds_amount', label: 'IT TDS amount', type: 'decimal', group: 'it' },
          { key: 'gst_tds_percent', label: 'GST TDS %', type: 'decimal', group: 'gst' },
          { key: 'cgst_tds_amount', label: 'CGST TDS', type: 'decimal', group: 'gst' },
          { key: 'sgst_tds_amount', label: 'SGST TDS', type: 'decimal', group: 'gst' },
          { key: 'igst_tds_amount', label: 'IGST TDS', type: 'decimal', group: 'gst' },
          { key: 'royalty', label: 'Royalty', type: 'decimal', group: 'other' },
          { key: 'seigniorage_fee', label: 'Seigniorage fee', type: 'decimal', group: 'other' },
          { key: 'escalation_bill', label: 'Escalation bill', type: 'decimal', group: 'other' },
          { key: 'penalty', label: 'Penalty', type: 'decimal', group: 'other' },
          { key: 'milestone', label: 'Milestone', type: 'text', group: 'other', wide: true },
          { key: 'centage', label: 'Centage', type: 'decimal', group: 'centage' },
          { key: 'cgst_on_centage', label: 'CGST on centage', type: 'decimal', group: 'centage' },
          { key: 'sgst_on_centage', label: 'SGST on centage', type: 'decimal', group: 'centage' },
          { key: 'total_centage', label: 'Total centage', type: 'decimal', group: 'centage' },
          { key: 'amount_paid', label: 'Amount paid', type: 'decimal', group: 'payment' },
          { key: 'payment_date', label: 'Payment date', type: 'date', group: 'payment' },
          { key: 'allotted_fund', label: 'Allotted fund', type: 'decimal', group: 'payment' },
          { key: 'balance', label: 'Balance', type: 'decimal', group: 'payment' },
        ],
      },
    ],
  },
];

export function completionFromStartAndDuration(start: string, duration: string): string {
  const months = Number(duration);
  if (!start || !/^\d{4}-\d{2}-\d{2}$/.test(start) || !Number.isInteger(months) || months < 0) {
    return '';
  }
  const [year, month, day] = start.split('-').map(Number);
  const cursor = new Date(year, month - 1, 1);
  cursor.setMonth(cursor.getMonth() + months);
  const lastDay = new Date(cursor.getFullYear(), cursor.getMonth() + 1, 0).getDate();
  const nextDay = Math.min(day, lastDay);
  const nextMonth = String(cursor.getMonth() + 1).padStart(2, '0');
  const nextDayText = String(nextDay).padStart(2, '0');
  return `${cursor.getFullYear()}-${nextMonth}-${nextDayText}`;
}

/** Assumed − actual; blank when assumed is missing or either value is invalid. */
export function projectionDifference(assumed: string | number | null | undefined, actual: string | number | null | undefined): string {
  const assumedText = String(assumed ?? '').trim();
  if (!assumedText) {
    return '';
  }
  const assumedValue = Number(assumedText.replace(/,/g, ''));
  if (!Number.isFinite(assumedValue)) {
    return '';
  }
  const actualText = String(actual ?? '').trim();
  if (!actualText) {
    return String(assumedValue);
  }
  const actualValue = Number(actualText.replace(/,/g, ''));
  if (!Number.isFinite(actualValue)) {
    return '';
  }
  const diff = assumedValue - actualValue;
  // Avoid float noise like 0.30000000000000004 for money inputs.
  return String(Math.round(diff * 100) / 100);
}

/** Client-side required-field checks before save. Returns an error message or ''. */
/** Event types (lower-case name) that take a PDF attachment; mirrors ProjectEvent.PDF_EVENT_TYPES. */
const PDF_EVENT_TYPES = ['utilization certificate'];

export function eventTakesPdf(
  eventTypeId: string | undefined,
  eventTypes: { id: number; name: string }[],
): boolean {
  const type = eventTypes.find((item) => item.id === Number(eventTypeId || 0));
  return PDF_EVENT_TYPES.includes((type?.name || '').trim().toLowerCase());
}

/** Fields shown only in some cases (e.g. the event PDF only for Utilization Certificate). */
export function isFieldVisible(
  moduleKey: string,
  fieldKey: string,
  draft: Record<string, string>,
  eventTypes: { id: number; name: string }[],
): boolean {
  if (moduleKey === 'project-events' && fieldKey === 'attachment') {
    return eventTakesPdf(draft['event_type_id'], eventTypes);
  }
  return true;
}

/** Mirror the chosen agency's registration details into the (read-only) agreement fields. */
export function withAgencyRegistration(
  draft: Record<string, string>,
  agencies: TenderAgencyOption[],
): Record<string, string> {
  const agency = agencies.find((item) => item.id === Number(draft['agency_id'] || 0));
  return {
    ...draft,
    agency_registration_number: agency?.registration_number || '',
    agency_registration_valid_to: agency?.registration_valid_to || '',
  };
}

export function validateLifecycleDraft(
  moduleKey: string,
  draft: Record<string, string>,
): string {
  const text = (key: string) => String(draft[key] ?? '').trim();
  const has = (key: string) => !!text(key);
  const amount = (key: string) => {
    const raw = text(key).replace(/,/g, '');
    if (!raw) {
      return null;
    }
    const value = Number(raw);
    return Number.isFinite(value) ? value : NaN;
  };

  if (moduleKey === 'preliminary-project-details') {
    if (!has('report_date')) {
      return 'PPR date is required';
    }
    const value = amount('amount');
    if (value == null) {
      return 'PPR amount is required';
    }
    if (!(value > 0)) {
      return 'PPR amount must be greater than zero';
    }
  }
  if (moduleKey === 'project-dpr') {
    if (!has('report_date')) {
      return 'DPR date is required';
    }
    const value = amount('amount');
    if (value == null) {
      return 'DPR amount is required';
    }
    if (!(value > 0)) {
      return 'DPR amount must be greater than zero';
    }
  }
  if (moduleKey === 'boq-details') {
    const value = amount('amount');
    if (value == null) {
      return 'BOQ amount is required';
    }
    if (!(value > 0)) {
      return 'BOQ amount must be greater than zero';
    }
  }
  if (moduleKey === 'supplementary-details') {
    if (!has('letter_no')) {
      return 'Letter no. is required';
    }
    if (!has('letter_date')) {
      return 'Letter date is required';
    }
    if (!has('expected_completion') && !has('extension_till')) {
      return 'Enter expected completion or extension granted till';
    }
  }
  if (moduleKey === 'physical-progress-work') {
    if (!has('report_date')) {
      return 'Report date is required';
    }
    if (!has('work_type_id')) {
      return 'Choose a work type';
    }
    const percent = amount('progress_percent');
    if (percent == null) {
      return 'Progress % is required';
    }
    if (percent < 0 || percent > 100) {
      return 'Progress % must be between 0 and 100';
    }
  }
  if (moduleKey === 'financial-projections') {
    if (!has('as_on_date')) {
      return 'As on date is required';
    }
    const assumed = amount('assumed_expenditure_amount');
    if (assumed == null) {
      return 'Assumed expenditure is required';
    }
    if (assumed < 0) {
      return 'Assumed expenditure cannot be negative';
    }
  }
  return '';
}

export function findModule(kind: string): LifecycleModuleDef | null {
  for (const group of GROUPS) {
    const match = group.modules.find((module) => module.key === kind);
    if (match) {
      return match;
    }
  }
  return null;
}

export function isFileColumn(module: LifecycleModuleDef, key: string): boolean {
  return module.fields.some(
    (field) => field.key === key && field.type === 'file' && field.capture !== 'image',
  );
}

function draftFromRow(
  module: LifecycleModuleDef,
  row: LifecycleRecord | null,
): Record<string, string> {
  const draft: Record<string, string> = {};
  for (const field of module.fields) {
    if (!row) {
      draft[field.key] = '';
      continue;
    }
    const value = row[field.key];
    draft[field.key] =
      field.type === 'date' ? dateInputValue(value) : value == null ? '' : String(value);
  }
  return draft;
}

function applySeedToDraft(
  module: LifecycleModuleDef,
  current: Record<string, string>,
  seed: Record<string, string>,
  agencies: TenderAgencyOption[],
): Record<string, string> {
  const next = { ...current };
  for (const field of module.fields) {
    if (seed[field.key]) {
      next[field.key] = seed[field.key];
    }
  }
  if (next['loa_issued'] && next['loa_issued'] !== 'Yes' && next['loa_issued'] !== 'No') {
    const note = next['loa_issued'].trim().toLowerCase();
    next['loa_issued'] = note.startsWith('yes') ? 'Yes' : note.startsWith('no') ? 'No' : '';
  }
  const agencySeed = (seed['agency_id'] || '').trim();
  if (agencySeed && !/^\d+$/.test(agencySeed)) {
    const match = agencies.find(
      (agency) => agency.name.toLowerCase() === agencySeed.toLowerCase(),
    );
    next['agency_id'] = match ? String(match.id) : '';
  }
  return next;
}

export function displayColumns(
  module: LifecycleModuleDef,
  mode: 'card' | 'grid' = 'card',
): { key: string; label: string }[] {
  const base = mode === 'grid' && module.gridColumns ? module.gridColumns : module.columns;
  const seen = new Set(base.map((col) => col.key));
  const extra: { key: string; label: string }[] = [];
  for (const field of module.fields) {
    if (field.type !== 'file' || field.capture === 'image' || seen.has(field.key)) {
      continue;
    }
    extra.push({ key: field.key, label: field.label });
    seen.add(field.key);
  }
  return extra.length ? [...base, ...extra] : base;
}

@Component({
  selector: 'app-project-lifecycle',
  imports: [
    FormsModule,
    Btn,
    Spinner,
    PhotoCapture,
    PhotoSlideshow,
    UploadHint,
    ProtectedSrcPipe,
    AsyncPipe,
    LifecycleReusePicker,
  ],
  templateUrl: './project-lifecycle.component.html',
  styleUrl: './project-lifecycle.component.scss',
  host: {
    lang: 'en-IN',
    '[class.lifecycle--list]': 'showList()',
    '[class.lifecycle--dialogs]': '!showList()',
  },
})
export class ProjectLifecycle {
  private readonly api = inject(ReportsApiService);
  private readonly auth = inject(AuthService);
  protected readonly fileLimits = inject(FileLimitsService);
  protected readonly protectedFiles = inject(ProtectedFileService);
  protected readonly isFileColumn = isFileColumn;
  protected readonly displayColumns = displayColumns;

  readonly projectId = input<number | null>(null);
  readonly showList = input(true);
  readonly changed = output<void>();

  protected readonly groups = GROUPS;
  protected readonly loading = signal(false);
  protected readonly saving = signal(false);
  protected readonly error = signal('');
  protected readonly bundle = signal<ProjectLifecycleBundle | null>(null);
  protected readonly allocationRows = signal<ProjectConsultantAllocation[]>([]);
  protected readonly allocationCanDecide = signal(false);
  protected readonly allocationLoading = signal(false);
  protected readonly allocationSavingId = signal<number | null>(null);
  protected readonly allocationError = signal('');
  protected readonly allocationNotice = signal('');
  protected readonly allocationReasons = signal<Record<number, string>>({});
  protected readonly dialog = signal<{
    module: LifecycleModuleDef;
    row: LifecycleRecord | null;
  } | null>(null);
  protected readonly draft = signal<Record<string, string>>({});
  protected readonly files = signal<Record<string, File | null>>({});
  protected readonly cleared = signal<Record<string, boolean>>({});
  protected readonly singleEditors = signal<Record<string, SingleEditorState>>({});
  protected readonly savingModule = signal<string | null>(null);
  protected readonly confirmDelete = signal<{
    module: LifecycleModuleDef;
    row: LifecycleRecord;
  } | null>(null);
  protected readonly agencies = signal<TenderAgencyOption[]>([]);
  protected readonly sitePhotos = signal<SitePhoto[]>([]);
  protected readonly slideshow = signal<{ photos: SitePhoto[]; index: number } | null>(null);
  private readonly pendingOpen = signal<{ kind: string; seed: Record<string, string> } | null>(
    null,
  );

  constructor() {
    effect(() => {
      const id = this.projectId();
      if (id) {
        this.load(id);
      } else {
        this.bundle.set(null);
      }
    });
  }

  protected items(module: LifecycleModuleDef): LifecycleRecord[] {
    return this.bundle()?.modules?.[module.key]?.items || [];
  }

  protected canAdd(): boolean {
    return !!this.bundle()?.can_add && this.auth.canAdd();
  }

  protected hasAllocationReason(allocationId: number): boolean {
    return !!this.allocationReasons()[allocationId]?.trim();
  }

  protected setAllocationReason(allocationId: number, reason: string): void {
    this.allocationReasons.update((current) => ({ ...current, [allocationId]: reason }));
  }

  protected allocationDate(value: string | null): string {
    if (!value) {
      return '—';
    }
    const date = new Date(value);
    return Number.isNaN(date.getTime()) ? value : date.toLocaleString();
  }

  protected decideAllocation(
    allocation: ProjectConsultantAllocation,
    decision: 'ACCEPTED' | 'DENIED',
  ): void {
    const projectId = this.projectId();
    if (!projectId || this.allocationSavingId()) {
      return;
    }
    const reason = this.allocationReasons()[allocation.id] || '';
    if (decision === 'DENIED' && !reason.trim()) {
      this.allocationError.set('Enter a reason before denying this allocation.');
      return;
    }
    this.allocationSavingId.set(allocation.id);
    this.allocationError.set('');
    this.allocationNotice.set('');
    this.api
      .decideProjectConsultantAllocation(
        projectId,
        allocation.id,
        decision,
        decision === 'DENIED' ? reason.trim() : '',
      )
      .subscribe({
        next: (response) => {
          this.allocationReasons.update((current) => {
            const next = { ...current };
            delete next[allocation.id];
            return next;
          });
          if (response.reassignment_error) {
            this.allocationError.set(response.reassignment_error);
          } else {
            this.allocationNotice.set(
              response.reassignment
                ? `Denied and reassigned to ${response.reassignment.consultant_name}.`
                : `Allocation ${decision.toLowerCase()}.`,
            );
          }
          this.loadAllocationRows(projectId);
        },
        error: (err) => {
          this.allocationSavingId.set(null);
          this.allocationError.set(
            err?.error?.error || 'Could not save the allocation decision.',
          );
        },
        complete: () => this.allocationSavingId.set(null),
      });
  }

  protected fieldsIn(module: LifecycleModuleDef, group: string): LifecycleField[] {
    // Conditional fields only occur in multi-row modules, which edit `draft()`.
    return module.fields.filter(
      (field) =>
        field.group === group &&
        isFieldVisible(module.key, field.key, this.draft(), this.eventTypes()),
    );
  }

  protected singleState(module: LifecycleModuleDef): SingleEditorState {
    return (
      this.singleEditors()[module.key] || {
        row: null,
        draft: {},
        files: {},
        cleared: {},
      }
    );
  }

  protected singleRecordLabel(module: LifecycleModuleDef): string {
    return this.singleState(module).row ? 'Edit the record below' : 'No record yet — fill in and save';
  }

  protected setSingleDraft(module: LifecycleModuleDef, key: string, value: string): void {
    this.singleEditors.update((all) => {
      const current = all[module.key];
      if (!current) {
        return all;
      }
      const draft = { ...current.draft, [key]: value };
      return {
        ...all,
        [module.key]: {
          ...current,
          draft: key === 'agency_id' ? withAgencyRegistration(draft, this.agencies()) : draft,
        },
      };
    });
  }

  protected setSingleFile(module: LifecycleModuleDef, key: string, file: File | null): void {
    if (file) {
      const error = this.fileLimits.errorFor(file, 'document');
      if (error) {
        this.error.set(error);
        return;
      }
    }
    this.singleEditors.update((all) => {
      const current = all[module.key];
      if (!current) {
        return all;
      }
      return {
        ...all,
        [module.key]: {
          ...current,
          draft: file ? clearLifecycleReuse(current.draft, key) : current.draft,
          files: { ...current.files, [key]: file },
          cleared: file ? { ...current.cleared, [key]: false } : current.cleared,
        },
      };
    });
  }

  protected clearSingleFile(module: LifecycleModuleDef, key: string): void {
    this.singleEditors.update((all) => {
      const current = all[module.key];
      if (!current) {
        return all;
      }
      return {
        ...all,
        [module.key]: {
          ...current,
          draft: clearLifecycleReuse(current.draft, key),
          files: { ...current.files, [key]: null },
          cleared: { ...current.cleared, [key]: true },
        },
      };
    });
  }

  protected canReuse(module: LifecycleModuleDef): boolean {
    return module.key in LIFECYCLE_REUSE;
  }

  protected applySingleReuse(module: LifecycleModuleDef, pick: LifecycleReusePick): void {
    this.singleEditors.update((all) => {
      const current = all[module.key];
      if (!current) {
        return all;
      }
      const files = { ...current.files };
      const cleared = { ...current.cleared };
      for (const key of reusedFileKeys(module.key, pick.option)) {
        files[key] = null;
        cleared[key] = false;
      }
      const draft = applyLifecycleReuse(module.key, current.draft, pick);
      return { ...all, [module.key]: { ...current, draft, files, cleared } };
    });
  }

  protected undoSingleReuse(module: LifecycleModuleDef, key: string): void {
    this.singleEditors.update((all) => {
      const current = all[module.key];
      if (!current) {
        return all;
      }
      return {
        ...all,
        [module.key]: { ...current, draft: clearLifecycleReuse(current.draft, key) },
      };
    });
  }

  protected canSaveSingle(module: LifecycleModuleDef): boolean {
    if (module.readonly || this.saving()) {
      return false;
    }
    const row = this.singleState(module).row;
    if (row) {
      return !!row.can_edit;
    }
    return this.canAdd();
  }

  protected saveSingle(module: LifecycleModuleDef): void {
    const projectId = this.projectId();
    const state = this.singleState(module);
    if (!projectId || !this.canSaveSingle(module) || this.saving()) {
      return;
    }
    const draftError = validateLifecycleDraft(module.key, state.draft);
    if (draftError) {
      this.savingModule.set(module.key);
      this.error.set(draftError);
      return;
    }
    this.saving.set(true);
    this.savingModule.set(module.key);
    this.error.set('');
    const payload: Record<string, string | number | null> = { ...state.draft };
    for (const [key, cleared] of Object.entries(state.cleared)) {
      if (cleared) {
        payload[`${key}_clear`] = '1';
      }
    }
    this.api
      .saveLifecycleRow(projectId, module.key, payload, state.files, state.row?.id)
      .subscribe({
        next: () => {
          this.saving.set(false);
          this.savingModule.set(null);
          this.load(projectId);
          this.changed.emit();
        },
        error: (err) => {
          this.saving.set(false);
          this.savingModule.set(null);
          this.error.set(err?.error?.error || err?.error?.message || 'Could not save this record.');
        },
      });
  }

  private loadAllocationRows(projectId: number): void {
      this.allocationLoading.set(true);
      this.api.projectConsultantAllocations(projectId).subscribe({
        next: (response) => {
          this.allocationRows.set(response.items || []);
          this.allocationCanDecide.set(response.can_decide);
          this.allocationLoading.set(false);
        },
        error: (err) => {
          this.allocationLoading.set(false);
          this.allocationError.set(
            err?.error?.error || 'Could not refresh consultant allocation history.',
          );
        },
      });
  }

  protected cell(row: LifecycleRecord, key: string): string {
    const value = key === 'agency_name' ? row['agency_name'] : row[key];
    if (key === 'event_completed') {
      return value ? 'Yes' : 'No';
    }
    if (key === 'resolution_status') {
      return (
        {
          OPEN: 'Open',
          IN_PROGRESS: 'In Progress',
          RESOLVED: 'Resolved',
          CLOSED: 'Closed',
        }[String(value)] || String(value || '—')
      );
    }
    if (value == null || value === '') {
      return '—';
    }
    if (isReportDateValue(value)) {
      return displayReportDate(String(value));
    }
    return String(value);
  }

  protected agencyLabel(agency: TenderAgencyOption): string {
    if (!agency.current_status || agency.current_status === 'ACTIVE') {
      return agency.name;
    }
    return `${agency.name} (${agency.current_status_label || agency.current_status})`;
  }

  protected consultantTypes(): ConsultantTypeOption[] {
    return this.bundle()?.consultant_types || [];
  }

  protected eventTypes(): EventTypeOption[] {
    return this.bundle()?.event_types || [];
  }

  protected workTypes(): EventTypeOption[] {
    return this.bundle()?.work_types || [];
  }

  protected factTypes(): FactTypeOption[] {
    return this.bundle()?.fact_types || [];
  }

  protected units(): UnitOption[] {
    return this.bundle()?.units || [];
  }

  protected issueCategories(): IssueCategoryOption[] {
    return this.bundle()?.issue_categories || [];
  }

  protected consultantsForSelectedType(): ConsultantOption[] {
    const typeId = Number(this.draft()['consultant_type_id'] || 0);
    return (this.bundle()?.consultants || []).filter(
      (consultant) => !typeId || consultant.consultant_type_id === typeId,
    );
  }

  protected fileName(row: LifecycleRecord | null, key: string): string {
    if (!row) {
      return '';
    }
    return String(row[key] || '');
  }

  protected fileUrl(row: LifecycleRecord | null, key: string): string {
    if (!row) {
      return '';
    }
    return String(row[`${key}_url`] || '');
  }

  protected openFile(row: LifecycleRecord | null, key: string, event?: Event): void {
    this.protectedFiles.open(this.fileUrl(row, key), this.fileName(row, key), event);
  }

  protected bills(): LifecycleRecord[] {
    return this.bundle()?.modules?.['project-bills']?.items || [];
  }

  protected billLabel(row: LifecycleRecord): string {
    const number = row['ra_bill_number'] || `Bill #${row.id}`;
    const date = row['ra_bill_date'] || '';
    return date ? `${number} · ${date}` : String(number);
  }

  openLinkedModule(kind: string, seed: Record<string, string> = {}): void {
    if (this.loading()) {
      this.pendingOpen.set({ kind, seed });
      return;
    }
    this.revealLinkedModule(kind, seed);
  }

  protected openCreate(module: LifecycleModuleDef): void {
    this.error.set('');
    this.files.set({});
    this.cleared.set({});
    this.resetSitePhotos();
    const draft: Record<string, string> = {};
    for (const field of module.fields) {
      draft[field.key] = '';
    }
    if (module.key === 'project-events') {
      draft['event_completed'] = 'false';
    }
    if (module.key === 'physical-progress-work') {
      draft['block_name'] = this.bundle()?.block_name || '';
    }
    if (module.key === 'project-issues') {
      draft['resolution_status'] = 'OPEN';
    }
    if (module.key === 'project-consultants') {
      Object.assign(draft, this.acceptedAllocationDefaults());
    }
    this.draft.set(draft);
    this.refreshAgencies();
    this.dialog.set({ module, row: null });
  }

  /** Default type and consultant for a new appointment from the accepted Design Consultant allocation. */
  private acceptedAllocationDefaults(): Record<string, string> {
    const latest = [...this.allocationRows()].sort(
      (a, b) => b.attempt_number - a.attempt_number,
    )[0];
    if (!latest || latest.status !== 'ACCEPTED') {
      return {};
    }
    const consultant = (this.bundle()?.consultants || []).find(
      (item) => item.id === latest.consultant_id,
    );
    return consultant
      ? {
          consultant_type_id: String(consultant.consultant_type_id),
          consultant_id: String(consultant.id),
        }
      : {};
  }

  protected openEdit(module: LifecycleModuleDef, row: LifecycleRecord): void {
    this.error.set('');
    this.files.set({});
    this.cleared.set({});
    this.loadSitePhotos(row);
    const draft: Record<string, string> = {};
    for (const field of module.fields) {
      const value = row[field.key];
      draft[field.key] =
        field.type === 'date' ? dateInputValue(value) : value == null ? '' : String(value);
    }
    this.draft.set(draft);
    this.refreshAgencies(Number(row['agency_id'] || 0) || null);
    this.ensureAgencyOption(row);
    this.dialog.set({ module, row });
  }

  closeTopOverlay(): boolean {
    if (this.saving()) {
      return true;
    }
    if (this.confirmDelete()) {
      this.confirmDelete.set(null);
      return true;
    }
    if (this.dialog()) {
      this.dialog.set(null);
      return true;
    }
    return false;
  }

  protected closeDialog(): void {
    if (this.saving()) {
      return;
    }
    this.resetSitePhotos();
    this.dialog.set(null);
    this.confirmDelete.set(null);
  }

  protected setDraft(key: string, value: string): void {
    this.draft.update((current) => {
      let next = { ...current, [key]: value };
      if (key === 'agency_id') {
        next = withAgencyRegistration(next, this.agencies());
      }
      if (key === 'consultant_type_id') {
        const selected = (this.bundle()?.consultants || []).find(
          (consultant) => consultant.id === Number(next['consultant_id'] || 0),
        );
        if (selected && selected.consultant_type_id !== Number(value || 0)) {
          next['consultant_id'] = '';
        }
      }
      if (key === 'start_date' || key === 'duration_months') {
        next['completion_date'] = completionFromStartAndDuration(
          next['start_date'],
          next['duration_months'],
        );
      }
      if (
        key === 'assumed_expenditure_amount' ||
        key === 'actual_expenditure_amount'
      ) {
        next['difference_amount'] = projectionDifference(
          next['assumed_expenditure_amount'],
          next['actual_expenditure_amount'],
        );
      }
      return next;
    });
    if (key === 'event_type_id' && !eventTakesPdf(value, this.eventTypes())) {
      // The PDF slot only exists for Utilization Certificate events.
      this.clearFile('attachment');
    }
  }

  protected setFile(key: string, file: File | null): void {
    if (file) {
      const error = this.fileLimits.errorFor(file, 'document');
      if (error) {
        this.error.set(error);
        return;
      }
    }
    this.files.update((current) => ({ ...current, [key]: file }));
    if (file) {
      this.cleared.update((current) => ({ ...current, [key]: false }));
    }
  }

  protected onPhotoSelected(key: string, result: PhotoCaptureResult): void {
    if (key !== 'photo' && key !== 'images' && key !== 'photos') {
      this.setFile(key, result.file);
      return;
    }
    this.sitePhotos.update((photos) => [
      ...photos,
      {
        key: newPhotoKey(),
        id: null,
        url: URL.createObjectURL(result.file),
        file: result.file,
        latitude: result.latitude,
        longitude: result.longitude,
        address: result.address,
        original_name: result.file.name,
      },
    ]);
    if (result.latitude && !this.draft()['latitude']) {
      this.setDraft('latitude', result.latitude);
    }
    if (result.longitude && !this.draft()['longitude']) {
      this.setDraft('longitude', result.longitude);
    }
    if (result.address && !this.draft()['address']) {
      this.setDraft('address', result.address);
    }
  }

  protected rowPhotos(row: LifecycleRecord): SitePhoto[] {
    return photosFromRow(row);
  }

  protected openSlideshow(photos: SitePhoto[], index = 0): void {
    if (!photos.length) {
      return;
    }
    this.slideshow.set({ photos, index });
  }

  protected closeSlideshow(): void {
    this.slideshow.set(null);
  }

  protected removeSitePhoto(photo: SitePhoto): void {
    const projectId = this.projectId();
    const rowId = this.dialog()?.row?.id;
    if (photo.id && projectId && rowId) {
      const moduleKey = this.dialog()?.module.key;
      const request =
        moduleKey === 'project-events'
          ? this.api.deleteProjectEventImage(projectId, rowId, photo.id)
          : moduleKey === 'physical-progress-work'
            ? this.api.deletePhysicalProgressWorkPhoto(projectId, rowId, photo.id)
            : this.api.deletePhysicalProgressPhoto(projectId, rowId, photo.id);
      request.subscribe({
        next: (res) => {
          this.loadSitePhotos(res.item);
          this.load(projectId);
        },
        error: (err) => {
          this.error.set(err?.error?.error || 'Could not remove the photo.');
        },
      });
      return;
    }
    revokePhotoUrl(photo);
    this.sitePhotos.update((photos) => photos.filter((item) => item.key !== photo.key));
  }

  protected openMap(row?: LifecycleRecord | null): void {
    const source = row || this.draft();
    const latitude = String(source?.['latitude'] || '').trim();
    const longitude = String(source?.['longitude'] || '').trim();
    const address = String(source?.['address'] || '').trim();
    if (!latitude || !longitude) {
      return;
    }
    openGoogleMapDialog(latitude, longitude, address);
  }

  protected hasMap(row?: LifecycleRecord | null): boolean {
    const lat = String((row || this.draft())?.['latitude'] || '').trim();
    const lng = String((row || this.draft())?.['longitude'] || '').trim();
    return !!(lat && lng);
  }

  protected clearFile(key: string): void {
    this.files.update((current) => ({ ...current, [key]: null }));
    this.cleared.update((current) => ({ ...current, [key]: true }));
  }

  protected save(): void {
    const dialog = this.dialog();
    const projectId = this.projectId();
    if (!dialog || !projectId || this.saving()) {
      return;
    }
    if (dialog.module.key === 'project-consultants') {
      const consultantId = Number(this.draft()['consultant_id'] || 0);
      const editingId = dialog.row?.id;
      const duplicate = this.items(dialog.module).some(
        (row) => row.id !== editingId && Number(row['consultant_id']) === consultantId,
      );
      if (consultantId && duplicate) {
        this.error.set('That consultant is already assigned to this project.');
        return;
      }
    }
    if (dialog.module.key === 'project-events') {
      const eventTypeId = Number(this.draft()['event_type_id'] || 0);
      const editingId = dialog.row?.id;
      const duplicate = this.items(dialog.module).some(
        (row) => row.id !== editingId && Number(row['event_type_id']) === eventTypeId,
      );
      if (eventTypeId && duplicate) {
        this.error.set('That event type already exists for this project.');
        return;
      }
    }
    if (dialog.module.key === 'project-key-facts') {
      const factTypeId = Number(this.draft()['fact_type_id'] || 0);
      const editingId = dialog.row?.id;
      const duplicate = this.items(dialog.module).some(
        (row) => row.id !== editingId && Number(row['fact_type_id']) === factTypeId,
      );
      if (factTypeId && duplicate) {
        this.error.set('That fact type already exists for this project.');
        return;
      }
    }
    const draftError = validateLifecycleDraft(dialog.module.key, this.draft());
    if (draftError) {
      this.error.set(draftError);
      return;
    }
    this.saving.set(true);
    this.error.set('');
    const payload: Record<string, string | number | null> = { ...this.draft() };
    for (const [key, cleared] of Object.entries(this.cleared())) {
      if (cleared) {
        payload[`${key}_clear`] = '1';
      }
    }
    this.api
      .saveLifecycleRow(projectId, dialog.module.key, payload, this.files(), dialog.row?.id)
      .pipe(
        switchMap((res) => {
          const pending = this.sitePhotos().filter((photo) => photo.file);
          if (
            !['physical-progress', 'physical-progress-work', 'project-events'].includes(
              dialog.module.key,
            ) ||
            !pending.length
          ) {
            return of(res);
          }
          return from(pending).pipe(
            concatMap((photo) => {
              if (dialog.module.key === 'project-events') {
                return this.api.uploadProjectEventImage(projectId, res.item.id, photo.file as File);
              }
              if (dialog.module.key === 'physical-progress-work') {
                return this.api.uploadPhysicalProgressWorkPhoto(
                  projectId,
                  res.item.id,
                  photo.file as File,
                );
              }
              return this.api.uploadPhysicalProgressPhoto(
                projectId,
                res.item.id,
                photo.file as File,
                {
                  latitude: photo.latitude,
                  longitude: photo.longitude,
                  address: photo.address,
                },
              );
            }),
            toArray(),
            map(() => res),
          );
        }),
      )
      .subscribe({
        next: () => {
          this.saving.set(false);
          this.resetSitePhotos();
          this.dialog.set(null);
          this.load(projectId);
          this.changed.emit();
        },
        error: (err) => {
          this.saving.set(false);
          this.error.set(err?.error?.error || err?.error?.message || 'Could not save this record.');
        },
      });
  }

  protected askDelete(module: LifecycleModuleDef, row: LifecycleRecord): void {
    this.confirmDelete.set({ module, row });
  }

  protected cancelDelete(): void {
    this.confirmDelete.set(null);
  }

  protected confirmRemove(): void {
    const pending = this.confirmDelete();
    const projectId = this.projectId();
    if (!pending || !projectId || this.saving()) {
      return;
    }
    this.saving.set(true);
    this.error.set('');
    this.api.deleteLifecycleRow(projectId, pending.module.key, pending.row.id).subscribe({
      next: () => {
        this.saving.set(false);
        this.confirmDelete.set(null);
        this.load(projectId);
        this.changed.emit();
      },
      error: (err) => {
        this.saving.set(false);
        this.error.set(err?.error?.error || err?.error?.message || 'Could not delete this record.');
      },
    });
  }

  private load(projectId: number): void {
    this.loading.set(true);
    this.error.set('');
    forkJoin({
      lifecycle: this.api.projectLifecycle(projectId),
      allocations: this.api.projectConsultantAllocations(projectId),
    }).subscribe({
      next: ({ lifecycle, allocations }) => {
        const res = lifecycle;
        this.bundle.set(res);
        this.agencies.set(res.agencies || []);
        this.allocationRows.set(allocations.items || []);
        this.allocationCanDecide.set(allocations.can_decide);
        this.allocationError.set('');
        this.hydrateSingleEditors(res);
        this.loading.set(false);
        const pending = this.pendingOpen();
        if (pending) {
          this.pendingOpen.set(null);
          this.revealLinkedModule(pending.kind, pending.seed);
        }
      },
      error: (err) => {
        this.loading.set(false);
        this.error.set(
          err?.error?.error || err?.error?.message || 'Could not load project records.',
        );
      },
    });
  }

  private hydrateSingleEditors(bundle: ProjectLifecycleBundle): void {
    const next: Record<string, SingleEditorState> = {};
    for (const group of GROUPS) {
      for (const module of group.modules) {
        if (!module.singleRecord) {
          continue;
        }
        const row = (bundle.modules?.[module.key]?.items || [])[0] || null;
        next[module.key] = {
          row,
          draft: draftFromRow(module, row),
          files: {},
          cleared: {},
        };
      }
    }
    this.singleEditors.set(next);
  }

  private revealLinkedModule(kind: string, seed: Record<string, string>): void {
    const module = findModule(kind);
    if (!module) {
      return;
    }
    if (module.singleRecord) {
      this.focusSingleModule(module, seed);
      return;
    }
    const latest = this.items(module)[0] || null;
    if (latest) {
      this.openEdit(module, latest);
      return;
    }
    this.openCreate(module);
    if (!Object.keys(seed).length) {
      return;
    }
    this.draft.update((current) => applySeedToDraft(module, current, seed, this.agencies()));
  }

  private focusSingleModule(module: LifecycleModuleDef, seed: Record<string, string>): void {
    if (Object.keys(seed).length) {
      this.singleEditors.update((all) => {
        const current = all[module.key] || {
          row: this.items(module)[0] || null,
          draft: draftFromRow(module, this.items(module)[0] || null),
          files: {},
          cleared: {},
        };
        return {
          ...all,
          [module.key]: {
            ...current,
            draft: applySeedToDraft(module, current.draft, seed, this.agencies()),
          },
        };
      });
    }
    queueMicrotask(() => {
      document.getElementById(`lifecycle-${module.key}`)?.scrollIntoView({
        behavior: 'smooth',
        block: 'start',
      });
    });
  }

  private loadSitePhotos(row: LifecycleRecord | null): void {
    this.resetSitePhotos();
    this.sitePhotos.set(photosFromRow(row));
  }

  private resetSitePhotos(): void {
    this.sitePhotos().forEach((photo) => revokePhotoUrl(photo));
    this.sitePhotos.set([]);
  }

  private refreshAgencies(includeId?: number | null): void {
    this.api.tenderAgencyPicker(includeId).subscribe({
      next: (res) => this.agencies.set(res.items || []),
      error: () => undefined,
    });
  }

  private ensureAgencyOption(row: LifecycleRecord): void {
    const id = Number(row['agency_id'] || 0);
    if (!id || this.agencies().some((agency) => agency.id === id)) {
      return;
    }
    const name = String(row['agency_name'] || `Agency #${id}`);
    this.agencies.update((list) => [
      ...list,
      {
        id,
        name,
        current_status: String(row['agency_status'] || ''),
        current_status_label: String(row['agency_status'] || ''),
        registration_number: String(row['agency_registration_number'] || ''),
        registration_valid_to: String(row['agency_registration_valid_to'] || ''),
      },
    ]);
  }
}
