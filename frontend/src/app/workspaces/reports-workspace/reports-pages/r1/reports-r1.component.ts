import { Component, HostListener, computed, effect, inject, signal, untracked } from '@angular/core';
import { takeUntilDestroyed } from '@angular/core/rxjs-interop';
import { FormsModule } from '@angular/forms';
import { ActivatedRoute, Router } from '@angular/router';
import { Btn } from '../../../../shared/components/btn/btn';
import { Spinner } from '../../../../shared/components/spinner/spinner';
import {
  ReportPreviewRow,
  ReportSheet,
  ReportsApiService,
  excelFilename,
  localIsoDate,
  compareMixedText,
} from '../../reports-services/reports-api.service';
import { DistrictScopeService } from '../../reports-services/district-scope.service';

const BLANK = '__blank__';
const MULTI_SEP = '||';
const WRAP_KEYS = new Set([
  'project_name',
  'location',
  'remarks',
  'current_status',
  'village',
]);
const CENTER_KEYS = new Set([
  'sl_no',
  'aa_amount',
  'dpr_amount',
  'agreement_amount',
  'agreement_date',
  'start_date',
  'completion_date',
  'financial_expenses',
  'status',
  'physical_pct',
  'created_date',
  'updated_date',
]);

@Component({
  selector: 'app-reports-r1',
  imports: [FormsModule, Btn, Spinner],
  templateUrl: './reports-r1.component.html',
  styleUrls: ['../projects/reports-register.scss', './reports-r1.component.scss'],
})
export class ReportsR1Component {
  private readonly api = inject(ReportsApiService);
  private readonly route = inject(ActivatedRoute);
  private readonly router = inject(Router);
  private readonly scope = inject(DistrictScopeService);
  private readonly reloadOnScope = effect(() => {
    this.scope.revision();
    untracked(() => {
      if (this.code()) {
        this.reloadPreview();
      }
    });
  });

  protected asOnDate = localIsoDate();
  protected readonly code = signal('R1');
  protected readonly title = signal('');
  protected readonly sheetAxis = signal<'class' | 'district'>('class');
  protected readonly sheet = signal('');
  protected readonly sort = signal('');
  protected readonly dir = signal<'asc' | 'desc'>('asc');
  protected readonly columnFilters = signal<Record<string, string>>({});
  protected openFilter: string | null = null;
  protected filterSearch = '';
  protected filterPos = { top: 0, left: 0 };

  protected readonly loading = signal(true);
  protected readonly error = signal('');
  protected readonly busy = signal(false);
  protected readonly filteredBusy = signal(false);
  protected readonly how = signal('');
  protected readonly significance = signal('');
  protected readonly sheets = signal<ReportSheet[]>([]);
  protected readonly allRows = signal<ReportPreviewRow[]>([]);
  protected readonly columns = signal<{ key: string; label: string }[]>([]);

  protected readonly allChipLabel = computed(() =>
    this.sheetAxis() === 'district' ? 'All districts' : 'All classes',
  );
  protected readonly chipListLabel = computed(() =>
    this.sheetAxis() === 'district' ? 'Districts' : 'Major project classes',
  );
  protected readonly extraSheetColumn = computed(() => this.sheetAxis() === 'class');
  protected readonly activeSheet = computed(
    () => this.sheets().find((item) => item.code === this.sheet()) ?? null,
  );
  protected readonly allTotals = computed(() =>
    this.sheets().reduce(
      (acc, item) => ({
        sanctioned: acc.sanctioned + item.sanctioned,
        completed: acc.completed + item.completed,
        progress: acc.progress + item.progress,
      }),
      { sanctioned: 0, completed: 0, progress: 0 },
    ),
  );
  protected readonly totals = computed(() => {
    const current = this.activeSheet();
    if (current) {
      return current;
    }
    const all = this.allTotals();
    return { code: '', name: this.allChipLabel(), ...all };
  });
  protected readonly displayColumns = computed(() => {
    const cols = this.columns();
    const slNo = cols.find((col) => col.key === 'sl_no') ?? { key: 'sl_no', label: 'Sl. No.' };
    const rest = cols.filter((col) => col.key !== 'sl_no');
    if (this.sheet() || !this.extraSheetColumn()) {
      return [slNo, ...rest];
    }
    return [slNo, { key: 'sheet_name', label: 'Sheet' }, ...rest];
  });
  protected readonly sourceRows = computed(() => {
    const sheet = this.sheet();
    const rows = this.allRows();
    return sheet ? rows.filter((row) => row.sheet_code === sheet) : rows;
  });
  protected readonly rows = computed(() => {
    const filters = this.columnFilters();
    const sortKey = this.sort();
    const dir = this.dir();
    let list = this.sourceRows().filter((row) => {
      for (const [key, raw] of Object.entries(filters)) {
        const allowed = raw.split(MULTI_SEP);
        const value = this.cell(row, key);
        const encoded = value === '' ? BLANK : value;
        if (!allowed.includes(encoded)) {
          return false;
        }
      }
      return true;
    });
    if (sortKey && sortKey !== 'sl_no') {
      list = [...list].sort((a, b) => {
        const cmp = compareMixedText(this.cell(a, sortKey), this.cell(b, sortKey));
        return dir === 'desc' ? -cmp : cmp;
      });
    }
    return list.map((row, index) => ({ ...row, sl_no: index + 1 }) as ReportPreviewRow);
  });
  protected readonly filterCount = computed(() => Object.keys(this.columnFilters()).length);

