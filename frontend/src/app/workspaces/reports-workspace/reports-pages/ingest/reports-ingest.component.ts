import { HttpErrorResponse } from '@angular/common/http';
import {
  Component,
  HostListener,
  OnDestroy,
  OnInit,
  computed,
  inject,
  signal,
} from '@angular/core';
import { FormsModule } from '@angular/forms';
import { ActivatedRoute, RouterLink } from '@angular/router';
import { firstValueFrom } from 'rxjs';
import Swal from 'sweetalert2';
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
  ImportColumnMapping,
  ImportIssue,
  ImportIssueRow,
  ImportMappedColumn,
  IngestPreview,
  ReportsApiService,
  excelFilename,
} from '../../reports-services/reports-api.service';
import { displayReportDateTime } from '../../reports-services/reports-date';

const TABS = [
  { id: 'fields', label: 'Master Fields', link: ['/reports/ingest/fields', 'districts'] },
  { id: 'activity', label: 'Activity', link: ['/reports/ingest/activity'] },
  { id: 'import', label: 'Import', link: ['/reports/ingest/import'] },
  { id: 'analysis', label: 'Column Analysis', link: ['/reports/ingest/analysis'] },
  { id: 'cleanup', label: 'Cleanup', link: ['/reports/ingest/cleanup'] },
] as const;
type DataTab = (typeof TABS)[number]['id'];

const UNUSED_MASTER_LABELS: Record<string, string> = {
  agencies: 'agencies',
  schemes: 'schemes',
  blocks: 'blocks',
  constituencies: 'Vidhan Sabhas',
  subdivisions: 'sub divisions',
  panchayats: 'panchayats',
  facilities: 'facility types',
  districts: 'extra districts',
};

