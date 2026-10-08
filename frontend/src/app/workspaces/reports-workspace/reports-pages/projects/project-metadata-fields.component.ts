import { NgTemplateOutlet } from '@angular/common';
import { ChangeDetectorRef, Component, inject, input, output, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { catchError, forkJoin, of } from 'rxjs';
import { Btn } from '../../../../shared/components/btn/btn';
import { UploadHint } from '../../../../shared/components/upload-hint/upload-hint';
import { pickMapLocation } from '../../../../shared/components/photo-capture/map-picker';
import {
  googleMapsUrl,
  isGeneratedMapsUrl,
  openGoogleMapDialog,
  parseMapCoords,
} from '../../../../shared/components/photo-capture/photo-location';
import { FileLimitsService } from '../../reports-services/file-limits.service';
import { ProtectedFileService } from '../../../../shared/components/protected-file/protected-file.service';
import { NameRow, OfficialGeo, OfficialGeoPlace, ReportsApiService } from '../../reports-services/reports-api.service';

function foldGeo(value: string): string {
  return (value || '')
    .replace(/\s*\((sc|st)\)\s*/gi, ' ')
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '');
}

function districtFold(name: string, aliases: Record<string, string>): string {
  const key = foldGeo(name);
  for (const [from, to] of Object.entries(aliases || {})) {
    if (foldGeo(from) === key) {
      return foldGeo(to);
    }
  }
  return key;
}

function officialPlaceNote(
  places: OfficialGeoPlace[],
  district: string,
  name: string,
  aliases: Record<string, string>,
  key: string,
): string {
  const noun = key === 'block' ? 'block' : 'Vidhan Sabha';
  const districtKey = districtFold(district, aliases);
  const nameKey = foldGeo(name);
  const local = places.filter((item) => districtFold(item.district, aliases) === districtKey);
  if (local.some((item) => item.name.toLowerCase() === name.toLowerCase())) {
    return '';
  }
  const aliasHit = local.find((item) => foldGeo(item.name) === nameKey);
  if (aliasHit) {
    return `In data: ${name}. Official list: ${aliasHit.name}.`;
  }
  const elsewhere = places.filter(
    (item) => foldGeo(item.name) === nameKey && districtFold(item.district, aliases) !== districtKey,
  );
  if (elsewhere.length) {
    const districts = [...new Set(elsewhere.map((item) => item.district))].slice(0, 3).join(', ');
    return `In data: ${name} under ${district || 'no district'}. Official list places this ${noun} in ${districts}.`;
  }
  if (district && local.length) {
    return `In data: ${name} under ${district}. Not in the official ${noun} list for that district.`;
  }
  if (!district) {
    return '';
  }
  return `In data: ${name} under ${district}. District is not in the official list.`;
}

export interface FormFieldRef {
  key: string;
  label: string;
}

export interface FormCluster {
  title: string;
  hint?: string;
  lifecycleModule?: string;
  rows: FormFieldRef[][];
}

export interface FormSection {
  id: string;
  title: string;
  hint?: string;
  lifecycleModule?: string;
  rows?: FormFieldRef[][];
  clusters?: FormCluster[];
}

const DATE_KEYS = new Set([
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
  'expected_completion',
]);

const FILE_KEYS = new Set(['loa_issued_file']);
const NOTE_KEYS = new Set(['loa_issued_note']);
const TEXTAREA_KEYS = new Set([
  'project_name',
  'description',
  'aa_amount_comments',
  'revised_aa_comments',
  'agency_notes',
  'agreement_amount_comments',
  'current_status',
  'remarks',
]);
const REQUIRED_KEYS = new Set(['district', 'project_name', 'revised_aa_comments']);
const MASTER_KEYS = new Set([
  'district',
  'constituency',
  'subdivision',
  'block',
  'panchayat',
  'fund',
  'agency',
]);
const DISTRICT_SCOPED_KEYS = new Set(['constituency', 'subdivision', 'block', 'panchayat']);

