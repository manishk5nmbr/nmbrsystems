import { Component, OnDestroy, OnInit, computed, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { ActivatedRoute, RouterLink } from '@angular/router';
import { firstValueFrom } from 'rxjs';
import { PageHeader } from '../../../../shared/components/page-header/page-header';
import { Btn } from '../../../../shared/components/btn/btn';
import { Spinner } from '../../../../shared/components/spinner/spinner';
import { AuthService } from '../../../gpms-workspace/gpms-services/authService.service';
import { ReportsNamesComponent } from '../names/reports-names.component';
import { ReportsActivityComponent } from '../activity/reports-activity.component';
import {
  CleanupColumn,
  CleanupProfile,
  CleanupValue,
  ImportBatch,
  ImportIssue,
  ReportsApiService,
} from '../../reports-services/reports-api.service';

const TABS = [
  { id: 'fields', label: 'Master Fields', link: ['/reports/ingest/fields', 'districts'] },
  { id: 'activity', label: 'Activity', link: ['/reports/ingest/activity'] },
  { id: 'import', label: 'Import', link: ['/reports/ingest/import'] },
  { id: 'analysis', label: 'Column Analysis', link: ['/reports/ingest/analysis'] },
  { id: 'cleanup', label: 'Cleanup', link: ['/reports/ingest/cleanup'] },
] as const;
type DataTab = (typeof TABS)[number]['id'];

@Component({
  selector: 'app-reports-ingest',
  imports: [
    PageHeader,
    FormsModule,
    Btn,
    Spinner,
    RouterLink,
    ReportsNamesComponent,
    ReportsActivityComponent,
  ],
  templateUrl: './reports-ingest.component.html',
  styleUrl: './reports-ingest.component.scss',
})
export class ReportsIngestComponent implements OnInit, OnDestroy {
  private readonly api = inject(ReportsApiService);
  private readonly auth = inject(AuthService);
  private readonly route = inject(ActivatedRoute);
  private destroyed = false;

  protected readonly tabs = TABS;
  protected readonly tab = signal<DataTab>('import');
  protected readonly isAdmin = this.auth.isAdmin();
  protected asOnDate = '2026-07-29';
  protected confirmText = '';
  protected readonly file = signal<File | null>(null);
  protected readonly busy = signal(false);
  protected readonly clearing = signal(false);
  protected readonly confirmOpen = signal(false);
  protected readonly projectCount = signal(0);
  protected readonly message = signal('');
  protected readonly error = signal('');
  protected readonly batch = signal<ImportBatch | null>(null);
  protected readonly issues = signal<ImportIssue[]>([]);
  protected readonly applyResult = signal('');
  protected readonly history = signal<ImportBatch[]>([]);
  protected readonly historyLoading = signal(false);

  protected readonly cleanupColumns = signal<CleanupColumn[]>([]);
  protected readonly cleanupLoading = signal(false);
  protected readonly merging = signal(false);
  protected readonly profile = signal<CleanupProfile | null>(null);
  protected columnKey = '';
  protected valueSearch = '';
  protected mergeFrom: string | null = null;
  protected mergeTo = '';
  protected aliasesOnly = false;

  protected readonly pageTitle = computed(() => {
    return 'Data Management';
  });
  protected readonly pageSubtitle = computed(() => {
    switch (this.tab()) {
      case 'analysis':
        return 'Inspect a column for blanks and likely spelling variants, then merge one value into another.';
      case 'cleanup':
        return 'Remove all current works, import batches, and generated reports. Master lists are kept.';
      case 'fields':
        return 'Fixed lists that Project metadata maps to. Rename here and every linked work follows.';
      case 'activity':
        return 'Who changed Project metadata, when, and what they changed. Admins can undo a cell if it has not been overwritten.';
      case 'import':
        return 'Upload a district-wise Excel. A later file with a new as-on date adds that month’s progress to the same works — matched by sanction number, then district and name.';
      default:
        return 'Upload a district-wise Excel. A later file with a new as-on date adds that month’s progress to the same works — matched by sanction number, then district and name.';
    }
  });
  protected selectedColumn(): CleanupColumn | null {
    return this.cleanupColumns().find((col) => col.key === this.columnKey) ?? null;
  }

  protected visibleValues(): CleanupValue[] {
    const profile = this.profile();
    if (!profile) {
      return [];
    }
    const search = this.valueSearch.trim().toLowerCase();
    return profile.values.filter((row) => {
      if (this.aliasesOnly && !row.alias && !row.blank) {
        return false;
      }
      if (!search) {
        return true;
      }
      return (
        row.label.toLowerCase().includes(search) ||
        row.value.toLowerCase().includes(search) ||
        (row.aliases || []).some((name) => name.toLowerCase().includes(search))
      );
    });
  }

  protected mergeChoices(): CleanupValue[] {
    const profile = this.profile();
    if (!profile) {
      return [];
    }
    return [...profile.values].sort((a, b) => {
      if (a.blank !== b.blank) {
        return a.blank ? 1 : -1;
      }
      return a.label.localeCompare(b.label, undefined, { numeric: true, sensitivity: 'base' });
    });
  }

  protected aliasHint(row: CleanupValue): string {
    if (!row.aliases?.length) {
      return '';
    }
    const names = row.aliases;
    if (names.length <= 4) {
      return 'Also: ' + names.join(', ');
    }
    return 'Also: ' + names.slice(0, 4).join(', ') + ' +' + (names.length - 4);
  }

  protected readonly progressPct = computed(() => {
    const current = this.batch();
    if (!current?.row_count) {
      return 0;
    }
    return Math.min(100, Math.round(((current.processed_count || 0) / current.row_count) * 100));
  });

  protected readonly applyLabel = computed(() => {
    const current = this.batch();
    if (!current) {
      return 'Apply to register';
    }
    if (current.status === 'FAILED' || (current.processed_count > 0 && current.status !== 'APPLIED')) {
      return 'Resume apply';
    }
    return 'Apply to register';
  });

  ngOnInit(): void {
    this.route.paramMap.subscribe((params) => {
      if (params.get('kind')) {
        this.tab.set('fields');
        return;
      }
      const tab = (params.get('tab') || 'import').toLowerCase();
      this.tab.set(TABS.some((item) => item.id === tab) ? (tab as DataTab) : 'import');
      if (this.tab() === 'analysis') {
        this.ensureCleanupColumns();
      }
    });
    this.loadStats();
    this.loadHistory();
  }

  ngOnDestroy(): void {
    this.destroyed = true;
  }

  protected onFile(event: Event): void {
    const input = event.target as HTMLInputElement;
    this.file.set(input.files?.[0] ?? null);
  }

  protected upload(): void {
    const chosen = this.file();
    if (!chosen) {
      this.error.set('Choose the District-wise Excel file first.');
      return;
    }
    this.busy.set(true);
    this.error.set('');
    this.message.set('');
    this.applyResult.set('');
    this.api.upload(chosen, this.asOnDate).subscribe({
      next: (res) => {
        this.busy.set(false);
        this.batch.set(res.batch ?? null);
        this.issues.set(res.issues || []);
        this.message.set(
          `${res.batch?.row_count} rows parsed. ${res.batch?.warning_count} issues. Apply to write the register.`,
        );
        this.loadHistory();
      },
      error: (err) => {
        this.busy.set(false);
        this.error.set(err?.error?.error || 'Upload failed. Sign in and try again.');
      },
    });
  }

  protected openBatch(item: ImportBatch): void {
    if (this.busy() || this.clearing()) {
      return;
    }
    if (this.batch()?.id === item.id) {
      return;
    }
    this.error.set('');
    this.applyResult.set('');
    this.api.ingestBatch(item.id).subscribe({
      next: (res) => {
        this.batch.set(res.batch);
        this.issues.set(res.issues);
        this.message.set(
          res.batch.status === 'APPLIED'
            ? `Applied ${res.batch.created_count} created, ${res.batch.updated_count} updated, ${res.batch.skipped_count} skipped.`
            : `${res.batch.row_count} rows parsed. ${res.batch.warning_count} issues.`,
        );
      },
      error: () => {
        this.error.set('Could not open that import.');
      },
    });
  }

  protected async apply(): Promise<void> {
    const current = this.batch();
    if (!current || this.busy()) {
      return;
    }
    this.busy.set(true);
    this.error.set('');
    let retries = 0;
    try {
      while (!this.destroyed) {
        try {
          const res = await firstValueFrom(this.api.apply(current.id));
          retries = 0;
          this.batch.set(res.batch);
          this.applyResult.set(
            `${res.batch.processed_count} / ${res.batch.row_count} rows written · ${res.created} created, ${res.updated} updated, ${res.snapshots} snapshots, ${res.skipped} skipped.`,
          );
          this.patchHistory(res.batch);
          if (res.done || res.batch.status === 'APPLIED') {
            this.applyResult.set(
              `Applied: ${res.created} created, ${res.updated} updated, ${res.snapshots} snapshots, ${res.skipped} skipped.`,
            );
            this.loadStats();
            this.loadHistory();
            break;
          }
        } catch (err: unknown) {
          if (this.isRetryable(err) && retries < 5) {
            retries += 1;
            this.applyResult.set('Connection dropped — resuming from the last saved chunk…');
            await this.sleep(1000 * retries);
            continue;
          }
          const httpErr = err as { error?: { error?: string; batch?: ImportBatch }; status?: number };
          if (httpErr?.error?.batch) {
            this.batch.set(httpErr.error.batch);
            this.patchHistory(httpErr.error.batch);
          }
          this.error.set(httpErr?.error?.error || 'Apply failed. You can resume from the last saved chunk.');
          break;
        }
      }
    } finally {
      this.busy.set(false);
    }
  }

  protected openClear(): void {
    if (!this.isAdmin || this.busy() || this.clearing()) {
      return;
    }
    this.confirmText = '';
    this.error.set('');
    this.confirmOpen.set(true);
  }

  protected cancelClear(): void {
    if (this.clearing()) {
      return;
    }
    this.confirmOpen.set(false);
    this.confirmText = '';
  }

  protected clearRegister(): void {
    if (!this.isAdmin || this.busy() || this.clearing()) {
      return;
    }
    if (this.confirmText.trim().toUpperCase() !== 'DELETE') {
      this.error.set('Type DELETE to confirm clearing the register.');
      return;
    }
    this.clearing.set(true);
    this.error.set('');
    this.message.set('');
    this.api.clearRegister().subscribe({
      next: (res) => {
        this.clearing.set(false);
        this.confirmOpen.set(false);
        this.confirmText = '';
        this.batch.set(null);
        this.issues.set([]);
        this.applyResult.set('');
        this.history.set([]);
        this.projectCount.set(0);
        this.profile.set(null);
        this.columnKey = '';
        this.mergeFrom = null;
        this.mergeTo = '';
        this.message.set(
          `${res.message}. ${res.batches} import batches and ${res.runs} generated reports were removed. Districts and schemes were kept.`,
        );
      },
      error: (err) => {
        this.clearing.set(false);
        this.error.set(err?.error?.error || 'Could not clear the register.');
      },
    });
  }

  protected pickValue(row: CleanupValue, target: 'from' | 'to'): void {
    if (target === 'from') {
      this.mergeFrom = row.value;
    } else {
      this.mergeTo = row.value;
    }
  }

  protected onColumnChange(): void {
    this.profile.set(null);
    this.valueSearch = '';
    this.mergeFrom = null;
    this.mergeTo = '';
    this.aliasesOnly = false;
    this.error.set('');
    this.message.set('');
    if (!this.columnKey) {
      return;
    }
    this.cleanupLoading.set(true);
    this.api.cleanupProfile(this.columnKey).subscribe({
      next: (res) => {
        this.cleanupLoading.set(false);
        this.profile.set(res);
      },
      error: (err) => {
        this.cleanupLoading.set(false);
        this.error.set(err?.error?.error || 'Could not analyse that column.');
      },
    });
  }

  protected mergeValues(): void {
    if (!this.isAdmin || this.merging() || !this.columnKey || this.mergeFrom === null) {
      return;
    }
    const column = this.selectedColumn();
    if (!column?.can_merge) {
      this.error.set('This column cannot be merged here.');
      return;
    }
    if (this.mergeFrom === this.mergeTo) {
      this.error.set('Choose two different values to merge.');
      return;
    }
    this.merging.set(true);
    this.error.set('');
    this.message.set('');
    this.api.cleanupMerge(this.columnKey, this.mergeFrom, this.mergeTo).subscribe({
      next: (res) => {
        this.merging.set(false);
        this.message.set(res.message);
        this.mergeFrom = null;
        this.mergeTo = '';
        this.onColumnChange();
        this.loadStats();
      },
      error: (err) => {
        this.merging.set(false);
        this.error.set(err?.error?.error || 'Merge failed.');
      },
    });
  }

  private ensureCleanupColumns(): void {
    if (this.cleanupColumns().length) {
      return;
    }
    this.api.cleanupColumns().subscribe({
      next: (res) => this.cleanupColumns.set(res.columns),
      error: () => this.error.set('Could not load cleanup columns.'),
    });
  }

  protected statusLabel(status: string): string {
    if (status === 'APPLIED') {
      return 'Applied';
    }
    if (status === 'APPLYING') {
      return 'Applying';
    }
    if (status === 'FAILED') {
      return 'Failed';
    }
    if (status === 'REJECTED') {
      return 'Rejected';
    }
    return 'Pending';
  }

  protected formatWhen(value: string | null | undefined): string {
    if (!value) {
      return '—';
    }
    const date = new Date(value);
    if (Number.isNaN(date.getTime())) {
      return value;
    }
    return date.toLocaleString('en-IN', { dateStyle: 'medium', timeStyle: 'short' });
  }

  private loadStats(): void {
    this.api.stats().subscribe({
      next: (res) => this.projectCount.set(res.projects || 0),
    });
  }

  private loadHistory(): void {
    this.historyLoading.set(true);
    this.api.ingestBatches().subscribe({
      next: (res) => {
        this.historyLoading.set(false);
        this.history.set(res.batches);
      },
      error: () => {
        this.historyLoading.set(false);
      },
    });
  }

  private patchHistory(updated: ImportBatch): void {
    this.history.update((rows) => rows.map((row) => (row.id === updated.id ? { ...row, ...updated } : row)));
  }

  private isRetryable(err: unknown): boolean {
    const status = (err as { status?: number })?.status;
    return status === 0 || status === 502 || status === 503 || status === 504;
  }

  private sleep(ms: number): Promise<void> {
    return new Promise((resolve) => setTimeout(resolve, ms));
  }
}
