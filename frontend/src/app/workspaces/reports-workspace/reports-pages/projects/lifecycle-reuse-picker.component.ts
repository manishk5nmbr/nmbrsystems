import { Component, computed, inject, input, output, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Btn } from '../../../../shared/components/btn/btn';
import { Spinner } from '../../../../shared/components/spinner/spinner';
import { LifecycleReuseOption, ReportsApiService } from '../../reports-services/reports-api.service';
import { dateInputValue, displayReportDate } from '../../reports-services/reports-date';

interface ReuseConfig {
  noun: string;
  files: { key: string; label: string }[];
  values: string[];
  valuesLabel: string;
}

/** Lifecycle modules offering "Use existing data"; keep in sync with lifecycle.REUSABLE_FILE_KEYS. */
export const LIFECYCLE_REUSE: Record<string, ReuseConfig> = {
  'project-dpr': {
    noun: 'DPR',
    files: [
      { key: 'attachment', label: 'DPR' },
      { key: 'drawing_attachment', label: 'Drawing' },
    ],
    values: ['report_date', 'amount'],
    valuesLabel: 'Also fill DPR date and amount',
  },
  'boq-details': {
    noun: 'BOQ',
    files: [{ key: 'attachment', label: 'BOQ' }],
    values: ['amount'],
    valuesLabel: 'Also fill BOQ amount',
  },
};

export interface LifecycleReusePick {
  option: LifecycleReuseOption;
  copyValues: boolean;
}

/**
 * Point the draft's file fields at an existing record (`<key>_from`); the backend copies the
 * files on save. `<key>_from_label` is display-only and ignored by the API.
 */
export function applyLifecycleReuse(
  kind: string,
  draft: Record<string, string>,
  { option, copyValues }: LifecycleReusePick,
): Record<string, string> {
  const config = LIFECYCLE_REUSE[kind];
  const next = { ...draft };
  const source = option.same_project ? '' : ` (${option.project_name})`;
  for (const { key } of config.files) {
    const name = option.files[key];
    next[`${key}_from`] = name ? String(option.id) : '';
    next[`${key}_from_label`] = name ? `${name}${source}` : '';
  }
  if (copyValues) {
    for (const key of config.values) {
      next[key] = key === 'report_date' ? dateInputValue(option.report_date) : (option.amount ?? '');
    }
  }
  return next;
}

export function clearLifecycleReuse(
  draft: Record<string, string>,
  key: string,
): Record<string, string> {
  if (!draft[`${key}_from`]) {
    return draft;
  }
  return { ...draft, [`${key}_from`]: '', [`${key}_from_label`]: '' };
}

/** File keys the pick will fill, so hosts can drop pending uploads / clears for them. */
export function reusedFileKeys(kind: string, option: LifecycleReuseOption): string[] {
  return LIFECYCLE_REUSE[kind].files.map((f) => f.key).filter((key) => !!option.files[key]);
}

@Component({
  selector: 'app-lifecycle-reuse-picker',
  imports: [FormsModule, Btn, Spinner],
  template: `
    @if (!open()) {
      <app-btn size="sm" variant="ghost" [disabled]="disabled()" (click)="show()">
        Use existing data
      </app-btn>
    } @else {
      <div class="picker">
        <div class="picker__head">
          <input
            type="search"
            placeholder="Search by project or file name"
            [(ngModel)]="query"
            (keydown.enter)="$event.preventDefault(); search()"
          />
          <app-btn size="sm" variant="ghost" (click)="search()">Search</app-btn>
          <app-btn size="sm" variant="ghost" (click)="open.set(false)">Close</app-btn>
        </div>
        <label class="picker__copy">
          <input type="checkbox" [(ngModel)]="copyValues" />
          {{ config().valuesLabel }}
        </label>
        @if (loading()) {
          <p class="picker__status"><app-spinner /> Loading…</p>
        } @else if (error()) {
          <p class="picker__status picker__status--error">{{ error() }}</p>
        } @else if (!items().length) {
          <p class="picker__status">No existing {{ config().noun }} files found.</p>
        } @else {
          <ul class="picker__list">
            @for (item of items(); track item.id) {
              <li>
                <div class="picker__info">
                  <strong>
                    {{ item.same_project ? 'This project' : item.project_name }}
                    @if (!item.same_project && item.district) {
                      <span>· {{ item.district }}</span>
                    }
                  </strong>
                  <small>{{ summary(item) }}</small>
                </div>
                <app-btn size="sm" (click)="pick(item)">Use</app-btn>
              </li>
            }
          </ul>
        }
      </div>
    }
  `,
  styles: `
    :host {
      display: block;
      margin-bottom: 0.6rem;
    }
    .picker {
      display: grid;
      gap: 0.6rem;
      padding: 0.75rem;
      border: 1px solid var(--gpms-border);
      border-radius: 8px;
      background: var(--gpms-surface, #fff);
    }
    .picker__head {
      display: flex;
      flex-wrap: wrap;
      gap: 0.5rem;
    }
    .picker__head input {
      flex: 1 1 14rem;
      min-width: 0;
    }
    .picker__copy {
      display: flex;
      align-items: center;
      gap: 0.4rem;
      font-size: 0.8rem;
    }
    .picker__status {
      display: flex;
      align-items: center;
      gap: 0.4rem;
      margin: 0;
      font-size: 0.8rem;
      color: var(--gpms-text-muted);
    }
    .picker__status--error {
      color: #b42318;
    }
    .picker__list {
      display: grid;
      gap: 0.4rem;
      max-height: 16rem;
      margin: 0;
      padding: 0;
      overflow-y: auto;
      list-style: none;
    }
    .picker__list li {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 0.75rem;
      padding: 0.45rem 0.55rem;
      border: 1px solid var(--gpms-border);
      border-radius: 6px;
    }
    .picker__info {
      display: grid;
      min-width: 0;
      font-size: 0.8rem;
    }
    .picker__info span,
    .picker__info small {
      color: var(--gpms-text-muted);
      font-weight: 400;
      overflow-wrap: anywhere;
    }
  `,
})
export class LifecycleReusePicker {
  private readonly api = inject(ReportsApiService);

  readonly kind = input.required<string>();
  readonly projectId = input.required<number>();
  readonly disabled = input(false);
  readonly picked = output<LifecycleReusePick>();

  protected readonly config = computed(() => LIFECYCLE_REUSE[this.kind()]);
  protected readonly open = signal(false);
  protected readonly loading = signal(false);
  protected readonly error = signal('');
  protected readonly items = signal<LifecycleReuseOption[]>([]);
  protected query = '';
  protected copyValues = false;

  protected show(): void {
    this.open.set(true);
    this.search();
  }

  protected search(): void {
    this.loading.set(true);
    this.error.set('');
    this.api.lifecycleReuseOptions(this.projectId(), this.kind(), this.query.trim()).subscribe({
      next: (res) => {
        this.items.set(res.items || []);
        this.loading.set(false);
      },
      error: (err) => {
        this.loading.set(false);
        this.error.set(err?.error?.error || 'Could not load existing records.');
      },
    });
  }

  protected pick(option: LifecycleReuseOption): void {
    this.picked.emit({ option, copyValues: this.copyValues });
    this.open.set(false);
  }

  protected summary(item: LifecycleReuseOption): string {
    const parts = item.report_date ? [displayReportDate(item.report_date)] : [];
    for (const file of this.config().files) {
      if (item.files[file.key]) {
        parts.push(`${file.label}: ${item.files[file.key]}`);
      }
    }
    return parts.join(' · ');
  }
}