export const FORM_SECTIONS: FormSection[] = [
  {
    id: 'place',
    title: 'Location',
    hint: 'Where this project sits',
    rows: [
      [
        { key: 'district', label: 'District' },
        { key: 'constituency', label: 'Vidhan Sabha' },
      ],
      [
        { key: 'subdivision', label: 'Sub Division' },
        { key: 'block', label: 'Block' },
      ],
      [
        { key: 'panchayat', label: 'Panchayat' },
        { key: 'ward_no', label: 'Ward No.' },
      ],
      [
        { key: 'location', label: 'Location' },
      ],
      [
        { key: 'gps_location', label: 'GPS Location' },
      ],
      [
        { key: 'latitude', label: 'Latitude' },
        { key: 'longitude', label: 'Longitude' },
      ],
    ],
  },
  {
    id: 'project',
    title: 'Project',
    hint: 'What is being built, and how it is funded',
    rows: [
      [
        { key: 'fund', label: 'Source of fund' },
        { key: 'project_group_name', label: 'Project group' },
      ],
      [{ key: 'project_name', label: 'Name of project' }],
      [{ key: 'facility_type', label: 'Facility type' }],
      [{ key: 'description', label: 'Description' }],
      [{ key: 'project_letter_num', label: 'Project letter no.' }],
    ],
  },
  {
    id: 'aa',
    title: 'Administrative approval',
    hint: 'Read-only here. Use Update to change the matching record.',
    lifecycleModule: 'administrative-approvals',
    rows: [
      [{ key: 'aa_amount', label: 'A.A. amount (Cr)' }],
      [{ key: 'aa_amount_comments', label: 'Comments' }],
    ],
    clusters: [
      {
        title: 'Revised A.A.',
        hint: 'Updated from Administrative Revision',
        lifecycleModule: 'administrative-revisions',
        rows: [
          [
            { key: 'revised_aa_amount', label: 'Amount (Cr)' },
            { key: 'aa_amount_revision_date', label: 'Revision date' },
          ],
          [{ key: 'revised_aa_comments', label: 'Comments' }],
        ],
      },
    ],
  },
  {
    id: 'tender',
    title: 'Tender',
    hint: 'Read-only here. Use Update to change Tender Details.',
    lifecycleModule: 'tender-details',
    clusters: [
      {
        title: 'NIT',
        rows: [
          [
            { key: 'nit_publish_date', label: 'Date' },
            { key: 'nit_publish_comment', label: 'Comments' },
          ],
        ],
      },
      {
        title: 'TEC',
        rows: [
          [
            { key: 'tec_completed', label: 'Date' },
            { key: 'tec_completed_comment', label: 'Comments' },
          ],
        ],
      },
      {
        title: 'Financial bid',
        rows: [
          [
            { key: 'financial_complete', label: 'Date' },
            { key: 'financial_complete_comment', label: 'Comments' },
          ],
        ],
      },
      {
        title: 'LoA',
        rows: [
          [
            { key: 'loa_issued', label: 'Date' },
            { key: 'loa_issued_note', label: 'Yes / No / comments' },
          ],
          [{ key: 'loa_issued_file', label: 'File' }],
        ],
      },
    ],
  },
  {
    id: 'agreement',
    title: 'Agreement',
    hint: 'Read-only here. Use Update to change Tender Details.',
    lifecycleModule: 'tender-details',
    rows: [
      [{ key: 'agency', label: 'Name of agency' }],
      [{ key: 'agency_notes', label: 'Notes' }],
      [
        { key: 'agreement_amount', label: 'Agreement amount (Cr)' },
        { key: 'revised_amount', label: 'Revised amount (Cr)' },
      ],
      [{ key: 'agreement_amount_comments', label: 'Comments' }],
      [
        { key: 'agreement_date', label: 'Agreement date' },
        { key: 'work_order_date', label: 'Work order date' },
      ],
    ],
  },
  {
    id: 'execution',
    title: 'Execution',
    hint: 'Read-only here. Use Update to change the matching record.',
    lifecycleModule: 'tender-details',
    rows: [
      [{ key: 'start_date', label: 'Date of start' }],
      [
        { key: 'duration_tentative', label: 'Tentative duration (months)' },
        { key: 'duration_actual', label: 'Actual duration (months)' },
      ],
      [{ key: 'completion_date', label: 'Date of completion' }],
      [{ key: 'current_status', label: 'Current status' }],
      [{ key: 'remarks', label: 'Remarks' }],
    ],
    clusters: [
      {
        title: 'Expected completion',
        hint: 'Updated from Supplementary Details',
        lifecycleModule: 'supplementary-details',
        rows: [[{ key: 'expected_completion', label: 'Expected completion' }]],
      },
    ],
  },
];

const LINKED_SECTION_IDS = new Set(['aa', 'tender', 'agreement', 'execution']);
const LINKED_FIELD_KEYS = new Set(
  FORM_SECTIONS.filter((section) => LINKED_SECTION_IDS.has(section.id)).flatMap((section) => [
    ...(section.rows || []).flatMap((row) => row.map((field) => field.key)),
    ...(section.clusters || []).flatMap((cluster) =>
      cluster.rows.flatMap((row) => row.map((field) => field.key)),
    ),
  ]),
);

const STATUS_OPTIONS = [
  { value: 'NOT_STARTED', label: 'Not started' },
  { value: 'IN_TENDER', label: 'In tender' },
  { value: 'TENDER_FINALISED', label: 'Tender finalised' },
  { value: 'LOA_ISSUED', label: 'LOA issued' },
  { value: 'IN_PROGRESS', label: 'In progress' },
  { value: 'COMPLETED', label: 'Completed' },
  { value: 'HANDED_OVER', label: 'Handed over' },
  { value: 'TO_BE_DROPPED', label: 'To be dropped' },
  { value: 'DROPPED', label: 'Dropped' },
  { value: 'ON_HOLD', label: 'On hold' },
  { value: 'LAND_ISSUE', label: 'Land Issue' },
];

