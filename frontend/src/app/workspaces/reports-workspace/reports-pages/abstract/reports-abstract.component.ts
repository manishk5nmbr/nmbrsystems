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
const PROJECT_KEY = 'project';
const SCHEME_KEY = 'scheme';
const BLANK = '__blank__';
const MULTI_SEP = '||';
const NESTED_KINDS = new Set(['type_scheme', 'scheme_type']);
const FILTER_KEYS = new Set([NAME_KEY, PROJECT_KEY, SCHEME_KEY]);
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
const WRAP_KEYS = new Set(['name', 'project', 'scheme', 'other_remark']);

type DownloadAction =
  | 'all'
  | 'PROJECTS'
  | 'SCHEMES'
  | 'TYPE_SCHEME'
  | 'SCHEME_TYPE'
  | 'DISTRICTS'
  | 'district';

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
  protected readonly nestedColumns = signal<ReportColumn[]>([]);
  protected readonly sheets = signal<ReportSheet[]>([]);
  protected readonly allRows = signal<ReportPreviewRow[]>([]);
  protected readonly sheet = signal('PROJECTS');
  protected readonly includeLeaf = signal(true);
  protected readonly sort = signal('');
  protected readonly dir = signal<'asc' | 'desc'>('asc');
  protected readonly columnFilters = signal<Record<string, string>>({});
  protected openFilter: string | null = null;
  protected filterSearch = '';
  protected filterPos = { top: 0, left: 0 };
  protected readonly downloadMenuOpen = signal(false);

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
  protected readonly selectedDistrictSheet = computed(() => {
    const current = this.activeSheet();
    return current?.kind === 'district' ? current : null;
  });
  protected readonly isNestedSheet = computed(() =>
    NESTED_KINDS.has(this.activeSheet()?.kind || ''),
  );
  protected readonly hasCost = computed(() => this.activeSheet()?.has_cost !== false);
  protected readonly displayColumns = computed(() => {
    if (this.isNestedSheet()) {
      const nested = this.nestedColumns();
      if (nested.length) {
        return nested;
      }
    }
    const cols = this.hasCost() ? this.costColumns() : this.countColumns();
    if (cols.length) {
      return cols;
    }
    return this.costColumns();
  });
  protected readonly sourceRows = computed(() => {
    const code = this.activeSheet()?.code || this.sheet();
    const rows = this.allRows().filter((row) => row.sheet_code === code);
    if (!this.isNestedSheet() || this.includeLeaf()) {
      return rows;
    }

    return rows.filter((row) => !this.isSubtotal(row));
  });
  protected readonly filterCount = computed(() => Object.keys(this.columnFilters()).length);
  protected readonly rows = computed(() => {
    const filters = this.columnFilters();
    const sortKey = this.sort();
    const dir = this.dir();
    const source = this.sourceRows();
    const total = source.filter((row) => this.isTotal(row));
    let list = source.filter((row) => !this.isTotal(row));
    for (const key of FILTER_KEYS) {
      const raw = filters[key];
      if (!raw) {
        continue;
      }
      const allowed = raw.split(MULTI_SEP);
      list = list.filter((row) => {
        if (this.isSubtotal(row)) {
          return false;
        }
        const value = this.cell(row, key);
        return allowed.includes(value === '' ? BLANK : value);
      });
    }
    if (FILTER_KEYS.has(sortKey)) {
      list = [...list].sort((a, b) => {
        const cmp = compareMixedText(this.cell(a, sortKey), this.cell(b, sortKey));
        return dir === 'desc' ? -cmp : cmp;
      });
    }
    const numbered = list.map((row, index) => ({ ...row, sl_no: index + 1 }) as ReportPreviewRow);
    return this.filterCount() ? numbered : [...numbered, ...total];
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

  protected setIncludeLeaf(value: boolean): void {
    this.includeLeaf.set(value);
  }

  @HostListener('document:click')
  protected closeMenus(): void {
    this.openFilter = null;
    this.downloadMenuOpen.set(false);
  }

  @HostListener('document:keydown.escape')
  protected onEscape(): void {
    this.openFilter = null;
    this.downloadMenuOpen.set(false);
  }

  protected toggleDownloadMenu(event: Event): void {
    event.stopPropagation();
    if (this.busy()) {
      return;
    }
    this.openFilter = null;
    this.downloadMenuOpen.update((open) => !open);
  }

  protected canFilter(key: string): boolean {
    return FILTER_KEYS.has(key);
  }

  protected isTotal(row: ReportPreviewRow): boolean {
    return (
      Boolean(row['is_total']) ||
      row.name === 'Total' ||
      row[PROJECT_KEY] === 'Total' ||
      row[SCHEME_KEY] === 'Total'
    );
  }

  protected isSubtotal(row: ReportPreviewRow): boolean {
    return Boolean(row['is_subtotal']);
  }

  protected isEmphasis(row: ReportPreviewRow): boolean {
    return this.isTotal(row) || this.isSubtotal(row);
  }

  protected rowTrack(row: ReportPreviewRow): string {
    return [
      row.sheet_code,
      row[PROJECT_KEY] ?? '',
      row[SCHEME_KEY] ?? '',
      row.name ?? '',
      row['is_leaf'] ?? 0,
      row['is_subtotal'] ?? 0,
      row['is_total'] ?? 0,
      row.sl_no,
    ].join('|');
  }

  protected wrap(key: string): boolean {
    return WRAP_KEYS.has(key);
  }

  protected center(key: string): boolean {
    return !WRAP_KEYS.has(key);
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
      if (this.isTotal(row) || this.isSubtotal(row)) {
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
    this.downloadMenuOpen.set(false);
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
    if (!FILTER_KEYS.has(key)) {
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
        include_leaf: this.isNestedSheet() ? this.includeLeaf() : true,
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

  protected downloadFromMenu(action: DownloadAction): void {
    this.downloadMenuOpen.set(false);
    if (action === 'all') {
      this.download();
      return;
    }
    if (action === 'district') {
      const district = this.selectedDistrictSheet();
      if (!district?.code) {
        return;
      }
      this.downloadBySheet(district.code, district.name || 'District Summary');
      return;
    }
    const labels: Record<Exclude<DownloadAction, 'all' | 'district'>, string> = {
      PROJECTS: 'Project Summary',
      SCHEMES: 'Scheme Summary',
      TYPE_SCHEME: 'Facility Type > Scheme',
      SCHEME_TYPE: 'Scheme > Facility Type',
      DISTRICTS: 'All District Summary',
    };
    this.downloadBySheet(action, labels[action]);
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

  private downloadBySheet(code: string, label: string): void {
    if (this.busy() || !code) {
      return;
    }
    this.busy.set(true);
    this.error.set('');
    const nested = code === 'TYPE_SCHEME' || code === 'SCHEME_TYPE';
    this.api
      .exportFilteredPreview(CODE, {
        as_on_date: this.asOnDate,
        sheet: code,
        filters: {},
        include_leaf: nested ? this.includeLeaf() : true,
      })
      .subscribe({
        next: (blob) => {
          this.api.saveBlob(blob, excelFilename(`Abstract Summary - ${label}`, this.asOnDate));
          this.busy.set(false);
        },
        error: (err) => {
          this.busy.set(false);
          this.error.set(err?.error?.error || 'Could not download this report.');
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
        this.nestedColumns.set(res.nested_columns || []);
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