function unusedMasterSummary(counts?: Record<string, number>): string {
  if (!counts) {
    return ' Unused master records were also removed.';
  }
  const parts = Object.entries(UNUSED_MASTER_LABELS)
    .map(([key, label]) => {
      const n = counts[key] || 0;
      return n ? `${n} unused ${label}` : '';
    })
    .filter(Boolean);
  if (!parts.length) {
    return ' Official districts were kept.';
  }
  return ` Removed ${parts.join(', ')}. Official districts were kept.`;
}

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
  protected readonly file = signal<File | null>(null);
  protected readonly busy = signal(false);
  protected readonly uploading = signal(false);
  protected readonly templateBusy = signal(false);
  protected readonly exportBusy = signal(false);
  protected readonly exportMenuOpen = signal(false);
  protected readonly clearing = signal(false);
  protected readonly projectCount = signal(0);
  protected readonly message = signal('');
  protected readonly error = signal('');
  protected readonly batch = signal<ImportBatch | null>(null);
  protected readonly issues = signal<ImportIssue[]>([]);
  protected readonly issueRows = signal<ImportIssueRow[]>([]);
  protected readonly willImport = signal(0);
  protected readonly willSkip = signal(0);
  protected readonly issueRowFilter = signal<'all' | 'import' | 'skip'>('all');
  protected readonly applyResult = signal('');
  protected readonly history = signal<ImportBatch[]>([]);
  protected readonly historyLoading = signal(false);
  protected readonly historyError = signal('');
  protected readonly importPane = signal<'summary' | 'issues' | 'history'>('summary');
  protected readonly mapping = signal<ImportColumnMapping | null>(null);
  protected readonly mappingDraft: Record<string, string> = {};
  protected readonly mappingBusy = signal(false);
  protected readonly mappingOpen = signal(false);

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
        return 'Remove all current projects and generated reports. Unused master-field records go with them. Official districts, import history, and activity are kept.';
      case 'fields':
        return 'Fixed lists that Project metadata maps to. Rename here and every linked project follows.';
      case 'activity':
        return 'Who changed Project metadata, when, and what they changed. Admins can undo a cell if it has not been overwritten.';
      case 'import':
        return 'Upload a district-wise Excel. A later file with a new as-on date adds that month’s progress to the same projects — matched by sanction number, then district and name.';
      default:
        return 'Upload a district-wise Excel. A later file with a new as-on date adds that month’s progress to the same projects — matched by sanction number, then district and name.';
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
    return profile.values
      .filter((row) => {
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
      })
      .sort((a, b) => {
        if (a.blank !== b.blank) {
          return a.blank ? -1 : 1;
        }
        return 0;
      });
  }

  protected mergeChoices(): CleanupValue[] {
    const profile = this.profile();
    if (!profile) {
      return [];
    }
    return [...profile.values].sort((a, b) => {
      if (a.blank !== b.blank) {
        return a.blank ? -1 : 1;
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

  protected readonly visibleIssueRows = computed(() => {
    const rows = this.issueRows();
    const filter = this.issueRowFilter();
    if (filter === 'import') {
      return rows.filter((row) => row.will_import);
    }
    if (filter === 'skip') {
      return rows.filter((row) => !row.will_import);
    }
    return rows;
  });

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
    if (
      current.status === 'FAILED' ||
      (current.processed_count > 0 && current.status !== 'APPLIED')
    ) {
      return 'Resume apply';
    }
    return 'Apply to register';
  });

  protected mappingRows(): ImportMappedColumn[] {
    return this.mapping()?.columns || [];
  }

  protected mappingFieldLabel(key: string): string {
    if (!key) {
      return 'Ignore this column';
    }
    return this.mapping()?.fields.find((item) => item.key === key)?.label || key;
  }

  protected mappingChoiceGroups(row: ImportMappedColumn) {
    const fields = this.mapping()?.fields || [];
    const preferred = new Set(row.candidates || []);
    const order: string[] = [];
    const labels = new Map<string, string>();
    for (const field of fields) {
      const id = field.group || 'project_master';
      if (!order.includes(id)) {
        order.push(id);
        labels.set(id, field.group_label || id);
      }
    }
    if (!order.length) {
      order.push('project_master');
      labels.set('project_master', 'Project master');
    }
    const buckets = new Map<string, { label: string; fields: typeof fields }>();
    for (const id of order) {
      buckets.set(id, { label: labels.get(id) || id, fields: [] });
    }
    const sortFields = (items: typeof fields) =>
      [...items].sort((a, b) => {
        const aPref = preferred.has(a.key) ? 0 : 1;
        const bPref = preferred.has(b.key) ? 0 : 1;
        if (aPref !== bPref) {
          return aPref - bPref;
        }
        return a.label.localeCompare(b.label);
      });
    for (const field of fields) {
      const id = field.group || 'project_master';
      const bucket = buckets.get(id) || buckets.get(order[0])!;
      if (field.group_label) {
        bucket.label = field.group_label;
      }
      bucket.fields.push(field);
    }
    return order
      .map((id) => {
        const bucket = buckets.get(id)!;
        return { id, label: bucket.label, fields: sortFields(bucket.fields) };
      })
      .filter((group) => group.fields.length);
  }

  ngOnInit(): void {
    this.route.paramMap.subscribe((params) => {
      if (params.get('kind')) {
        this.resetBanners();
        this.tab.set('fields');
        return;
      }
      const tab = (params.get('tab') || 'import').toLowerCase();
      const next = TABS.some((item) => item.id === tab) ? (tab as DataTab) : 'import';
      if (this.tab() !== next) {
        this.resetBanners();
      }
      this.tab.set(next);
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

  protected downloadSample(): void {
    if (this.templateBusy() || this.busy() || this.clearing()) {
      return;
    }
    this.templateBusy.set(true);
    this.error.set('');
    this.api.downloadImportTemplate().subscribe({
      next: (blob) => {
        this.templateBusy.set(false);
        this.api.saveBlob(blob, excelFilename('Import sample'));
      },
      error: () => {
        this.templateBusy.set(false);
        this.error.set('Could not download the sample file.');
      },
    });
  }

  @HostListener('document:click')
  @HostListener('document:keydown.escape')
  protected closeExportMenu(): void {
    this.exportMenuOpen.set(false);
  }

  protected toggleExportMenu(event: Event): void {
    event.stopPropagation();
    if (this.exportBusy()) {
      return;
    }
    this.exportMenuOpen.update((open) => !open);
  }

  protected downloadFullData(layout: 'total' | 'district'): void {
    this.exportMenuOpen.set(false);
    if (this.exportBusy() || this.busy() || this.clearing()) {
      return;
    }
    this.exportBusy.set(true);
    this.error.set('');
    this.api.downloadFullDataExport(layout).subscribe({
      next: (blob) => {
        this.exportBusy.set(false);
        this.api.saveBlob(
          blob,
          excelFilename(layout === 'district' ? 'Full data district-wise' : 'Full data for update'),
        );
      },
      error: () => {
        this.exportBusy.set(false);
        this.error.set('Could not download the full data file.');
      },
    });
  }

  protected downloadBatchFile(item: ImportBatch, event: Event): void {
    event.preventDefault();
    event.stopPropagation();
    this.historyError.set('');
    this.api.downloadBatchUpload(item.id).subscribe({
      next: (blob) => {
        if (!blob || blob.size < 32 || /html|json/i.test(blob.type)) {
          this.historyError.set('Could not download this import file.');
          return;
        }
        this.api.saveBlob(blob, item.source_filename || `import-${item.id}.xlsx`);
      },
      error: () => this.historyError.set('Could not download this import file.'),
    });
  }

  protected upload(): void {
    const chosen = this.file();
    if (!chosen) {
      this.error.set('Choose the District-wise Excel file first.');
      return;
    }
    if (this.uploading() || this.busy() || this.clearing()) {
      return;
    }
    this.uploading.set(true);
    this.busy.set(true);
    this.error.set('');
    this.message.set('');
    this.applyResult.set('');
    this.api.upload(chosen, this.asOnDate).subscribe({
      next: (res) => {
        this.uploading.set(false);
        this.busy.set(false);
        this.applyPreview(res);
        this.importPane.set('summary');
        this.message.set(this.parseSummary(res.batch, res.will_import, res.will_skip));
        this.loadHistory();
      },
      error: (err) => {
        this.uploading.set(false);
        this.busy.set(false);
        this.error.set(err?.error?.error || 'Upload failed. Sign in and try again.');
      },
    });
  }

  protected uploadLabel(): string {
    const name = this.file()?.name;
    if (!name) {
      return 'Sending workbook to the server…';
    }
    return `Sending ${name} to the server…`;
  }

  protected openBatch(item: ImportBatch): void {
    if (this.busy() || this.clearing()) {
      return;
    }
    if (this.batch()?.id === item.id) {
      this.importPane.set('summary');
      return;
    }
    this.error.set('');
    this.applyResult.set('');
    this.api.ingestBatch(item.id).subscribe({
      next: (res) => {
        this.applyPreview(res);
        this.importPane.set('summary');
        const current = res.batch;
        if (!current) {
          return;
        }
        this.message.set(
          current.status === 'APPLIED'
            ? `Applied ${current.created_count} created, ${current.updated_count} updated, ${current.skipped_count} skipped.`
            : this.parseSummary(current, res.will_import, res.will_skip),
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
            this.api.ingestBatch(current.id).subscribe({
              next: (preview) => this.applyPreview(preview),
            });
            break;
          }
        } catch (err: unknown) {
          if (this.isRetryable(err) && retries < 5) {
            retries += 1;
            this.applyResult.set('Connection dropped — resuming from the last saved chunk…');
            await this.sleep(1000 * retries);
            continue;
          }
          const httpErr = err as {
            error?: { error?: string; batch?: ImportBatch };
            status?: number;
          };
          if (httpErr?.error?.batch) {
            this.batch.set(httpErr.error.batch);
            this.patchHistory(httpErr.error.batch);
          }
          this.error.set(
            httpErr?.error?.error || 'Apply failed. You can resume from the last saved chunk.',
          );
          break;
        }
      }
    } finally {
      this.busy.set(false);
    }
  }

  protected async openClear(): Promise<void> {
    if (!this.isAdmin || this.busy() || this.clearing()) {
      return;
    }
    this.resetBanners();
    this.clearing.set(true);
    try {
      const result = await Swal.fire({
        title: 'Clear all current data?',
        text: 'This cannot be undone. Enter your password to confirm.',
        input: 'text',
        inputPlaceholder: 'Your password',
        inputAttributes: {
          autocomplete: 'off',
          autocapitalize: 'off',
          autocorrect: 'off',
          spellcheck: 'false',
          name: `cleanup-confirm-${Date.now().toString(36)}`,
        },
        showCancelButton: true,
        confirmButtonText: 'Remove all current data',
        confirmButtonColor: '#b42318',
        cancelButtonText: 'Cancel',
        showLoaderOnConfirm: true,
        allowOutsideClick: () => !Swal.isLoading(),
        didOpen: () => {
          const input = Swal.getInput();
          if (input) {
            input.style.setProperty('-webkit-text-security', 'disc');
          }
        },
        preConfirm: async (password: string) => {
          const secret = String(password || '');
          if (!secret) {
            Swal.showValidationMessage('Enter your password to confirm.');
            return false;
          }
          try {
            return await firstValueFrom(this.api.clearRegister(secret));
          } catch (err) {
            const httpErr = err as HttpErrorResponse;
            Swal.showValidationMessage(httpErr?.error?.error || 'Could not clear the register.');
            return false;
          }
        },
      });
      if (!result.isConfirmed || !result.value) {
        return;
      }
      const res = result.value;
      this.batch.set(null);
      this.issues.set([]);
      this.issueRows.set([]);
      this.willImport.set(0);
      this.willSkip.set(0);
      this.applyResult.set('');
      this.projectCount.set(0);
      this.profile.set(null);
      this.columnKey = '';
      this.mergeFrom = null;
      this.mergeTo = '';
      this.loadHistory();
      this.loadStats();
      const text =
        `${res.message}. Import history and activity were kept.` +
        (res.runs ? ` ${res.runs} generated reports were removed.` : '') +
        unusedMasterSummary(res.unused_masters);
      await Swal.fire({
        icon: 'success',
        title: 'Register cleared',
        text,
      });
    } finally {
      this.clearing.set(false);
    }
  }

  private resetBanners(): void {
    this.error.set('');
    this.message.set('');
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
    return displayReportDateTime(value);
  }

  protected setImportPane(pane: 'summary' | 'issues' | 'history'): void {
    this.importPane.set(pane);
    if (pane !== 'history') {
      this.historyError.set('');
    }
  }

  protected setIssueRowFilter(value: string): void {
    if (value === 'import' || value === 'skip' || value === 'all') {
      this.issueRowFilter.set(value);
    }
  }

  protected outcomeLabel(willImport: boolean): string {
    const applied = this.batch()?.status === 'APPLIED';
    if (willImport) {
      return applied ? 'Imported' : 'Will import';
    }
    return applied ? 'Skipped' : 'Will skip';
  }

  protected issueTypesLabel(types: string[]): string {
    return [...new Set(types)].join(', ');
  }

  private applyPreview(res: IngestPreview): void {
    const issues = (res.issues || []).map((issue) => ({ ...issue, will_import: true }));
    const issueRows = (res.issue_rows || []).map((row) => ({ ...row, will_import: true }));
    this.batch.set(res.batch ?? null);
    this.issues.set(issues);
    this.issueRows.set(issueRows);
    const rowCount = res.batch?.row_count || 0;
    this.willImport.set(res.will_import ?? rowCount);
    this.willSkip.set(0);
    this.issueRowFilter.set('all');
    this.mapping.set(res.mapping ?? null);
    this.hydrateMappingDraft(res.mapping);
  }

  private hydrateMappingDraft(mapping: ImportColumnMapping | null | undefined): void {
    for (const key of Object.keys(this.mappingDraft)) {
      delete this.mappingDraft[key];
    }
    if (!mapping) {
      this.mappingOpen.set(false);
      return;
    }
    const source = mapping.columns || [];
    for (const item of source) {
      this.mappingDraft[item.map_key] = item.suggested_key || '';
    }
    this.mappingOpen.set(!!mapping.needs_mapping);
  }

  protected toggleMappingPanel(): void {
    this.mappingOpen.update((open) => !open);
  }

  protected mappingCheckCount(): number {
    return (this.mapping()?.columns || []).filter((row) => row.needs_user).length;
  }

  protected isMappingIgnored(row: ImportMappedColumn): boolean {
    return !(this.mappingDraft[row.map_key] || '').trim();
  }

  protected mappingIgnoredCount(): number {
    return this.mappingRows().filter((row) => this.isMappingIgnored(row)).length;
  }

  protected applyMapping(): void {
    const current = this.batch();
    if (!current || this.mappingBusy() || this.busy()) {
      return;
    }
    const mapping = this.mapping();
    const columnMap = { ...(current.column_map || mapping?.suggested_map || {}) };
    for (const row of this.mappingRows()) {
      columnMap[row.map_key] = this.mappingDraft[row.map_key] || '';
    }
    this.mappingBusy.set(true);
    this.error.set('');
    this.api.remapBatch(current.id, columnMap).subscribe({
      next: (res) => {
        this.mappingBusy.set(false);
        this.applyPreview(res);
        this.message.set('Column mapping updated. Review the parse, then Apply.');
      },
      error: (err) => {
        this.mappingBusy.set(false);
        this.error.set(err?.error?.error || 'Could not apply that column mapping.');
      },
    });
  }

  protected sampleLabel(row: ImportMappedColumn): string {
    return (row.samples || []).filter(Boolean).join(' · ') || '—';
  }

  private parseSummary(
    batch: ImportBatch | undefined,
    willImport?: number,
    willSkip?: number,
  ): string {
    const rows = batch?.row_count ?? 0;
    const issues = batch?.warning_count ?? 0;
    const importing = willImport ?? this.willImport();
    const skipping = willSkip ?? this.willSkip();
    return (
      `${rows} rows parsed. ${importing} will be imported` +
      (skipping ? `, ${skipping} will be skipped` : '') +
      (issues ? ` · ${issues} issues kept for review` : '') +
      '. Missing districts, schemes, and other master values are created on Apply.'
    );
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
    this.history.update((rows) =>
      rows.map((row) => (row.id === updated.id ? { ...row, ...updated } : row)),
    );
  }

  private isRetryable(err: unknown): boolean {
    const status = (err as { status?: number })?.status;
    return status === 0 || status === 502 || status === 503 || status === 504;
  }

  private sleep(ms: number): Promise<void> {
    return new Promise((resolve) => setTimeout(resolve, ms));
  }
}