const IDENTITY_SECTIONS: FormSection[] = [
  {
    id: 'project',
    title: 'Project',
    rows: [
      [
        { key: 'fund', label: 'Source of fund' },
        { key: 'project_group_name', label: 'Project group' },
      ],
      [{ key: 'project_name', label: 'Name of project' }],
      [{ key: 'facility_type', label: 'Facility type' }],
      [
        { key: 'project_letter_num', label: 'Project letter no.' },
        { key: 'project_letter_date', label: 'Project letter date' },
      ],
      [{ key: 'status', label: 'Status' }],
      [{ key: 'description', label: 'Description' }],
    ],
  },
  {
    id: 'place',
    title: 'Location',
    rows: [
      [
        { key: 'district', label: 'District' },
        { key: 'constituency', label: 'Vidhan Sabha' },
      ],
      [
        { key: 'subdivision', label: 'Sub Division' },
        { key: 'block', label: 'Block' },
      ],
      [
        { key: 'panchayat', label: 'Panchayat' },
        { key: 'ward_no', label: 'Ward No.' },
      ],
      [{ key: 'location', label: 'Location' }],
      [{ key: 'gps_location', label: 'GPS Location' }],
      [
        { key: 'latitude', label: 'Latitude' },
        { key: 'longitude', label: 'Longitude' },
      ],
    ],
  },
];

