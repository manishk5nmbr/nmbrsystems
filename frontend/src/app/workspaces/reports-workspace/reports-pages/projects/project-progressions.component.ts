import { Component, effect, inject, input, output, signal } from '@angular/core';
import { AsyncPipe } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { AuthService } from '../../../gpms-workspace/gpms-services/authService.service';
import { Btn } from '../../../../shared/components/btn/btn';
import {
  PhotoCapture,
  PhotoCaptureResult,
} from '../../../../shared/components/photo-capture/photo-capture';
import { openGoogleMapDialog } from '../../../../shared/components/photo-capture/photo-location';
import { Spinner } from '../../../../shared/components/spinner/spinner';
import { UploadHint } from '../../../../shared/components/upload-hint/upload-hint';
import { FileLimitsService } from '../../reports-services/file-limits.service';
import { ProtectedFileService } from '../../../../shared/components/protected-file/protected-file.service';
import { ProtectedSrcPipe } from '../../../../shared/components/protected-file/protected-src.pipe';
import {
  ProgressionPhoto,
  ProgressionStatusOption,
  ProjectProgression,
  ReportsApiService,
  localIsoDate,
} from '../../reports-services/reports-api.service';
import { dateInputValue, displayReportDate } from '../../reports-services/reports-date';

@Component({
  selector: 'app-project-progressions',
  imports: [FormsModule, Btn, Spinner, PhotoCapture, UploadHint, ProtectedSrcPipe, AsyncPipe],
  host: {
    '[class.progressions--nested]': 'layout() === "nested"',
  },
  styles: `
    :host {
      display: block;
      height: fit-content;
    }

    :host.progressions--nested {
      min-height: 0;
      padding: 0.8rem 0.9rem 0.85rem;
      border: 1px solid #d5dbe6;
      border-radius: 10px;
      background: #fff;
      box-shadow: 0 1px 2px rgb(15 23 42 / 0.05);
    }

    :host.progressions--nested .kicker {
      padding-bottom: 0.5rem;
      margin-bottom: 0.1rem;
      border-bottom: 1px solid var(--sheet-line, #eceef2);
      color: var(--gpms-text);
    }

    :host.progressions--nested section {
      align-items: stretch;
    }

    :host:not(.progressions--nested) {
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
      width: min(36rem, 100%);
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
    select,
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
      resize: vertical;
      min-height: 3rem;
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
      position: static;
      left: auto;
      cursor: default;
    }

    .prog-table th {
      font-size: 0.65rem;
      letter-spacing: 0.05em;
      text-transform: uppercase;
      color: var(--gpms-text-muted);
      background: var(--sheet-head, #f6f7fb);
    }

    .prog-table td.wrap {
      white-space: normal;
      min-width: 8rem;
      max-width: 14rem;
    }

    .prog-table tr:last-child td {
      border-bottom: 0;
    }

    .badge {
      display: inline-flex;
      align-items: center;
      padding: 0.12rem 0.45rem;
      border-radius: 999px;
      background: #e8eef8;
      color: #1d4f91;
      font-size: 0.7rem;
      font-weight: 700;
    }

    .media-list {
      display: flex;
      flex-wrap: wrap;
      gap: 0.35rem;
      align-items: center;
    }

    .photo-item {
      display: inline-flex;
      align-items: center;
      gap: 0.25rem;
    }

    .thumb {
      width: 2.4rem;
      height: 2.4rem;
      border-radius: 4px;
      object-fit: cover;
      background: #eef1f6;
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

    .hidden-file {
      display: none;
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
          Progression reports
        } @else {
          Progression reports for this project — physical % and financial % on the project are the
          latest cumulative values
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
              Report date
              <input
                type="date"
                name="new-date"
                [(ngModel)]="draft.report_date"
                [min]="isAdmin ? null : monthStart"
                [max]="isAdmin ? null : monthEnd"
              />
            </label>
            <label>
              Status
              <select name="new-status" [(ngModel)]="draft.status">
                <option value="">Select status</option>
                @for (item of statuses(); track item.code) {
                  <option [value]="item.code">{{ item.label }}</option>
                }
              </select>
            </label>
            <label>
              Physical %
              <input name="new-physical" [(ngModel)]="draft.physical_pct" />
            </label>
            <label>
              Financial %
              <input name="new-financial" [(ngModel)]="draft.financial_pct" />
            </label>
            <label class="wide">
              Amount spent (Cr)
              <input name="new-spent" [(ngModel)]="draft.amount_spent" />
            </label>
            <label class="wide">
              Physical status
              <textarea name="new-status-text" rows="2" [(ngModel)]="draft.status_text"></textarea>
            </label>
            <label class="wide">
              Comments
              <textarea name="new-comments" rows="2" [(ngModel)]="draft.comments"></textarea>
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
          Loading progression reports…
        </div>
      } @else if (!items().length) {
        <p class="empty">No progression reports yet.</p>
      } @else {
        <div class="prog-wrap">
          <table class="prog-table">
            <thead>
              <tr>
                <th>Report date</th>
                <th>Updated</th>
                <th>Physical %</th>
                <th>Financial %</th>
                <th>Amount spent (Cr)</th>
                <th>Status</th>
                <th>Comments</th>
                <th>Photos</th>
                <th>Files</th>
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
                      <input
                        type="date"
                        [name]="'date-' + row.id"
                        [(ngModel)]="editDraft.report_date"
                        [min]="isAdmin ? null : monthStart"
                        [max]="isAdmin ? null : monthEnd"
                      />
                    </td>
                    <td>{{ row.updated_date || '—' }}</td>
                    <td>
                      <input [name]="'physical-' + row.id" [(ngModel)]="editDraft.physical_pct" />
                    </td>
                    <td>
                      <input [name]="'financial-' + row.id" [(ngModel)]="editDraft.financial_pct" />
                    </td>
                    <td>
                      <input [name]="'spent-' + row.id" [(ngModel)]="editDraft.amount_spent" />
                    </td>
                    <td>
                      <select [name]="'status-' + row.id" [(ngModel)]="editDraft.status">
                        <option value="">Select status</option>
                        @for (item of statuses(); track item.code) {
                          <option [value]="item.code">{{ item.label }}</option>
                        }
                      </select>
                    </td>
                    <td class="wrap">
                      <textarea
                        [name]="'comments-' + row.id"
                        rows="2"
                        [(ngModel)]="editDraft.comments"
                      ></textarea>
                    </td>
                    <td colspan="2">
                      <textarea
                        [name]="'status-text-' + row.id"
                        rows="2"
                        [(ngModel)]="editDraft.status_text"
                        placeholder="Physical status note"
                      ></textarea>
                    </td>
                    <td>
                      <div class="row-tools">
                        <button type="button" class="ghost" (click)="saveEdit(row)">Save</button>
                        <button type="button" class="ghost" (click)="cancelEdit()">Cancel</button>
                      </div>
                    </td>
                  } @else {
                    <td>{{ formatDate(row.report_date) }}</td>
                    <td>{{ row.updated_date || '—' }}</td>
                    <td>{{ row.physical_pct ? row.physical_pct + '%' : '—' }}</td>
                    <td>{{ row.financial_pct ? row.financial_pct + '%' : '—' }}</td>
                    <td>{{ row.amount_spent || '—' }}</td>
                    <td>
                      @if (row.status_label) {
                        <span class="badge">{{ row.status_label }}</span>
                      } @else {
                        —
                      }
                    </td>
                    <td class="wrap" [title]="row.comments || row.status_text">
                      {{ row.comments || row.status_text || '—' }}
                    </td>
                    <td>
                      <div class="media-list">
                        @for (photo of row.photos; track photo.id) {
                          <span class="photo-item">
                            <button
                              type="button"
                              class="ghost"
                              (click)="
                                files.open(photo.url, photo.original_name || photo.caption, $event)
                              "
                            >
                              <img
                                class="thumb"
                                [src]="photo.url | protectedSrc | async"
                                [alt]="photo.caption || photo.original_name || 'Progress photo'"
                              />
                            </button>
                            @if (photo.latitude && photo.longitude) {
                              <button type="button" class="ghost" (click)="openPhotoMap(photo)">
                                Map
                              </button>
                            }
                            @if (canEditRow(row)) {
                              <button
                                type="button"
                                class="ghost ghost--danger"
                                (click)="removePhoto(row, photo.id)"
                              >
                                ×
                              </button>
                            }
                          </span>
                        }
                        @if (canEditRow(row) && row.photos.length < photoLimit()) {
                          <app-photo-capture
                            [compact]="true"
                            [maxBytes]="fileLimits.imageMaxBytes()"
                            [accept]="fileLimits.imageAccept()"
                            [hint]="fileLimits.imageHint()"
                            (selected)="onPhotoCapture($event, row)"
                          />
                        }
                        @if (
                          !row.photos.length &&
                          !(canEditRow(row) && row.photos.length < photoLimit())
                        ) {
                          —
                        }
                      </div>
                    </td>
                    <td>
                      <div class="media-list">
                        @for (file of row.files; track file.id) {
                          <button
                            type="button"
                            class="ghost"
                            (click)="files.open(file.url, file.original_name, $event)"
                          >
                            {{ file.original_name }}
                          </button>
                          @if (canEditRow(row)) {
                            <button
                              type="button"
                              class="ghost ghost--danger"
                              (click)="removeFile(row, file.id)"
                            >
                              ×
                            </button>
                          }
                        }
                        @if (canEditRow(row) && row.files.length < fileLimit()) {
                          <button type="button" class="ghost" (click)="pickFile('file-' + row.id)">
                            Add
                          </button>
                          <input
                            class="hidden-file"
                            type="file"
                            [accept]="fileLimits.documentAccept()"
                            [id]="'file-' + row.id"
                            (change)="onFile($event, row)"
                          />
                          <app-upload-hint [text]="fileLimits.documentHint()" />
                        }
                        @if (
                          !row.files.length && !(canEditRow(row) && row.files.length < fileLimit())
                        ) {
                          —
                        }
                      </div>
                    </td>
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
            {{ adding() ? 'Cancel add' : 'Add report' }}
          </app-btn>
        </div>
      }
    </section>
  `,
})
export class ProjectProgressions {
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