  protected readonly expanded = signal('');

  constructor() {
    this.route.paramMap.pipe(takeUntilDestroyed()).subscribe((params) => {
      this.load((params.get('code') || 'R1').toUpperCase());
    });
  }

  private load(code: string): void {
    this.code.set(code);
    this.loading.set(true);
    this.error.set('');
    this.sheet.set('');
    this.columnFilters.set({});
    this.sort.set('');
    this.openFilter = null;
    this.expanded.set('');
    this.api.preview(code, this.asOnDate).subscribe({
      next: (res) => {
        this.title.set(res.name);
        this.how.set(res.how);
        this.significance.set(res.significance);
        this.sheetAxis.set(res.sheet_axis === 'district' ? 'district' : 'class');
        this.sheets.set(res.sheets);
        this.allRows.set(res.rows);
        this.columns.set(res.columns);
        this.loading.set(false);
      },
      error: (err) => {
        this.error.set(err?.error?.error || `Could not load ${code} from Project metadata.`);
        this.loading.set(false);
      },
    });
  }

  @HostListener('document:click')
  protected closeMenus(): void {
    this.openFilter = null;
  }

  @HostListener('document:keydown.escape')
  protected onEscape(): void {
    this.openFilter = null;
  }

  protected selectSheet(code: string): void {
    this.sheet.set(code);
    this.columnFilters.set({});
    this.sort.set('');
    this.openFilter = null;
  }

  protected onAsOnChange(): void {
    if (!this.asOnDate) {
      return;
    }
    this.reloadPreview();
  }

  protected openRecord(row: ReportPreviewRow, event: Event): void {
    event.stopPropagation();
    event.preventDefault();
    this.openFilter = null;
    if (row.id) {
      this.router.navigate(['/reports/register', row.id, 'stages']);
    }
  }

  protected reloadPreview(): void {
    const code = this.code();
    const sheet = this.sheet();
    this.api.preview(code, this.asOnDate).subscribe({
      next: (res) => {
        this.how.set(res.how);
        this.significance.set(res.significance);
        this.sheetAxis.set(res.sheet_axis === 'district' ? 'district' : 'class');
        this.sheets.set(res.sheets);
        this.allRows.set(res.rows);
        this.columns.set(res.columns);
        if (sheet && !res.sheets.some((item) => item.code === sheet)) {
          this.sheet.set('');
        }
      },
    });
  }

  protected wrap(key: string): boolean {
    return WRAP_KEYS.has(key);
  }

  protected center(key: string): boolean {
    return CENTER_KEYS.has(key);
  }

  protected cellKey(row: ReportPreviewRow, key: string): string {
    return `${row.sheet_code}-${row.id}:${key}`;
  }

  protected isExpanded(row: ReportPreviewRow, key: string): boolean {
    return this.expanded() === this.cellKey(row, key);
  }

  protected toggleExpand(row: ReportPreviewRow, key: string): void {
    const id = this.cellKey(row, key);
    this.expanded.set(this.expanded() === id ? '' : id);
  }