@Component({
  selector: 'app-project-metadata-fields',
  imports: [FormsModule, NgTemplateOutlet, Btn, UploadHint],
  host: {
    '[class.identity-only]': 'identityOnly()',
    '(document:click)': 'onDocumentClick($event)',
  },
  styles: `
    :host {
      display: block;
    }

    :host.identity-only {
      fieldset {
        margin: 0 0 0.9rem;
        padding: 0.7rem 0.8rem 0.85rem;
        border: 1px solid #e6eaf0;
        border-radius: 10px;
      }

      fieldset:last-child {
        margin-bottom: 0;
      }

      legend {
        padding: 0 0.3rem;
        font-size: 1.08rem;
        font-weight: 700;
        letter-spacing: 0.04em;
        text-transform: uppercase;
        color: #1f4e79;
      }

      .meta-row {
        gap: 0.65rem 0.85rem;
        margin-bottom: 0.65rem;
      }

      label {
        gap: 0.25rem;
        font-size: 0.72rem;
        color: #475467;
      }

      input,
      select,
      textarea {
        padding: 0.4rem 0.5rem;
        border: 1px solid #d5dbe6;
        border-radius: 8px;
        font-size: 0.85rem;
        font-weight: 400;
        color: #111827;
      }

      textarea {
        min-height: 4.2rem;
      }
    }

    .meta-section {
      margin: 0 0 0.75rem;
      padding: 0;
      border: 1px solid var(--sheet-line, #eceef2);
      border-radius: 12px;
      background: #fff;
      overflow: hidden;
    }

    .meta-section__head,
    .meta-cluster__head {
      display: flex;
      align-items: flex-start;
      gap: 0.45rem;
    }

    .meta-section__head app-btn,
    .meta-cluster__head app-btn {
      flex: 0 0 auto;
      margin: 0.55rem 0.7rem 0 0;
    }

    .meta-section__toggle {
      display: flex;
      align-items: flex-start;
      justify-content: space-between;
      gap: 0.75rem;
      flex: 1;
      width: auto;
      margin: 0;
      padding: 0.8rem 0.9rem;
      border: 0;
      background: transparent;
      text-align: left;
      cursor: pointer;
    }

    .meta-section__toggle:hover {
      background: #f7f8fc;
    }

    .meta-section__copy {
      min-width: 0;
    }

    .meta-section__copy h3 {
      margin: 0;
      font-size: 0.92rem;
      font-weight: 700;
      letter-spacing: -0.02em;
      color: var(--gpms-text);
    }

    .meta-section__copy p {
      margin: 0.2rem 0 0;
      font-size: 0.75rem;
      color: var(--gpms-text-muted);
    }

    .meta-chevron {
      flex: 0 0 auto;
      display: block;
      margin-top: 0.15rem;
      color: var(--gpms-text-muted);
      transition: transform 0.12s ease;
    }

    .meta-section--open .meta-chevron {
      transform: rotate(90deg);
    }

    .meta-section__body {
      padding: 0 0.9rem 0.95rem;
    }

    .meta-row {
      display: grid;
      grid-template-columns: 1fr;
      gap: 0.65rem 0.85rem;
      margin-bottom: 0.65rem;
    }

    .meta-row:last-child {
      margin-bottom: 0;
    }

    @media (min-width: 720px) {
      .meta-row--2 {
        grid-template-columns: 1fr 1fr;
      }
    }

    .meta-cluster {
      margin-top: 0.7rem;
      padding: 0;
      border: 1px solid #e8ecf3;
      border-radius: 10px;
      background: #f7f8fc;
      overflow: hidden;
    }

    .meta-cluster:first-child {
      margin-top: 0;
    }

    .meta-cluster__toggle {
      display: flex;
      align-items: flex-start;
      justify-content: space-between;
      gap: 0.75rem;
      flex: 1;
      width: auto;
      margin: 0;
      padding: 0.65rem 0.75rem;
      border: 0;
      background: transparent;
      text-align: left;
      cursor: pointer;
    }

    .meta-cluster__copy h4 {
      margin: 0;
      font-size: 0.72rem;
      font-weight: 700;
      letter-spacing: 0.06em;
      text-transform: uppercase;
      color: var(--gpms-text-muted);
    }

    .meta-cluster__copy p {
      margin: 0.15rem 0 0;
      font-size: 0.72rem;
      color: var(--gpms-text-muted);
    }

    .meta-cluster--open .meta-chevron {
      transform: rotate(90deg);
    }

    .meta-cluster__body {
      padding: 0 0.75rem 0.8rem;
    }

    label {
      display: flex;
      flex-direction: column;
      gap: 0.28rem;
      min-width: 0;
      font-size: 0.72rem;
      font-weight: 700;
      color: var(--gpms-text-muted);
    }

    .wide {
      grid-column: 1 / -1;
    }

    input,
    select,
    textarea {
      width: 100%;
      border: 1px solid var(--gpms-border-strong, #d0d5dd);
      border-radius: 8px;
      padding: 0.42rem 0.55rem;
      font: inherit;
      font-size: 0.85rem;
      font-weight: 500;
      color: var(--gpms-text);
      background: #fff;
    }

    select {
      cursor: pointer;
    }

    /* The list sits in the page flow (not floating) so it always opens downward
       and is never clipped by the section's overflow. */
    .dd__btn {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 0.5rem;
      width: 100%;
      margin: 0;
      border: 1px solid var(--gpms-border-strong, #d0d5dd);
      border-radius: 8px;
      padding: 0.42rem 0.55rem;
      font: inherit;
      font-size: 0.85rem;
      font-weight: 500;
      text-align: left;
      color: var(--gpms-text);
      background: #fff;
      cursor: pointer;
    }

    .dd__btn:disabled {
      cursor: not-allowed;
      background: #f4f5f8;
      color: var(--gpms-text-muted);
    }

    .dd--open .dd__btn svg {
      transform: rotate(180deg);
    }

    .dd__list {
      margin-top: 0.25rem;
      max-height: 15rem;
      overflow-y: auto;
      border: 1px solid var(--gpms-border-strong, #d0d5dd);
      border-radius: 8px;
      background: #fff;
    }

    .dd__opt {
      display: block;
      width: 100%;
      margin: 0;
      border: 0;
      border-radius: 0;
      padding: 0.45rem 0.65rem;
      font: inherit;
      font-size: 0.85rem;
      font-weight: 500;
      text-align: left;
      color: var(--gpms-text);
      background: transparent;
      cursor: pointer;
    }

    .dd__opt:hover {
      background: #eef2ff;
    }

    .dd__opt--on {
      background: #dbe4ff;
      font-weight: 600;
    }

    input:disabled,
    select:disabled,
    textarea:disabled {
      cursor: not-allowed;
      background: #f4f5f8;
      color: var(--gpms-text-muted);
    }

    .master-hint {
      font-size: 0.72rem;
      font-weight: 500;
      line-height: 1.35;
      color: #b54708;
    }

    textarea {
      resize: vertical;
      min-height: 3.6rem;
      line-height: 1.4;
    }

    .file-row {
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      gap: 0.45rem 0.75rem;
    }

    .file-name,
    .file-link {
      font-size: 0.8rem;
      font-weight: 600;
      color: var(--gpms-primary);
    }

    .file-error {
      font-size: 0.8rem;
      font-weight: 600;
      color: #b42318;
    }

    .file-link {
      padding: 0;
      border: 0;
      background: none;
      font: inherit;
      cursor: pointer;
      text-decoration: none;
    }

    .file-link:hover {
      text-decoration: underline;
    }

    .gps-row {
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      gap: 0.4rem;
    }

    .gps-row input {
      flex: 1 1 12rem;
      min-width: 0;
    }

    .gps-row input[readonly] {
      background: #f7f8fc;
      color: #334155;
      cursor: default;
    }

    .gps-pin,
    .gps-pick {
      flex: 0 0 auto;
      display: inline-flex;
      align-items: center;
      justify-content: center;
      gap: 0.3rem;
      border: 1px solid #d5dbe6;
      border-radius: 8px;
      background: #fff;
      color: #1d4f91;
      cursor: pointer;
    }

    .gps-pin {
      width: 2.15rem;
      height: 2.15rem;
      padding: 0;
    }

    .gps-pick {
      height: 2.15rem;
      padding: 0 0.7rem;
      font: inherit;
      font-size: 0.78rem;
      font-weight: 700;
    }

    .gps-pin:hover,
    .gps-pick:hover {
      background: #f3f6fb;
    }

    .ghost {
      border: 0;
      background: transparent;
      color: #b42318;
      font: inherit;
      font-size: 0.75rem;
      font-weight: 600;
      cursor: pointer;
      padding: 0;
    }
  `,
  template: `
    @if (identityOnly()) {
      @for (section of sections; track section.id) {
        <fieldset>
          <legend>{{ section.title }}</legend>
          @for (row of section.rows || []; track $index) {
            <ng-container *ngTemplateOutlet="rowTpl; context: { row: row }" />
          }
        </fieldset>
      }
    } @else {
    @for (section of sections; track section.id) {
      <section class="meta-section" [class.meta-section--open]="isOpen(section.id)">
        <div class="meta-section__head">
          <button
            type="button"
            class="meta-section__toggle"
            [attr.aria-expanded]="isOpen(section.id)"
            (click)="toggle(section.id)"
          >
            <span class="meta-section__copy">
              <h3>{{ section.title }}</h3>
              @if (section.hint) {
                <p>{{ section.hint }}</p>
              }
            </span>
            <svg class="meta-chevron" viewBox="0 0 12 12" width="12" height="12" aria-hidden="true">
              <path fill="currentColor" d="M3 2.2 9 6 3 9.8V2.2Z" />
            </svg>
          </button>
          @if (showUpdate(section.lifecycleModule)) {
            <app-btn size="sm" (click)="openLinked(section.lifecycleModule!)">Update</app-btn>
          }
        </div>
        @if (isOpen(section.id)) {
          <div class="meta-section__body">
            @for (row of section.rows || []; track $index) {
              <ng-container *ngTemplateOutlet="rowTpl; context: { row: row }" />
            }
            @for (cluster of section.clusters || []; track cluster.title) {
              <div
                class="meta-cluster"
                [class.meta-cluster--open]="isOpen(section.id + ':' + cluster.title)"
              >
                <div class="meta-cluster__head">
                  <button
                    type="button"
                    class="meta-cluster__toggle"
                    [attr.aria-expanded]="isOpen(section.id + ':' + cluster.title)"
                    (click)="toggle(section.id + ':' + cluster.title)"
                  >
                    <span class="meta-cluster__copy">
                      <h4>{{ cluster.title }}</h4>
                      @if (cluster.hint) {
                        <p>{{ cluster.hint }}</p>
                      }
                    </span>
                    <svg
                      class="meta-chevron"
                      viewBox="0 0 12 12"
                      width="11"
                      height="11"
                      aria-hidden="true"
                    >
                      <path fill="currentColor" d="M3 2.2 9 6 3 9.8V2.2Z" />
                    </svg>
                  </button>
                  @if (showUpdate(cluster.lifecycleModule)) {
                    <app-btn size="sm" (click)="openLinked(cluster.lifecycleModule!)">Update</app-btn>
                  }
                </div>
                @if (isOpen(section.id + ':' + cluster.title)) {
                  <div class="meta-cluster__body">
                    @for (row of cluster.rows; track $index) {
                      <ng-container *ngTemplateOutlet="rowTpl; context: { row: row }" />
                    }
                  </div>
                }
              </div>
            }
          </div>
        }
      </section>
    }
    }

    <ng-template #rowTpl let-row="row">
      <div class="meta-row" [class.meta-row--2]="row.length > 1">
        @for (field of row; track field.key) {
          <label [class.wide]="isWide(field, row)">
            {{ field.label }}{{ requiredMark(field.key) }}
            @if (isDownDropdown(field.key)) {
              <div class="dd" [class.dd--open]="ddOpen() === field.key">
                <button
                  type="button"
                  class="dd__btn"
                  [attr.name]="prefix() + field.key"
                  [disabled]="fieldDisabled(field.key)"
                  [attr.aria-expanded]="ddOpen() === field.key"
                  (click)="ddToggle(field.key, $event)"
                >
                  <span>{{ ddLabel(field.key) }}</span>
                  <svg viewBox="0 0 12 12" width="11" height="11" aria-hidden="true">
                    <path fill="currentColor" d="M2 4l4 4 4-4z" />
                  </svg>
                </button>
                @if (ddOpen() === field.key) {
                  <div class="dd__list" role="listbox" (click)="$event.preventDefault()">
                    @for (opt of ddOptions(field.key); track opt.value) {
                      <button
                        type="button"
                        role="option"
                        class="dd__opt"
                        [class.dd__opt--on]="(draft()[field.key] || '') === opt.value"
                        (click)="ddPick(field.key, opt.value)"
                      >
                        {{ opt.label }}
                      </button>
                    }
                  </div>
                }
              </div>
            } @else if (isMaster(field.key)) {
              <select
                [(ngModel)]="draft()[field.key]"
                [name]="prefix() + field.key"
                [disabled]="fieldDisabled(field.key) || masterLocked(field.key)"
              >
                <option value="">{{ masterPlaceholder(field.key) }}</option>
                @if (orphanMasterValue(field.key); as orphan) {
                  <option [value]="orphan">{{ orphan }} (in data)</option>
                }
                @for (item of masterOptions(field.key); track item.id || item.name) {
                  <option [value]="masterBindValue(field.key, item)">
                    {{ masterLabel(field.key, item) }}
                  </option>
                }
              </select>
              @if (geoNote(field.key); as note) {
                <span class="master-hint">{{ note }}</span>
              }
            } @else if (isStatus(field.key)) {
              <select
                [(ngModel)]="draft()[field.key]"
                [name]="prefix() + field.key"
                [disabled]="fieldDisabled(field.key)"
              >
                <option value="">Select status…</option>
                @for (item of statusOptions; track item.value) {
                  <option [value]="item.value">{{ item.label }}</option>
                }
              </select>
            } @else if (isFile(field.key)) {
              <div class="file-row">
                @if (!loaRemoved() && !pendingFileName() && loaFileUrl()) {
                  <button
                    type="button"
                    class="file-link"
                    (click)="files.open(loaFileUrl(), loaFileName() || 'Open file', $event)"
                  >
                    {{ loaFileName() || 'Open file' }}
                  </button>
                  @if (!fieldDisabled(field.key)) {
                    <button type="button" class="ghost" (click)="loaRemove.emit()">Remove</button>
                  }
                }
                <input
                  type="file"
                  [name]="prefix() + field.key"
                  [accept]="fileLimits.documentAccept()"
                  [disabled]="fieldDisabled(field.key)"
                  (change)="onFile($event)"
                />
                <app-upload-hint [text]="fileLimits.documentHint()" />
                @if (pendingFileName()) {
                  <span class="file-name">{{ pendingFileName() }}</span>
                }
                @if (fileError()) {
                  <span class="file-error">{{ fileError() }}</span>
                }
              </div>
            } @else if (isNote(field.key)) {
              <input
                [(ngModel)]="draft()[field.key]"
                [name]="prefix() + field.key"
                [attr.list]="prefix() + 'loa-note'"
                placeholder="Yes / No / comments"
                [disabled]="fieldDisabled(field.key)"
              />
            } @else if (isDate(field.key)) {
              <input
                type="date"
                [(ngModel)]="draft()[field.key]"
                [name]="prefix() + field.key"
                [disabled]="fieldDisabled(field.key)"
              />
            } @else if (isTextarea(field.key)) {
              <textarea
                rows="3"
                [(ngModel)]="draft()[field.key]"
                [name]="prefix() + field.key"
                [disabled]="fieldDisabled(field.key)"
              ></textarea>
            } @else if (field.key === 'gps_location') {
              <div class="gps-row">
                <input
                  [(ngModel)]="draft()[field.key]"
                  [name]="prefix() + field.key"
                  placeholder="Google Maps URL"
                  readonly
                  [disabled]="fieldDisabled(field.key)"
                />
                @if (hasGpsLocation()) {
                  <button
                    type="button"
                    class="gps-pin"
                    title="View on Google Maps"
                    (click)="viewGpsMap()"
                  >
                    <svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true">
                      <path
                        fill="currentColor"
                        d="M12 2C8.13 2 5 5.13 5 9c0 5.25 7 13 7 13s7-7.75 7-13c0-3.87-3.13-7-7-7zm0 9.5A2.5 2.5 0 1 1 12 6.5a2.5 2.5 0 0 1 0 5z"
                      />
                    </svg>
                  </button>
                }
                @if (!fieldDisabled(field.key)) {
                  <button type="button" class="gps-pick" (click)="pickFromMap()">Pick on map</button>
                }
              </div>
            } @else if (field.key === 'latitude' || field.key === 'longitude') {
              <input
                [(ngModel)]="draft()[field.key]"
                [name]="prefix() + field.key"
                [disabled]="fieldDisabled(field.key)"
                (ngModelChange)="onCoordChange(field.key, $event)"
              />
            } @else {
              <input
                [(ngModel)]="draft()[field.key]"
                [name]="prefix() + field.key"
                [disabled]="fieldDisabled(field.key)"
              />
            }
          </label>
        }
      </div>
    </ng-template>
    <datalist [id]="prefix() + 'loa-note'">
      <option value="Yes"></option>
      <option value="No"></option>
    </datalist>
  `,
})
export class ProjectMetadataFields {
  private readonly api = inject(ReportsApiService);
  protected readonly fileLimits = inject(FileLimitsService);
  protected readonly files = inject(ProtectedFileService);

