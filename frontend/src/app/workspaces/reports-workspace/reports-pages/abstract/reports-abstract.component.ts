import {
  Component,
  HostListener,
  computed,
  effect,
  inject,
  signal,
  untracked,
} from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Btn } from '../../../../shared/components/btn/btn';
import { Spinner } from '../../../../shared/components/spinner/spinner';
import {
  AbstractLegendItem,
  AbstractStatusMap,
  ReportColumn,
  ReportPreviewRow,
  ReportSheet,
  ReportsApiService,
  compareMixedText,
  excelFilename,
  localIsoDate,
} from '../../reports-services/reports-api.service';
import { DistrictScopeService } from '../../reports-services/district-scope.service';

const CODE = 'ABS';
const NAME_KEY = 'name';
const BLANK = '__blank__';
const MULTI_SEP = '||';
const COUNT_KEYS = new Set([
  'approved',
  'complete',
  'progress',
  'tender',
  'land_issue',
  'not_started',
  'dropped',
  'loa',
  'other',
]);
const MONEY_KEYS = new Set(['total_cost', 'unit_cost']);
const WRAP_KEYS = new Set(['name', 'other_remark']);

@Component({
  selector: 'app-reports-abstract',
  imports: [FormsModule, Btn, Spinner],
  templateUrl: './reports-abstract.component.html',
  styleUrls: ['../projects/reports-register.scss', './reports-abstract.component.scss'],
})
export class ReportsAbstractComponent {
  private readonly api = inject(ReportsApiService);
  private readonly scope = inject(DistrictScopeService);
  private readonly reloadOnScope = effect(() => {
    this.scope.revision();
    untracked(() => this.load());
  });

  protected asOnDate = localIsoDate();
  protected readonly loading = signal(true);
  protected readonly zoomed = signal(false);
  protected readonly error = signal('');
  protected readonly busy = signal(false);
  protected readonly sheetBusy = signal(false);
  protected readonly title = signal('Abstract Summary');
  protected readonly how = signal('');
  protected readonly significance = signal('');
  protected readonly grouping = signal('');
  protected readonly costRule = signal('');
  protected readonly asOnRule = signal('');
  protected readonly legend = signal<AbstractLegendItem[]>([]);
  protected readonly statusMap = signal<AbstractStatusMap[]>([]);
  protected readonly costColumns = signal<ReportColumn[]>([]);
  protected readonly countColumns = signal<ReportColumn[]>([]);
  protected readonly sheets = signal<ReportSheet[]>([]);
  protected readonly allRows = signal<ReportPreviewRow[]>([]);
  protected readonly sheet = signal('PROJECTS');
  protected readonly sort = signal('');
  protected readonly dir = signal<'asc' | 'desc'>('asc');
  protected readonly columnFilters = signal<Record<string, string>>({});
  protected openFilter: string | null = null;
  protected filterSearch = '';
  protected filterPos = { top: 0, left: 0 };

  protected toggleZoom(): void {
    this.zoomed.update((isZoomed) => !isZoomed);
  }

  protected readonly overviewSheets = computed(() =>
    this.sheets().filter((item) => item.kind !== 'district'),
  );
  protected readonly districtSheets = computed(() =>
    this.sheets().filter((item) => item.kind === 'district'),
  );
  protected readonly activeSheet = computed(
    () => this.sheets().find((item) => item.code === this.sheet()) ?? this.sheets()[0] ?? null,
  );
  protected readonly hasCost = computed(() => this.activeSheet()?.has_cost !== false);
  protected readonly displayColumns = computed(() => {
    const cols = this.hasCost() ? this.costColumns() : this.countColumns();
    if (cols.length) {
      return cols;
    }
    return this.costColumns();
  });
  protected readonly sourceRows = computed(() => {
    const code = this.activeSheet()?.code || this.sheet();
    return this.allRows().filter((row) => row.sheet_code === code);
  });
  protected readonly filterCount = computed(() => Object.keys(this.columnFilters()).length);
  protected readonly rows = computed(() => {
    const filters = this.columnFilters();
    const sortKey = this.sort();
    const dir = this.dir();
    const source = this.sourceRows();
    const total = source.filter((row) => this.isTotal(row));
    let list = source.filter((row) => !this.isTotal(row));
    const nameFilter = filters[NAME_KEY];
    if (nameFilter) {
      const allowed = nameFilter.split(MULTI_SEP);
      list = list.filter((row) => {
        const value = this.cell(row, NAME_KEY);
        return allowed.includes(value === '' ? BLANK : value);
      });
    }
    if (sortKey === NAME_KEY) {
      list = [...list].sort((a, b) => {
        const cmp = compareMixedText(this.cell(a, NAME_KEY), this.cell(b, NAME_KEY));
        return dir === 'desc' ? -cmp : cmp;
      });
    }
    const numbered = list.map((row, index) => ({ ...row, sl_no: index + 1 }) as ReportPreviewRow);
    return nameFilter ? numbered : [...numbered, ...total];
  });

