import { NgTemplateOutlet } from '@angular/common';
import { Component, input, output, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';

export interface FormFieldRef {
  key: string;
  label: string;
}

export interface FormCluster {
  title: string;
  hint?: string;
  rows: FormFieldRef[][];
}

export interface FormSection {
  id: string;
  title: string;
  hint?: string;
  rows?: FormFieldRef[][];
  clusters?: FormCluster[];
}

const DATE_KEYS = new Set([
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
  'revised_aa_comments',
  'current_status',
  'remarks',
]);
const REQUIRED_KEYS = new Set(['district', 'project_name', 'revised_aa_comments']);

export const FORM_SECTIONS: FormSection[] = [
  {
    id: 'place',
    title: 'Location',
    hint: 'Where this work sits',
    rows: [
      [
        { key: 'district', label: 'District' },
        { key: 'constituency', label: 'Vidhan Sabha' },
      ],
      [
        { key: 'block', label: 'Block' },
        { key: 'location', label: 'Location' },
      ],
    ],
  },
  {
    id: 'work',
    title: 'Work',
    hint: 'What is being built, and how it is funded',
    rows: [
      [
        { key: 'fund', label: 'Source of fund' },
        { key: 'project_group_name', label: 'Project group' },
      ],
      [{ key: 'project_name', label: 'Name of project' }],
      [{ key: 'description', label: 'Description' }],
      [{ key: 'project_letter_num', label: 'Project letter no.' }],
    ],
  },
  {
    id: 'aa',
    title: 'Administrative approval',
    hint: 'Sanctioned amount, then revision if any',
    rows: [[{ key: 'aa_amount', label: 'A.A. amount (Cr)' }]],
    clusters: [
      {
        title: 'Revised A.A.',
        hint: 'Fill amount, date and comments together',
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
    hint: 'NIT → TEC → financial bid → LoA',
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
    hint: 'Agency, amounts and dates',
    rows: [
      [{ key: 'agency', label: 'Name of agency' }],
      [
        { key: 'agreement_amount', label: 'Agreement amount (Cr)' },
        { key: 'revised_amount', label: 'Revised amount (Cr)' },
      ],
      [
        { key: 'agreement_date', label: 'Agreement date' },
        { key: 'work_order_date', label: 'Work order date' },
      ],
    ],
  },
  {
    id: 'execution',
    title: 'Execution',
    hint: 'Start, duration and completion',
    rows: [
      [{ key: 'start_date', label: 'Date of start' }],
      [
        { key: 'duration_tentative', label: 'Tentative duration (months)' },
        { key: 'duration_actual', label: 'Actual duration (months)' },
      ],
      [
        { key: 'completion_date', label: 'Date of completion' },
        { key: 'expected_completion', label: 'Expected completion' },
      ],
      [{ key: 'current_status', label: 'Current status' }],
      [{ key: 'remarks', label: 'Remarks' }],
    ],
  },
];

@Component({
  selector: 'app-project-metadata-fields',
  imports: [FormsModule, NgTemplateOutlet],
  styles: `
    :host {
      display: block;
    }

    .meta-section {
      margin: 0 0 0.75rem;
      padding: 0;
      border: 1px solid var(--sheet-line, #eceef2);
      border-radius: 12px;
      background: #fff;
      overflow: hidden;
    }

    .meta-section__toggle {
      display: flex;
      align-items: flex-start;
      justify-content: space-between;
      gap: 0.75rem;
      width: 100%;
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
      width: 100%;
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

    .file-link {
      text-decoration: none;
    }

    .file-link:hover {
      text-decoration: underline;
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
    @for (section of sections; track section.id) {
      <section class="meta-section" [class.meta-section--open]="isOpen(section.id)">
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

    <ng-template #rowTpl let-row="row">
      <div class="meta-row" [class.meta-row--2]="row.length > 1">
        @for (field of row; track field.key) {
          <label [class.wide]="isWide(field, row)">
            {{ field.label }}{{ requiredMark(field.key) }}
            @if (mode() === 'create' && field.key === 'district') {
              <select
                [(ngModel)]="draft()[field.key]"
                [name]="prefix() + field.key"
                [disabled]="disabled()"
              >
                <option value="">Select district…</option>
                @for (item of districts(); track item.name) {
                  <option [value]="item.name">{{ item.name }}</option>
                }
              </select>
            } @else if (isFile(field.key)) {
              <div class="file-row">
                @if (!loaRemoved() && !pendingFileName() && loaFileUrl()) {
                  <a class="file-link" [href]="loaFileUrl()" target="_blank" rel="noopener">{{
                    loaFileName() || 'Open file'
                  }}</a>
                  @if (!disabled()) {
                    <button type="button" class="ghost" (click)="loaRemove.emit()">Remove</button>
                  }
                }
                <input
                  type="file"
                  [name]="prefix() + field.key"
                  [disabled]="disabled()"
                  (change)="onFile($event)"
                />
                @if (pendingFileName()) {
                  <span class="file-name">{{ pendingFileName() }}</span>
                }
              </div>
            } @else if (isNote(field.key)) {
              <input
                [(ngModel)]="draft()[field.key]"
                [name]="prefix() + field.key"
                [attr.list]="prefix() + 'loa-note'"
                placeholder="Yes / No / comments"
                [disabled]="disabled()"
              />
            } @else if (isDate(field.key)) {
              <input
                type="date"
                [(ngModel)]="draft()[field.key]"
                [name]="prefix() + field.key"
                [disabled]="disabled()"
              />
            } @else if (isTextarea(field.key)) {
              <textarea
                rows="3"
                [(ngModel)]="draft()[field.key]"
                [name]="prefix() + field.key"
                [disabled]="disabled()"
              ></textarea>
            } @else {
              <input
                [(ngModel)]="draft()[field.key]"
                [name]="prefix() + field.key"
                [disabled]="disabled()"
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
  readonly mode = input<'create' | 'edit'>('edit');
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

  protected readonly sections = FORM_SECTIONS;
  private readonly openIds = signal(new Set(this.defaultOpenIds()));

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

  protected onFile(event: Event): void {
    const input = event.target as HTMLInputElement;
    this.loaFile.emit(input.files?.[0] ?? null);
  }
}