  readonly mode = input<'create' | 'edit'>('edit');
  readonly identityOnly = input(false);
  readonly draft = input.required<Record<string, string>>();
  readonly districts = input<{ name: string; count: number }[]>([]);
  readonly disabled = input(false);
  readonly prefix = input('meta-');
  readonly loaFileName = input('');
  readonly loaFileUrl = input('');
  readonly pendingFileName = input('');
  readonly loaRemoved = input(false);
  readonly loaFile = output<File | null>();
  readonly loaRemove = output<void>();
  readonly openModule = output<string>();
  protected readonly fileError = signal('');
  private readonly cdr = inject(ChangeDetectorRef);

  protected get sections(): FormSection[] {
    return this.identityOnly() ? IDENTITY_SECTIONS : FORM_SECTIONS;
  }
  protected readonly statusOptions = STATUS_OPTIONS;
  private readonly openIds = signal(new Set(this.defaultOpenIds()));
  private readonly masterDistricts = signal<NameRow[]>([]);
  private readonly masterConstituencies = signal<NameRow[]>([]);
  private readonly masterBlocks = signal<NameRow[]>([]);
  private readonly masterSubdivisions = signal<NameRow[]>([]);
  private readonly masterPanchayats = signal<NameRow[]>([]);
  private readonly masterSchemes = signal<NameRow[]>([]);
  private readonly masterFacilities = signal<NameRow[]>([]);
  private readonly masterAgencies = signal<NameRow[]>([]);
  private readonly officialGeo = signal<OfficialGeo | null>(null);