  protected onAsOnChange(): void {
    if (!this.asOnDate) {
      return;
    }
    this.load();
  }

  protected selectSheet(code: string): void {
    this.sheet.set(code);
    this.clearAll();
  }

  @HostListener('document:click')
  protected closeMenus(): void {
    this.openFilter = null;
  }

  @HostListener('document:keydown.escape')
  protected onEscape(): void {
    this.openFilter = null;
  }

  protected canFilter(key: string): boolean {
    return key === NAME_KEY;
  }

  protected isTotal(row: ReportPreviewRow): boolean {
    return Boolean(row['is_total']) || row.name === 'Total';
  }

  protected wrap(key: string): boolean {
    return WRAP_KEYS.has(key);
  }

  protected center(key: string): boolean {
    return key !== 'name' && key !== 'other_remark';
  }

  protected cell(row: ReportPreviewRow, key: string): string {
    const value = row[key];
    if (value === null || value === undefined || value === '') {
      return '';
    }
    if (key === 'sl_no' && this.isTotal(row)) {
      return '';
    }
    if (COUNT_KEYS.has(key) && typeof value === 'number') {
      return String(value);
    }
    if (MONEY_KEYS.has(key) && typeof value === 'number') {
      if (Number.isInteger(value)) {
        return String(value);
      }
      return value.toFixed(4).replace(/0+$/, '').replace(/\.$/, '');
    }
    return String(value);
  }

  protected isFiltered(key: string): boolean {
    return Object.prototype.hasOwnProperty.call(this.columnFilters(), key);
  }

  protected facetOptions(key: string): string[] {
    const search = this.filterSearch.trim().toLowerCase();
    const seen = new Set<string>();
    const values: string[] = [];
    for (const row of this.sourceRows()) {
      if (this.isTotal(row)) {
        continue;
      }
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
    if (key !== NAME_KEY) {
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
    this.openFilter = null;
  }

  protected downloadSheet(): void {
    const current = this.activeSheet();
    if (this.sheetBusy() || !current?.code) {
      return;
    }
    this.sheetBusy.set(true);
    this.error.set('');
    this.api
      .exportFilteredPreview(CODE, {
        as_on_date: this.asOnDate,
        sheet: current.code,
        filters: this.columnFilters(),
      })
      .subscribe({
        next: (blob) => {
          this.api.saveBlob(
            blob,
            excelFilename(`Abstract Summary - ${current.name}`, this.asOnDate),
          );
          this.sheetBusy.set(false);
        },
        error: (err) => {
          this.sheetBusy.set(false);
          this.error.set(err?.error?.error || 'Could not download this report.');
        },
      });
  }

  protected download(): void {
    if (this.busy()) {
      return;
    }
    this.busy.set(true);
    this.error.set('');
    this.api.generate(CODE, this.asOnDate).subscribe({
      next: (res) => {
        this.api.download(res.run).subscribe({
          next: (blob) => {
            this.api.saveBlob(blob, excelFilename('Abstract Summary', this.asOnDate));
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

  private load(): void {
    this.loading.set(true);
    this.error.set('');
    this.api.preview(CODE, this.asOnDate).subscribe({
      next: (res) => {
        this.title.set(res.name || 'Abstract Summary');
        this.how.set(res.how || '');
        this.significance.set(res.significance || '');
        this.grouping.set(res.grouping || '');
        this.costRule.set(res.cost_rule || '');
        this.asOnRule.set(res.as_on_rule || '');
        this.legend.set(res.legend || []);
        this.statusMap.set(res.status_map || []);
        this.costColumns.set(res.columns || []);
        this.countColumns.set(res.count_columns || []);
        this.sheets.set(res.sheets || []);
        this.allRows.set(res.rows || []);
        const current = this.sheet();
        if (!res.sheets?.some((item) => item.code === current)) {
          this.sheet.set(res.sheets?.[0]?.code || 'PROJECTS');
        }
        this.loading.set(false);
      },
      error: (err) => {
        this.error.set(
          err?.error?.error || 'Could not load Abstract Summary from Project metadata.',
        );
        this.loading.set(false);
      },
    });
  }
}