  protected cell(row: ReportPreviewRow, key: string): string {
    const value = row[key];
    return value === undefined || value === null ? '' : String(value);
  }

  protected isFiltered(key: string): boolean {
    return Object.prototype.hasOwnProperty.call(this.columnFilters(), key);
  }

  protected facetOptions(key: string): string[] {
    const search = this.filterSearch.trim().toLowerCase();
    const seen = new Set<string>();
    const values: string[] = [];
    for (const row of this.sourceRows()) {
      const value = this.cell(row, key);
      if (seen.has(value)) {
        continue;
      }
      seen.add(value);
      const label = value === '' ? '(blanks)' : value;
      if (!search || label.toLowerCase().includes(search)) {
        values.push(value);
      }
    }
    return values.sort((a, b) => {
      if (a === '' && b !== '') {
        return -1;
      }
      if (b === '' && a !== '') {
        return 1;
      }
      return compareMixedText(a, b);
    });
  }

  protected matchingCount(key: string): number {
    return this.filterSearch.trim() ? this.facetOptions(key).length : 0;
  }

  protected isFilterValueActive(key: string, value: string): boolean {
    const raw = this.columnFilters()[key];
    if (raw === undefined) {
      return false;
    }
    return raw.split(MULTI_SEP).includes(value === '' ? BLANK : value);
  }

  protected facetLabel(value: string): string {
    return value === '' ? '(Blanks)' : value;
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

  protected sortBy(key: string, dir: 'asc' | 'desc'): void {
    if (key === 'sl_no') {
      return;
    }
    this.sort.set(key);
    this.dir.set(dir);
    this.openFilter = null;
  }

  protected applyColumnFilter(key: string, value: string | null): void {
    this.columnFilters.update((filters) => {
      const next = { ...filters };
      if (value === null) {
        delete next[key];
      }
      return next;
    });
  }

  protected toggleColumnFilter(key: string, value: string): void {
    const encoded = value === '' ? BLANK : value;
    this.columnFilters.update((filters) => {
      const next = { ...filters };
      const current = next[key] ? next[key].split(MULTI_SEP) : [];
      const selected = current.includes(encoded)
        ? current.filter((item) => item !== encoded)
        : [...current, encoded];
      if (!selected.length) {
        delete next[key];
      } else {
        next[key] = selected.join(MULTI_SEP);
      }
      return next;
    });
  }

  protected selectMatching(key: string): void {
    const values = this.facetOptions(key);
    if (!values.length) {
      return;
    }
    this.columnFilters.update((filters) => ({
      ...filters,
      [key]: values.map((value) => (value === '' ? BLANK : value)).join(MULTI_SEP),
    }));
  }

  protected clearAll(): void {
    this.columnFilters.set({});
    this.sort.set('');
  }

  protected downloadFiltered(): void {
    if (this.filteredBusy()) {
      return;
    }
    const code = this.code();
    this.filteredBusy.set(true);
    this.error.set('');
    this.api
      .exportFilteredPreview(code, {
        as_on_date: this.asOnDate,
        sheet: this.sheet() || undefined,
        filters: this.columnFilters(),
        sort: this.sort() || undefined,
        dir: this.sort() ? this.dir() : undefined,
      })
      .subscribe({
        next: (blob) => {
          this.api.saveBlob(blob, excelFilename(code, this.asOnDate));
          this.filteredBusy.set(false);
        },
        error: () => {
          this.filteredBusy.set(false);
          this.error.set('Filtered download failed.');
        },
      });
  }

  protected download(): void {
    const code = this.code();
    this.busy.set(true);
    this.error.set('');
    this.api.generate(code, this.asOnDate).subscribe({
      next: (res) => {
        this.api.download(res.run).subscribe({
          next: (blob) => {
            this.api.saveBlob(blob, excelFilename(code, this.asOnDate));
            this.busy.set(false);
          },
          error: () => {
            this.busy.set(false);
            this.error.set('Download failed.');
          },
        });
      },
      error: (err) => {
        this.busy.set(false);
        this.error.set(err?.error?.error || 'Generate failed. Import Project metadata first.');
      },
    });
  }
}