  constructor() {
    // One failing list must not blank every dropdown, so each load recovers on its own.
    const rows = (kind: string) =>
      this.api.nameRows(kind).pipe(catchError(() => of({ items: [] as NameRow[] })));
    forkJoin({
      districts: rows('districts'),
      constituencies: rows('constituencies'),
      blocks: rows('blocks'),
      subdivisions: rows('subdivisions'),
      panchayats: rows('panchayats'),
      schemes: rows('schemes'),
      facilities: rows('facilities'),
      agencies: rows('agencies'),
      geo: this.api.officialGeo().pipe(catchError(() => of(null))),
    }).subscribe({
      next: (res) => {
        this.masterDistricts.set(res.districts.items || []);
        this.masterConstituencies.set(res.constituencies.items || []);
        this.masterBlocks.set(res.blocks.items || []);
        this.masterSubdivisions.set(res.subdivisions.items || []);
        this.masterPanchayats.set(res.panchayats.items || []);
        this.masterSchemes.set(res.schemes.items || []);
        this.masterFacilities.set(res.facilities.items || []);
        this.masterAgencies.set(res.agencies.items || []);
        this.officialGeo.set(res.geo);
      },
    });
  }

  protected showUpdate(kind?: string): boolean {
    return this.mode() === 'edit' && !this.identityOnly() && !!kind;
  }

