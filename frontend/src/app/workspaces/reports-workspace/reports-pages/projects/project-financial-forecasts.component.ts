import { Component, effect, inject, input, output, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { AuthService } from '../../../gpms-workspace/gpms-services/authService.service';
import { Btn } from '../../../../shared/components/btn/btn';
import { Spinner } from '../../../../shared/components/spinner/spinner';
import {
  FinancialForecastRow,
  ReportsApiService,
  localIsoDate,
} from '../../reports-services/reports-api.service';

@Component({
  selector: 'app-project-financial-forecasts',
  imports: [FormsModule, Btn, Spinner],
  host: {
    '[class.forecasts--nested]': 'layout() === "nested"',
  },
  styles: `
    :host {
      display: block;
      height: fit-content;
    }

    :host.forecasts--nested {
      min-height: 0;
      margin-top: 0;
      padding: 0.8rem 0.9rem 0.85rem;
      border: 1px solid #d5dbe6;
      border-radius: 10px;
      background: #fff;
      box-shadow: 0 1px 2px rgb(15 23 42 / 0.05);
    }

    :host.forecasts--nested .kicker {
      padding-bottom: 0.5rem;
      margin-bottom: 0.1rem;
      border-bottom: 1px solid var(--sheet-line, #eceef2);
      color: var(--gpms-text);
    }

    :host.forecasts--nested section {
      align-items: stretch;
    }

    :host:not(.forecasts--nested) {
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
      min-height: 4.2rem;
      resize: vertical;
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
      min-width: 14rem;
      max-width: 28rem;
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
          Financial forecasts
        } @else {
          Financial forecasts — expenditure and fund requirement
          @if ((canAddReports || canEdit || canDeleteReports) && !isAdmin) {
            · add is this month; you can edit or delete only your own records within the access window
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
              Total expenditure incurred (in Cr.)
              <input name="new-expenditure" [(ngModel)]="draft.expenditure" />
            </label>
            <label>
              Expenditure as of month
              <input
                type="month"
                name="new-exp-month"
                [(ngModel)]="draft.expenditure_as_of_month"
                [min]="isAdmin ? null : monthKey"
                [max]="isAdmin ? null : monthKey"
              />
            </label>
            <label>
              Fund required (in Cr.)
              <input name="new-fund-required" [(ngModel)]="draft.fund_required" />
            </label>
            <label>
              Fund required month
              <input
                type="month"
                name="new-fund-month"
                [(ngModel)]="draft.fund_required_month"
                [min]="isAdmin ? null : monthKey"
                [max]="isAdmin ? null : monthKey"
              />
            </label>
            <label class="wide">
              Remarks
              <textarea name="new-forecast-remarks" [(ngModel)]="draft.remarks"></textarea>
            </label>
          </div>
          <div class="actions">
            <app-btn size="sm" (click)="saveNew()" [loading]="savingNew()" [disabled]="savingNew()">
              {{ savingNew() ? 'Saving…' : 'Save forecast' }}
            </app-btn>
          </div>
        </form>
      }
      @if (loading()) {
        <div class="status">
          <app-spinner size="sm" />
          Loading financial forecasts…
        </div>
      } @else if (!items().length) {
        <p class="empty">No financial forecasts yet.</p>
      } @else {
        <div class="prog-wrap">
          <table class="prog-table">
            <thead>
              <tr>
                <th>Total expenditure incurred (in Cr.)</th>
                <th>Expenditure as of month</th>
                <th>Fund required (in Cr.)</th>
                <th>Fund required month</th>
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
                      <input [name]="'fcst-exp-' + row.id" [(ngModel)]="editDraft.expenditure" />
                    </td>
                    <td>
                      <input
                        type="month"
                        [name]="'fcst-exp-month-' + row.id"
                        [(ngModel)]="editDraft.expenditure_as_of_month"
                        [min]="isAdmin ? null : monthKey"
                        [max]="isAdmin ? null : monthKey"
                      />
                    </td>
                    <td>
                      <input [name]="'fcst-fund-' + row.id" [(ngModel)]="editDraft.fund_required" />
                    </td>
                    <td>
                      <input
                        type="month"
                        [name]="'fcst-fund-month-' + row.id"
                        [(ngModel)]="editDraft.fund_required_month"
                        [min]="isAdmin ? null : monthKey"
                        [max]="isAdmin ? null : monthKey"
                      />
                    </td>
                    <td class="wrap">
                      <textarea [name]="'fcst-remarks-' + row.id" [(ngModel)]="editDraft.remarks"></textarea>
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
                    <td>{{ row.expenditure || '—' }}</td>
                    <td>
                      {{ row.expenditure_as_of_month_label || formatMonth(row.expenditure_as_of_month) }}
                    </td>
                    <td>{{ row.fund_required || '—' }}</td>
                    <td>{{ row.fund_required_month_label || formatMonth(row.fund_required_month) }}</td>
                    <td class="wrap">{{ row.remarks || '—' }}</td>
                    <td>{{ row.updated_date || '—' }}</td>
                    <td>{{ row.created_by || '—' }}</td>
                    @if (canEdit || canDeleteReports) {
                      <td>
                        <div class="row-tools">
                          @if (canEditRow(row)) {
                            <button type="button" class="ghost" (click)="startEdit(row)">Edit</button>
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
            {{ adding() ? 'Cancel add' : 'Add financial forecast' }}
          </app-btn>
        </div>
      }
    </section>
  `,
})
export class ProjectFinancialForecasts {
  private readonly api = inject(ReportsApiService);
  private readonly auth = inject(AuthService);

  readonly projectId = input<number | null>(null);
  readonly layout = input<'nested' | 'panel'>('panel');
  readonly changed = output<void>();
  protected readonly isAdmin = this.auth.isAdmin();
  protected readonly canAddReports = this.auth.canAdd();
  protected readonly canEdit = this.auth.canEditProgressions();
  protected readonly canDeleteReports = this.auth.canDeleteRecords();
  protected readonly monthKey = localIsoDate().slice(0, 7);

  protected readonly items = signal<FinancialForecastRow[]>([]);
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
      const sub = this.api.projectFinancialForecasts(id).subscribe({
        next: (res) => {
          this.items.set(res.items);
          this.loading.set(false);
        },
        error: () => {
          this.items.set([]);
          this.loading.set(false);
          this.error.set('Could not load financial forecasts.');
        },
      });
      onCleanup(() => sub.unsubscribe());
    });
  }

  protected canEditRow(row: FinancialForecastRow): boolean {
    return this.auth.canEditCreated(row.created_date, row.created_by_id);
  }

  protected canDeleteRow(row: FinancialForecastRow): boolean {
    return this.auth.canDeleteCreated(row.created_date, row.created_by_id);
  }

  protected isCurrentMonth(value: string): boolean {
    return (value || '').slice(0, 7) === this.monthKey;
  }

  private emptyDraft() {
    return {
      expenditure: '',
      expenditure_as_of_month: this.monthKey,
      fund_required: '',
      fund_required_month: this.monthKey,
      remarks: '',
    };
  }

  protected formatMonth(value: string): string {
    const key = (value || '').slice(0, 7);
    if (!/^\d{4}-\d{2}$/.test(key)) {
      return value || '—';
    }
    const date = new Date(`${key}-01T00:00:00`);
    if (Number.isNaN(date.getTime())) {
      return value;
    }
    return date.toLocaleDateString('en-IN', { month: 'short', year: 'numeric' });
  }

  protected saveNew(): void {
    const projectId = this.projectId();
    if (!projectId || this.savingNew() || !this.canAddReports) {
      return;
    }
    if (
      !this.isAdmin &&
      !this.isCurrentMonth(this.draft.fund_required_month) &&
      !this.isCurrentMonth(this.draft.expenditure_as_of_month)
    ) {
      this.error.set('Engineers can only add financial forecasts for the current month.');
      return;
    }
    this.savingNew.set(true);
    this.error.set('');
    this.api.createProjectFinancialForecast(projectId, this.draft).subscribe({
      next: (res) => {
        this.items.update((rows) => [res.item, ...rows.filter((row) => row.id !== res.item.id)]);
        this.sortItems();
        this.draft = this.emptyDraft();
        this.savingNew.set(false);
        this.adding.set(false);
        this.changed.emit();
      },
      error: (err) => {
        this.savingNew.set(false);
        this.error.set(err?.error?.error || 'Could not save the financial forecast.');
      },
    });
  }

  protected startEdit(row: FinancialForecastRow): void {
    if (!this.canEditRow(row)) {
      return;
    }
    this.editingId.set(row.id);
    this.editDraft = {
      expenditure: row.expenditure || '',
      expenditure_as_of_month: (row.expenditure_as_of_month || '').slice(0, 7),
      fund_required: row.fund_required || '',
      fund_required_month: (row.fund_required_month || '').slice(0, 7),
      remarks: row.remarks || '',
    };
  }

  protected cancelEdit(): void {
    this.editingId.set(null);
    this.editDraft = this.emptyDraft();
  }

  protected saveEdit(row: FinancialForecastRow): void {
    if (this.savingId() || !this.canEditRow(row)) {
      return;
    }
    if (!this.canEditRow(row)) {
      this.error.set('The edit window for this report has ended.');
      return;
    }
    this.savingId.set(row.id);
    this.error.set('');
    this.api.updateFinancialForecast(row.id, this.editDraft).subscribe({
      next: (res) => {
        this.replaceItem(res.item);
        this.editingId.set(null);
        this.savingId.set(null);
        this.changed.emit();
      },
      error: (err) => {
        this.savingId.set(null);
        this.error.set(err?.error?.error || 'Could not update the financial forecast.');
      },
    });
  }

  protected remove(row: FinancialForecastRow): void {
    if (
      !this.canDeleteRow(row) ||
      !window.confirm(
        `Delete the financial forecast for ${row.fund_required_month_label || this.formatMonth(row.fund_required_month)}?`,
      )
    ) {
      return;
    }
    this.api.deleteFinancialForecast(row.id).subscribe({
      next: () => {
        this.items.update((rows) => rows.filter((item) => item.id !== row.id));
        this.changed.emit();
      },
      error: (err) => {
        this.error.set(err?.error?.error || 'Could not delete the financial forecast.');
      },
    });
  }

  private replaceItem(item: FinancialForecastRow): void {
    this.items.update((rows) => {
      const next = rows.map((row) => (row.id === item.id ? item : row));
      next.sort(
        (a, b) =>
          (b.fund_required_month || '').localeCompare(a.fund_required_month || '') || b.id - a.id,
      );
      return next;
    });
  }

  private sortItems(): void {
    this.items.update((rows) => {
      const next = [...rows];
      next.sort(
        (a, b) =>
          (b.fund_required_month || '').localeCompare(a.fund_required_month || '') || b.id - a.id,
      );
      return next;
    });
  }
}
