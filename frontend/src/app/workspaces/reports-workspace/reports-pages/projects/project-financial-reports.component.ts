import { Component, effect, inject, input, output, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { AuthService } from '../../../gpms-workspace/gpms-services/authService.service';
import { Btn } from '../../../../shared/components/btn/btn';
import { Spinner } from '../../../../shared/components/spinner/spinner';
import { UploadHint } from '../../../../shared/components/upload-hint/upload-hint';
import { FileLimitsService } from '../../reports-services/file-limits.service';
import { ProtectedFileService } from '../../../../shared/components/protected-file/protected-file.service';
import {
  FinancialReportRow,
  ReportsApiService,
  localIsoDate,
} from '../../reports-services/reports-api.service';
import { dateInputValue, displayReportDate } from '../../reports-services/reports-date';

@Component({
  selector: 'app-project-financial-reports',
  imports: [FormsModule, Btn, Spinner, UploadHint],
  host: {
    '[class.financial--nested]': 'layout() === "nested"',
  },
  styles: `
    :host {
      display: block;
      height: fit-content;
    }

    :host.financial--nested {
      min-height: 0;
      margin-top: 0;
      padding: 0.8rem 0.9rem 0.85rem;
      border: 1px solid #d5dbe6;
      border-radius: 10px;
      background: #fff;
      box-shadow: 0 1px 2px rgb(15 23 42 / 0.05);
    }

    :host.financial--nested .kicker {
      padding-bottom: 0.5rem;
      margin-bottom: 0.1rem;
      border-bottom: 1px solid var(--sheet-line, #eceef2);
      color: var(--gpms-text);
    }

    :host.financial--nested section {
      align-items: stretch;
    }

    :host:not(.financial--nested) {
      margin: 0;
      padding: 0;
      border: 0;
    }

    section {
      display: flex;
      flex-direction: column;
      align-items: flex-start;
      gap: 0.4rem;
      height: fit-content;
    }

    .kicker {
      margin: 0;
      font-size: 0.68rem;
      font-weight: 700;
      letter-spacing: 0.06em;
      text-transform: uppercase;
      color: var(--gpms-text-muted);
    }

    .status,
    .empty {
      display: flex;
      align-items: center;
      gap: 0.45rem;
      margin: 0;
      font-size: 0.8rem;
      color: var(--gpms-text-muted);
    }

    .error {
      margin: 0;
      font-size: 0.8rem;
      color: #b42318;
    }

    .add-bar {
      display: flex;
      justify-content: flex-start;
      margin: 0;
    }

    .composer {
      width: min(44rem, 100%);
      margin: 0;
      padding: 0.75rem;
      border: 1px solid var(--gpms-border, #eceef2);
      border-radius: 10px;
      background: #fff;
    }

    .grid {
      display: grid;
      grid-template-columns: 1fr 1fr;
      gap: 0.55rem 0.75rem;
    }

    label {
      display: flex;
      flex-direction: column;
      gap: 0.2rem;
      font-size: 0.7rem;
      font-weight: 700;
      color: var(--gpms-text-muted);
    }

    .wide {
      grid-column: 1 / -1;
    }

    input,
    textarea {
      width: 100%;
      border: 1px solid var(--gpms-border-strong, #d0d5dd);
      border-radius: 8px;
      padding: 0.35rem 0.5rem;
      font: inherit;
      font-size: 0.8rem;
      color: var(--gpms-text);
      background: #fff;
    }

    textarea {
      min-height: 3.6rem;
      resize: vertical;
    }

    .file-row {
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      gap: 0.45rem;
    }

    .file-link {
      padding: 0;
      border: 0;
      background: none;
      color: var(--gpms-primary);
      font: inherit;
      font-weight: 600;
      cursor: pointer;
    }

    .file-name {
      font-weight: 600;
      color: var(--gpms-text);
    }

    .actions {
      display: flex;
      justify-content: flex-end;
      gap: 0.65rem;
      margin-top: 0.65rem;
    }

    .prog-wrap {
      overflow: auto;
      width: max-content;
      max-width: 100%;
      height: auto;
      border: 1px solid var(--sheet-line, #eceef2);
      border-radius: 8px;
      background: #fff;
    }

    .prog-table {
      width: max-content;
      border-collapse: collapse;
      table-layout: auto;
      font-size: 0.78rem;
    }

    .prog-table th,
    .prog-table td {
      text-align: left;
      width: auto;
      min-width: 0;
      max-width: none;
      height: auto;
      padding: 0.35rem 0.55rem;
      border-bottom: 1px solid var(--sheet-line, #eceef2);
      vertical-align: top;
      white-space: nowrap;
    }

    .prog-table td.wrap,
    .prog-table td.wrap textarea {
      white-space: normal;
      min-width: 12rem;
      max-width: 22rem;
    }

    .prog-table th {
      font-size: 0.65rem;
      letter-spacing: 0.05em;
      text-transform: uppercase;
      color: var(--gpms-text-muted);
      background: var(--sheet-head, #f6f7fb);
    }

    .prog-table tr:last-child td {
      border-bottom: 0;
    }

    .ghost {
      border: 0;
      background: transparent;
      color: var(--gpms-primary);
      font: inherit;
      font-size: 0.75rem;
      font-weight: 600;
      cursor: pointer;
      padding: 0;
    }

    .ghost--danger {
      color: #b42318;
    }

    .row-tools {
      display: flex;
      flex-direction: column;
      gap: 0.25rem;
      align-items: flex-start;
    }
  `,
  template: `
    <section>
      <p class="kicker">
        @if (layout() === 'nested') {
          Financial reports
        } @else {
          Financial reports — bills submitted at HQ
          @if ((canAddReports || canEdit || canDeleteReports) && !isAdmin) {
            · add is this month; you can edit or delete only your own records within the access
            window
          }
        }
      </p>
      @if (error()) {
        <p class="error">{{ error() }}</p>
      }
      @if (canAddReports && adding()) {
        <form class="composer" (submit)="$event.preventDefault(); saveNew()">
          <div class="grid">
            <label>
              Bill amount (in Cr.)
              <input name="new-bill-amount" [(ngModel)]="draft.bill_amount" />
            </label>
            <label>
              Bill proof (optional)
              <input
                type="file"
                name="new-bill-proof"
                [accept]="fileLimits.mixedAccept()"
                (change)="onDraftFile($event)"
              />
              <app-upload-hint [text]="fileLimits.mixedHint()" />
              @if (draftFile) {
                <span class="file-name">{{ draftFile.name }}</span>
              }
            </label>
            <label>
              Bill date
              <input type="date" name="new-bill-date" [(ngModel)]="draft.bill_date" />
            </label>
            <label>
              Bill submitted date
              <input
                type="date"
                name="new-bill-submitted"
                [(ngModel)]="draft.bill_submitted_date"
                [min]="isAdmin ? null : monthStart"
                [max]="isAdmin ? null : monthEnd"
              />
            </label>
            <label>
              Bill reimbursed date
              <input
                type="date"
                name="new-bill-reimbursed"
                [(ngModel)]="draft.bill_reimbursed_date"
              />
            </label>
            <label class="wide">
              Remarks
              <textarea name="new-bill-remarks" [(ngModel)]="draft.remarks"></textarea>
            </label>
          </div>
          <div class="actions">
            <app-btn size="sm" (click)="saveNew()" [loading]="savingNew()" [disabled]="savingNew()">
              {{ savingNew() ? 'Saving…' : 'Save report' }}
            </app-btn>
          </div>
        </form>
      }
      @if (loading()) {
        <div class="status">
          <app-spinner size="sm" />
          Loading financial reports…
        </div>
      } @else if (!items().length) {
        <p class="empty">No financial reports yet.</p>
      } @else {
        <div class="prog-wrap">
          <table class="prog-table">
            <thead>
              <tr>
                <th>Bill amount (in Cr.)</th>
                <th>Bill proof</th>
                <th>Bill date</th>
                <th>Bill submitted date</th>
                <th>Bill reimbursed date</th>
                <th>Remarks</th>
                <th>Updated</th>
                <th>By</th>
                @if (canEdit || canDeleteReports) {
                  <th></th>
                }
              </tr>
            </thead>
            <tbody>
              @for (row of items(); track row.id) {
                <tr>
                  @if (editingId() === row.id) {
                    <td>
                      <input [name]="'fin-amt-' + row.id" [(ngModel)]="editDraft.bill_amount" />
                    </td>
                    <td>
                      <div class="file-row">
                        @if (row.bill_proof_url && !removeProof) {
                          <button
                            type="button"
                            class="file-link"
                            (click)="files.open(row.bill_proof_url, row.bill_proof, $event)"
                          >
                            {{ row.bill_proof || 'Open' }}
                          </button>
                          <button type="button" class="ghost ghost--danger" (click)="clearProof()">
                            Remove
                          </button>
                        }
                        <input
                          type="file"
                          [name]="'fin-proof-' + row.id"
                          [accept]="fileLimits.mixedAccept()"
                          (change)="onEditFile($event)"
                        />
                        <app-upload-hint [text]="fileLimits.mixedHint()" />
                        @if (editFile) {
                          <span class="file-name">{{ editFile.name }}</span>
                        }
                      </div>
                    </td>
                    <td>
                      <input
                        type="date"
                        [name]="'fin-bdate-' + row.id"
                        [(ngModel)]="editDraft.bill_date"
                      />
                    </td>
                    <td>
                      <input
                        type="date"
                        [name]="'fin-sub-' + row.id"
                        [(ngModel)]="editDraft.bill_submitted_date"
                        [min]="isAdmin ? null : monthStart"
                        [max]="isAdmin ? null : monthEnd"
                      />
                    </td>
                    <td>
                      <input
                        type="date"
                        [name]="'fin-reimb-' + row.id"
                        [(ngModel)]="editDraft.bill_reimbursed_date"
                      />
                    </td>
                    <td class="wrap">
                      <textarea
                        [name]="'fin-remarks-' + row.id"
                        [(ngModel)]="editDraft.remarks"
                      ></textarea>
                    </td>
                    <td>{{ row.updated_date || '—' }}</td>
                    <td>{{ row.created_by || '—' }}</td>
                    <td>
                      <div class="row-tools">
                        <button type="button" class="ghost" (click)="saveEdit(row)">Save</button>
                        <button type="button" class="ghost" (click)="cancelEdit()">Cancel</button>
                      </div>
                    </td>
                  } @else {
                    <td>{{ row.bill_amount || row.bill_amount_hq || '—' }}</td>
                    <td>
                      @if (row.bill_proof_url) {
                        <button
                          type="button"
                          class="file-link"
                          (click)="files.open(row.bill_proof_url, row.bill_proof, $event)"
                        >
                          {{ row.bill_proof || 'Open' }}
                        </button>
                      } @else {
                        —
                      }
                    </td>
                    <td>{{ formatDate(row.bill_date) }}</td>
                    <td>{{ formatDate(row.bill_submitted_date) }}</td>
                    <td>{{ formatDate(row.bill_reimbursed_date) }}</td>
                    <td class="wrap">{{ row.remarks || '—' }}</td>
                    <td>{{ row.updated_date || '—' }}</td>
                    <td>{{ row.created_by || '—' }}</td>
                    @if (canEdit || canDeleteReports) {
                      <td>
                        <div class="row-tools">
                          @if (canEditRow(row)) {
                            <button type="button" class="ghost" (click)="startEdit(row)">
                              Edit
                            </button>
                          }
                          @if (canDeleteRow(row)) {
                            <button type="button" class="ghost ghost--danger" (click)="remove(row)">
                              Delete
                            </button>
                          }
                        </div>
                      </td>
                    }
                  }
                </tr>
              }
            </tbody>
          </table>
        </div>
      }
      @if (canAddReports) {
        <div class="add-bar">
          <app-btn size="sm" variant="ghost" (click)="adding.set(!adding())">
            {{ adding() ? 'Cancel add' : 'Add financial report' }}
          </app-btn>
        </div>
      }
    </section>
  `,
})
export class ProjectFinancialReports {
  private readonly api = inject(ReportsApiService);
  private readonly auth = inject(AuthService);
  protected readonly fileLimits = inject(FileLimitsService);
  protected readonly files = inject(ProtectedFileService);

  readonly projectId = input<number | null>(null);
  readonly layout = input<'nested' | 'panel'>('panel');
  readonly changed = output<void>();
  protected readonly isAdmin = this.auth.isAdmin();
  protected readonly canAddReports = this.auth.canAdd();
  protected readonly canEdit = this.auth.canEditProgressions();
  protected readonly canDeleteReports = this.auth.canDeleteRecords();
  protected readonly monthStart = this.monthBound('start');
  protected readonly monthEnd = this.monthBound('end');

  protected readonly items = signal<FinancialReportRow[]>([]);
  protected readonly loading = signal(false);
  protected readonly savingNew = signal(false);
  protected readonly savingId = signal<number | null>(null);
  protected readonly editingId = signal<number | null>(null);
  protected readonly adding = signal(false);
  protected readonly error = signal('');

  protected draft = this.emptyDraft();
  protected editDraft = this.emptyDraft();
  protected draftFile: File | null = null;
  protected editFile: File | null = null;
  protected removeProof = false;

  constructor() {
    effect((onCleanup) => {
      const id = this.projectId();
      if (!id) {
        this.items.set([]);
        this.loading.set(false);
        return;
      }
      this.loading.set(true);
      this.error.set('');
      this.editingId.set(null);
      this.adding.set(false);
      this.draft = this.emptyDraft();
      this.draftFile = null;
      const sub = this.api.projectFinancialReports(id).subscribe({
        next: (res) => {
          this.items.set(res.items);
          this.loading.set(false);
        },
        error: () => {
          this.items.set([]);
          this.loading.set(false);
          this.error.set('Could not load financial reports.');
        },
      });
      onCleanup(() => sub.unsubscribe());
    });
  }

  protected canEditRow(row: FinancialReportRow): boolean {
    return this.auth.canEditCreated(row.created_date, row.created_by_id);
  }

  protected canDeleteRow(row: FinancialReportRow): boolean {
    return this.auth.canDeleteCreated(row.created_date, row.created_by_id);
  }

  protected isCurrentMonth(value: string): boolean {
    return (value || '').slice(0, 7) === localIsoDate().slice(0, 7);
  }

  private monthBound(which: 'start' | 'end'): string {
    const now = new Date();
    const year = now.getFullYear();
    const month = now.getMonth();
    if (which === 'start') {
      return localIsoDate(new Date(year, month, 1));
    }
    return localIsoDate(new Date(year, month + 1, 0));
  }

  private emptyDraft() {
    return {
      bill_amount: '',
      bill_date: '',
      bill_submitted_date: localIsoDate(),
      bill_reimbursed_date: '',
      remarks: '',
    };
  }

  protected formatDate(value: string): string {
    return displayReportDate(value);
  }

  protected onDraftFile(event: Event): void {
    const input = event.target as HTMLInputElement;
    const file = input.files?.[0] ?? null;
    const tooLarge = this.fileLimits.errorFor(file, 'mixed');
    if (tooLarge) {
      this.error.set(tooLarge);
      this.draftFile = null;
      input.value = '';
      return;
    }
    this.draftFile = file;
  }

  protected onEditFile(event: Event): void {
    const input = event.target as HTMLInputElement;
    const file = input.files?.[0] ?? null;
    const tooLarge = this.fileLimits.errorFor(file, 'mixed');
    if (tooLarge) {
      this.error.set(tooLarge);
      this.editFile = null;
      input.value = '';
      return;
    }
    this.editFile = file;
    if (this.editFile) {
      this.removeProof = false;
    }
  }

  protected clearProof(): void {
    this.editFile = null;
    this.removeProof = true;
  }

  protected saveNew(): void {
    const projectId = this.projectId();
    if (!projectId || this.savingNew() || !this.canAddReports) {
      return;
    }
    if (!this.isAdmin && !this.isCurrentMonth(this.draft.bill_submitted_date)) {
      this.error.set('Engineers can only add financial reports for the current month.');
      return;
    }
    this.savingNew.set(true);
    this.error.set('');
    this.api.createProjectFinancialReport(projectId, this.draft, this.draftFile).subscribe({
      next: (res) => {
        this.items.update((rows) => [res.item, ...rows.filter((row) => row.id !== res.item.id)]);
        this.draft = this.emptyDraft();
        this.draftFile = null;
        this.savingNew.set(false);
        this.adding.set(false);
        this.changed.emit();
      },
      error: (err) => {
        this.savingNew.set(false);
        this.error.set(err?.error?.error || 'Could not save the financial report.');
      },
    });
  }

  protected startEdit(row: FinancialReportRow): void {
    if (!this.canEditRow(row)) {
      return;
    }
    this.editingId.set(row.id);
    this.editFile = null;
    this.removeProof = false;
    this.editDraft = {
      bill_amount: row.bill_amount || row.bill_amount_hq || '',
      bill_date: dateInputValue(row.bill_date),
      bill_submitted_date: dateInputValue(row.bill_submitted_date),
      bill_reimbursed_date: dateInputValue(row.bill_reimbursed_date),
      remarks: row.remarks || '',
    };
  }

  protected cancelEdit(): void {
    this.editingId.set(null);
    this.editDraft = this.emptyDraft();
    this.editFile = null;
    this.removeProof = false;
  }

  protected saveEdit(row: FinancialReportRow): void {
    if (this.savingId() || !this.canEditRow(row)) {
      return;
    }
    if (!this.canEditRow(row)) {
      this.error.set('The edit window for this report has ended.');
      return;
    }
    this.savingId.set(row.id);
    this.error.set('');
    this.api
      .updateFinancialReport(row.id, this.editDraft, this.editFile, this.removeProof)
      .subscribe({
        next: (res) => {
          this.replaceItem(res.item);
          this.editingId.set(null);
          this.savingId.set(null);
          this.editFile = null;
          this.removeProof = false;
          this.changed.emit();
        },
        error: (err) => {
          this.savingId.set(null);
          this.error.set(err?.error?.error || 'Could not update the financial report.');
        },
      });
  }

  protected remove(row: FinancialReportRow): void {
    if (
      !this.canDeleteRow(row) ||
      !window.confirm(
        `Delete the financial report dated ${this.formatDate(row.bill_submitted_date)}?`,
      )
    ) {
      return;
    }
    this.api.deleteFinancialReport(row.id).subscribe({
      next: () => {
        this.items.update((rows) => rows.filter((item) => item.id !== row.id));
        this.changed.emit();
      },
      error: (err) => {
        this.error.set(err?.error?.error || 'Could not delete the financial report.');
      },
    });
  }

  private replaceItem(item: FinancialReportRow): void {
    this.items.update((rows) => {
      const next = rows.map((row) => (row.id === item.id ? item : row));
      next.sort(
        (a, b) =>
          (b.bill_submitted_date || '').localeCompare(a.bill_submitted_date || '') || b.id - a.id,
      );
      return next;
    });
  }
}