  protected openLinked(kind: string): void {
    this.openModule.emit(kind);
  }

  protected fieldDisabled(key: string): boolean {
    if (this.disabled()) {
      return true;
    }
    if (this.identityOnly()) {
      return false;
    }
    return this.mode() === 'edit' && LINKED_FIELD_KEYS.has(key);
  }

  protected isStatus(key: string): boolean {
    return key === 'status';
  }

  protected isOpen(id: string): boolean {
    return this.openIds().has(id);
  }

  protected toggle(id: string): void {
    this.openIds.update((ids) => {
      const next = new Set(ids);
      if (next.has(id)) {
        next.delete(id);
      } else {
        next.add(id);
      }
      return next;
    });
  }

  private defaultOpenIds(): string[] {
    const ids = FORM_SECTIONS.map((section) => section.id);
    for (const section of FORM_SECTIONS) {
      for (const cluster of section.clusters || []) {
        ids.push(`${section.id}:${cluster.title}`);
      }
    }
    return ids;
  }

  protected requiredMark(key: string): string {
    return REQUIRED_KEYS.has(key) ? ' *' : '';
  }

  protected isWide(field: FormFieldRef, row: FormFieldRef[]): boolean {
    return row.length === 1 || TEXTAREA_KEYS.has(field.key) || FILE_KEYS.has(field.key);
  }

  protected isTextarea(key: string): boolean {
    return TEXTAREA_KEYS.has(key);
  }

  protected isDate(key: string): boolean {
    return DATE_KEYS.has(key);
  }

  protected isFile(key: string): boolean {
    return FILE_KEYS.has(key);
  }

  protected isNote(key: string): boolean {
    return NOTE_KEYS.has(key);
  }

  protected hasGpsLocation(): boolean {
    const draft = this.draft();
    const lat = (draft['latitude'] || '').trim();
    const lng = (draft['longitude'] || '').trim();
    return !!(draft['gps_location'] || '').trim() || !!(lat && lng);
  }

  protected onCoordChange(key: string, value: string): void {
    this.draft()[key] = value;
    this.syncGpsUrl();
  }

  protected async pickFromMap(): Promise<void> {
    const draft = this.draft();
    const picked = await pickMapLocation({
      latitude: draft['latitude'],
      longitude: draft['longitude'],
    });
    if (!picked) {
      return;
    }
    this.applyCoords(picked.latitude, picked.longitude, picked.mapUrl);
    // Zoneless + in-place draft mutation: nothing else re-renders after the picker closes.
    this.cdr.detectChanges();
  }

  protected viewGpsMap(): void {
    const draft = this.draft();
    const lat = (draft['latitude'] || '').trim();
    const lng = (draft['longitude'] || '').trim();
    if (lat && lng) {
      openGoogleMapDialog(lat, lng, draft['location'] || '');
      return;
    }
    const parsed = parseMapCoords(draft['gps_location'] || '');
    if (parsed) {
      openGoogleMapDialog(parsed.latitude, parsed.longitude, draft['location'] || '');
    }
  }

  private applyCoords(latitude: string, longitude: string, mapUrl = ''): void {
    this.draft()['latitude'] = latitude;
    this.draft()['longitude'] = longitude;
    this.draft()['gps_location'] = mapUrl || googleMapsUrl(latitude, longitude);
  }

  private syncGpsUrl(): void {
    const lat = (this.draft()['latitude'] || '').trim();
    const lng = (this.draft()['longitude'] || '').trim();
    if (!lat || !lng) {
      return;
    }
    const current = (this.draft()['gps_location'] || '').trim();
    if (current && !isGeneratedMapsUrl(current)) {
      return;
    }
    this.draft()['gps_location'] = googleMapsUrl(lat, lng);
  }

  protected isMaster(key: string): boolean {
    return MASTER_KEYS.has(key);
  }

  protected readonly ddOpen = signal('');

  protected isDownDropdown(key: string): boolean {
    return key === 'facility_type';
  }

  protected ddToggle(key: string, event: Event): void {
    event.preventDefault();
    this.ddOpen.update((open) => (open === key ? '' : key));
  }