  protected readonly items = signal<ProjectProgression[]>([]);
  protected readonly statuses = signal<ProgressionStatusOption[]>([]);
  protected readonly photoLimit = signal(6);
  protected readonly fileLimit = signal(6);
  protected readonly loading = signal(false);
  protected readonly savingNew = signal(false);
  protected readonly savingId = signal<number | null>(null);
  protected readonly editingId = signal<number | null>(null);
  protected readonly adding = signal(false);
  protected readonly error = signal('');

  protected draft = this.emptyDraft();
  protected editDraft = this.emptyDraft();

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
      const sub = this.api.progressions(id).subscribe({
        next: (res) => {
          this.items.set(res.items);
          this.statuses.set(res.statuses);
          this.photoLimit.set(res.photo_limit);
          this.fileLimit.set(res.file_limit);
          this.loading.set(false);
        },
        error: () => {
          this.items.set([]);
          this.loading.set(false);
          this.error.set('Could not load progression reports.');
        },
      });
      onCleanup(() => sub.unsubscribe());
    });
  }

  protected canEditRow(row: ProjectProgression): boolean {
    return this.auth.canEditCreated(row.created_date, row.created_by_id);
  }

  protected canDeleteRow(row: ProjectProgression): boolean {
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
      report_date: localIsoDate(),
      physical_pct: '',
      financial_pct: '',
      amount_spent: '',
      status: '',
      status_text: '',
      comments: '',
    };
  }

  protected formatDate(value: string): string {
    return displayReportDate(value);
  }

  protected saveNew(): void {
    const projectId = this.projectId();
    if (!projectId || this.savingNew() || !this.canAddReports) {
      return;
    }
    if (!this.isAdmin && !this.isCurrentMonth(this.draft.report_date)) {
      this.error.set('Engineers can only add progression reports for the current month.');
      return;
    }
    this.savingNew.set(true);
    this.error.set('');
    this.api.createProgression(projectId, this.draft).subscribe({
      next: (res) => {
        this.items.update((rows) => [res.item, ...rows.filter((row) => row.id !== res.item.id)]);
        this.draft = this.emptyDraft();
        this.savingNew.set(false);
        this.adding.set(false);
        this.changed.emit();
      },
      error: (err) => {
        this.savingNew.set(false);
        this.error.set(err?.error?.error || 'Could not save the progression report.');
      },
    });
  }

  protected startEdit(row: ProjectProgression): void {
    if (!this.canEditRow(row)) {
      return;
    }
    this.editingId.set(row.id);
    this.editDraft = {
      report_date: dateInputValue(row.report_date),
      physical_pct: row.physical_pct,
      financial_pct: row.financial_pct,
      amount_spent: row.amount_spent,
      status: row.status,
      status_text: row.status_text,
      comments: row.comments,
    };
  }

  protected cancelEdit(): void {
    this.editingId.set(null);
    this.editDraft = this.emptyDraft();
  }

  protected saveEdit(row: ProjectProgression): void {
    const projectId = this.projectId();
    if (!projectId || this.savingId() || !this.canEditRow(row)) {
      return;
    }
    if (!this.canEditRow(row)) {
      this.error.set('The edit window for this report has ended.');
      return;
    }
    this.savingId.set(row.id);
    this.error.set('');
    this.api.updateProgression(projectId, row.id, this.editDraft).subscribe({
      next: (res) => {
        this.replaceItem(res.item);
        this.editingId.set(null);
        this.savingId.set(null);
        this.changed.emit();
      },
      error: (err) => {
        this.savingId.set(null);
        this.error.set(err?.error?.error || 'Could not update the progression report.');
      },
    });
  }

  protected remove(row: ProjectProgression): void {
    const projectId = this.projectId();
    if (
      !projectId ||
      !this.canDeleteRow(row) ||
      !window.confirm(`Delete the report dated ${this.formatDate(row.report_date)}?`)
    ) {
      return;
    }
    this.api.deleteProgression(projectId, row.id).subscribe({
      next: () => {
        this.items.update((rows) => rows.filter((item) => item.id !== row.id));
        this.changed.emit();
      },
      error: (err) => {
        this.error.set(err?.error?.error || 'Could not delete the progression report.');
      },
    });
  }

  protected pickFile(id: string): void {
    document.getElementById(id)?.click();
  }

  protected onPhotoCapture(result: PhotoCaptureResult, row: ProjectProgression): void {
    const projectId = this.projectId();
    if (!result.file || !projectId || !this.canEditRow(row)) {
      return;
    }
    this.error.set('');
    this.api
      .uploadProgressionPhoto(projectId, row.id, result.file, result.address || '', {
        latitude: result.latitude,
        longitude: result.longitude,
        address: result.address,
      })
      .subscribe({
        next: (res) => this.replaceItem(res.item),
        error: (err) => {
          this.error.set(err?.error?.error || 'Could not upload the photo.');
        },
      });
  }

  protected openPhotoMap(photo: ProgressionPhoto): void {
    if (!photo.latitude || !photo.longitude) {
      return;
    }
    openGoogleMapDialog(photo.latitude, photo.longitude, photo.address || '');
  }

  protected onFile(event: Event, row: ProjectProgression): void {
    const input = event.target as HTMLInputElement;
    const file = input.files?.[0];
    input.value = '';
    const projectId = this.projectId();
    if (!file || !projectId || !this.canEditRow(row)) {
      return;
    }
    const tooLarge = this.fileLimits.errorFor(file, 'document');
    if (tooLarge) {
      this.error.set(tooLarge);
      return;
    }
    this.error.set('');
    this.api.uploadProgressionFile(projectId, row.id, file).subscribe({
      next: (res) => this.replaceItem(res.item),
      error: (err) => {
        this.error.set(err?.error?.error || 'Could not upload the file.');
      },
    });
  }

  protected removePhoto(row: ProjectProgression, photoId: number): void {
    const projectId = this.projectId();
    if (!projectId || !this.canEditRow(row)) {
      return;
    }
    this.api.deleteProgressionPhoto(projectId, row.id, photoId).subscribe({
      next: (res) => this.replaceItem(res.item),
      error: (err) => {
        this.error.set(err?.error?.error || 'Could not remove the photo.');
      },
    });
  }

  protected removeFile(row: ProjectProgression, fileId: number): void {
    const projectId = this.projectId();
    if (!projectId || !this.canEditRow(row)) {
      return;
    }
    this.api.deleteProgressionFile(projectId, row.id, fileId).subscribe({
      next: (res) => this.replaceItem(res.item),
      error: (err) => {
        this.error.set(err?.error?.error || 'Could not remove the file.');
      },
    });
  }

  private replaceItem(item: ProjectProgression): void {
    this.items.update((rows) => {
      const next = rows.map((row) => (row.id === item.id ? item : row));
      next.sort((a, b) => b.report_date.localeCompare(a.report_date) || b.id - a.id);
      return next;
    });
  }
}