  protected ddOptions(key: string): { value: string; label: string }[] {
    const options = [{ value: '', label: this.masterPlaceholder(key) }];
    const orphan = this.orphanMasterValue(key);
    if (orphan) {
      options.push({ value: orphan, label: `${orphan} (in data)` });
    }
    for (const item of this.masterOptions(key)) {
      options.push({ value: this.masterBindValue(key, item), label: this.masterLabel(key, item) });
    }
    return options;
  }

  protected ddLabel(key: string): string {
    const current = (this.draft()[key] || '').trim();
    const match = this.ddOptions(key).find((opt) => opt.value === current);
    return match ? match.label : current || this.masterPlaceholder(key);
  }

  protected ddPick(key: string, value: string): void {
    this.draft()[key] = value;
    this.ddOpen.set('');
  }

  protected onDocumentClick(event: Event): void {
    if (this.ddOpen() && !(event.target as HTMLElement | null)?.closest?.('.dd')) {
      this.ddOpen.set('');
    }
  }

  protected masterLocked(key: string): boolean {
    return DISTRICT_SCOPED_KEYS.has(key) && !this.selectedDistrict();
  }

  protected masterPlaceholder(key: string): string {
    if (this.masterLocked(key)) {
      return 'Set the district first';
    }
    if (key === 'district') {
      return 'Select district…';
    }
    if (key === 'constituency') {
      return 'Select Vidhan Sabha…';
    }
    if (key === 'subdivision') {
      return 'Select sub division…';
    }
    if (key === 'block') {
      return 'Select block…';
    }
    if (key === 'panchayat') {
      return 'Select panchayat…';
    }
    if (key === 'fund') {
      return 'Select source of fund…';
    }
    if (key === 'facility_type') {
      return 'Auto-detect from project name';
    }
    if (key === 'agency') {
      return 'Select agency…';
    }
    return 'Select…';
  }

  protected masterOptions(key: string): NameRow[] {
    if (key === 'district') {
      const rows = this.masterDistricts();
      if (rows.length) {
        return rows;
      }
      return this.districts().map((item) => ({
        id: 0,
        name: item.name,
        projects: item.count,
      }));
    }
    if (key === 'constituency') {
      return this.inSelectedDistrict(this.masterConstituencies());
    }
    if (key === 'subdivision') {
      return this.inSelectedDistrict(this.masterSubdivisions());
    }
    if (key === 'block') {
      return this.inSelectedDistrict(this.masterBlocks());
    }
    if (key === 'panchayat') {
      return this.inSelectedDistrict(this.masterPanchayats());
    }
    if (key === 'fund') {
      return this.masterSchemes();
    }
    if (key === 'facility_type') {
      return this.masterFacilities();
    }
    if (key === 'agency') {
      return this.masterAgencies();
    }
    return [];
  }

  protected masterBindValue(key: string, item: NameRow): string {
    if (key === 'fund') {
      const current = (this.draft()['fund'] || '').trim();
      if (current && this.sameText(current, item.name) && !this.sameText(current, item.code || '')) {
        return item.name;
      }
      return item.code || item.name;
    }
    return item.name;
  }

  protected masterLabel(key: string, item: NameRow): string {
    if (key === 'fund') {
      const code = (item.code || '').trim();
      const name = (item.name || '').trim();
      if (code && name && !this.sameText(code, name)) {
        return `${code} · ${name}`;
      }
      return name || code;
    }
    return item.name;
  }

  protected orphanMasterValue(key: string): string {
    const current = (this.draft()[key] || '').trim();
    if (!current || this.masterLocked(key)) {
      return '';
    }
    const matched = this.masterOptions(key).some((item) => {
      if (key === 'fund') {
        return this.sameText(current, item.code || '') || this.sameText(current, item.name);
      }
      return this.sameText(current, item.name);
    });
    return matched ? '' : current;
  }

  protected geoNote(key: string): string {
    if (key !== 'constituency' && key !== 'block') {
      return '';
    }
    const geo = this.officialGeo();
    const name = (this.draft()[key] || '').trim();
    if (!geo || !name) {
      return '';
    }
    const places = key === 'block' ? geo.blocks : geo.constituencies;
    return officialPlaceNote(places, this.selectedDistrict(), name, geo.district_aliases || {}, key);
  }

  protected onFile(event: Event): void {
    const input = event.target as HTMLInputElement;
    const file = input.files?.[0] ?? null;
    const tooLarge = this.fileLimits.errorFor(file, 'document');
    if (tooLarge) {
      this.fileError.set(tooLarge);
      input.value = '';
      this.loaFile.emit(null);
      return;
    }
    this.fileError.set('');
    this.loaFile.emit(file);
  }

  private selectedDistrict(): string {
    return (this.draft()['district'] || '').trim();
  }

  private inSelectedDistrict(rows: NameRow[]): NameRow[] {
    const district = this.selectedDistrict();
    if (!district) {
      return [];
    }
    return rows.filter((item) => this.sameText(item.district || '', district));
  }

  private sameText(left: string, right: string): boolean {
    return left.trim().toLowerCase() === right.trim().toLowerCase();
  }
}
