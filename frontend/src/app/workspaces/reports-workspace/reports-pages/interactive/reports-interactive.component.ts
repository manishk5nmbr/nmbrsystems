import { Component, HostListener, computed, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Btn } from '../../../../shared/components/btn/btn';
import { Spinner } from '../../../../shared/components/spinner/spinner';
import {
  InteractiveMeta,
  InteractiveSetup,
  ReportColumn,
  ReportPreviewRow,
  ReportSheet,
  ReportsApiService,
  SetupFacet,
  SetupFacetValue,
  SetupFilters,
  excelFilename,
  localIsoDate,
} from '../../reports-services/reports-api.service';
import { EXCEL_COLUMNS } from '../projects/reports-projects.component';

const BLANK = '__blank__';
const MULTI_SEP = '||';
const COLUMN_GROUPS = [
  { id: 'details', label: 'Project details' },
  { id: 'approvals', label: 'Approvals' },
  { id: 'execution', label: 'Execution & progress' },
] as const;
const EXTRA_GROUP: Record<string, (typeof COLUMN_GROUPS)[number]['id']> = {
  region: 'details',
  facility_type: 'details',
  major_project_class: 'details',
  status_label: 'execution',
};
const CENTER_KEYS = new Set([
  'sl_no',
  'region',
  'aa_amount',
  'physical_pct',
  'financial_pct',
  'created_date',
  'updated_date',
  'status_label',
]);

const FILTER_GROUPS = [
  { id: 'details', label: 'Project details' },
  { id: 'amount', label: 'Amounts' },
  { id: 'dates', label: 'Dates' },
  { id: 'other', label: 'Status & other' },
] as const;

type WizardStep = 1 | 2 | 3 | 4;

@Component({
  selector: 'app-reports-interactive',
  imports: [FormsModule, Btn, Spinner],
  templateUrl: './reports-interactive.component.html',
  styleUrls: ['../r1/reports-r1.component.scss', './reports-interactive.component.scss'],
  host: {
    '[class.workbook-mode]': 'step() === 4',
  },
})
export class ReportsInteractiveComponent {
  private readonly api = inject(ReportsApiService);

  protected asOnDate = localIsoDate();
  protected readonly step = signal<WizardStep>(1);
  protected readonly sheetBy = signal('district');
  protected readonly selectedKeys = signal<string[]>([]);
  protected readonly sheet = signal('');
  protected readonly sort = signal('');
  protected readonly dir = signal<'asc' | 'desc'>('asc');
  protected readonly columnFilters = signal<Record<string, string>>({});
  protected openFilter: string | null = null;
  protected filterSearch = '';
  protected filterPos = { top: 0, left: 0 };
  protected groupSearch = '';

  protected readonly metaLoading = signal(true);
  protected readonly loading = signal(false);
  protected readonly error = signal('');
  protected readonly busy = signal(false);
  protected readonly how = signal('');
  protected readonly significance = signal('');
  protected readonly sheetByLabel = signal('District Name');
  protected readonly sheets = signal<ReportSheet[]>([]);
  protected readonly allRows = signal<ReportPreviewRow[]>([]);
  protected readonly columns = signal<ReportColumn[]>([]);
  protected readonly sheetByOptions = signal<ReportColumn[]>([]);
  protected readonly dataColumns = signal<ReportColumn[]>([]);
  protected readonly expanded = signal('');
  protected readonly setupLoading = signal(false);
  protected readonly setup = signal<InteractiveSetup | null>(null);
  protected readonly splitByDistrict = signal(false);
  protected readonly exportDistricts = signal<string[]>([]);
  protected readonly filterOps = signal<[string, string][]>([]);
  protected readonly maxSheets = signal(300);
  protected textSelected: Record<string, string[]> = {};
  protected numberRules: Record<string, { op: string; value: string }> = {};
  protected dateRules: Record<string, { op: string; value: string }> = {};
  protected openTextKey: string | null = 'district';
  protected textSearch = '';
  private setupTimer: ReturnType<typeof setTimeout> | null = null;
  private setupSeq = 0;

  protected readonly grouped = computed(() => !!this.sheetBy());
  protected readonly allChipLabel = computed(() => (this.grouped() ? 'All sheets' : 'All projects'));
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
  protected readonly displayColumns = computed(() => this.columns());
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
        const left = this.cell(a, sortKey).toLowerCase();
        const right = this.cell(b, sortKey).toLowerCase();
        const cmp = left.localeCompare(right, undefined, { numeric: true });
        return dir === 'desc' ? -cmp : cmp;
      });
    }
    return list.map((row, index) => ({ ...row, sl_no: index + 1 }));
  });
  protected readonly filterCount = computed(() => Object.keys(this.columnFilters()).length);
  protected readonly selectedCount = computed(() => this.selectedKeys().length);
  protected readonly visibleSheetBy = computed(() => {
    const search = this.groupSearch.trim().toLowerCase();
    const options = this.sheetByOptions();
    if (!search) {
      return options;
    }
    return options.filter(
      (item) =>
        item.label.toLowerCase().includes(search) || item.key.toLowerCase().includes(search),
    );
  });
  protected readonly pickerGroups = computed(() => {
    const columns = this.dataColumns();
    return COLUMN_GROUPS.map((group) => ({
      ...group,
      columns: columns.filter((col) => this.columnGroup(col.key) === group.id),
    })).filter((group) => group.columns.length);
  });
  protected readonly filterGroups = computed(() => {
    const facets = this.setup()?.facets ?? [];
    return FILTER_GROUPS.map((group) => ({
      ...group,
      facets: facets.filter((facet) => facet.group === group.id),
    })).filter((group) => group.facets.length);
  });
  protected readonly setupSummary = computed(() => {
    const setup = this.setup();
    if (!setup) {
      return '';
    }
    const sheets = setup.sheet_count;
    const projects = setup.row_count;
    return `${projects} project${projects === 1 ? '' : 's'} · ${sheets} sheet${sheets === 1 ? '' : 's'}`;
  });

  constructor() {
    this.api.interactiveMeta().subscribe({
      next: (meta) => this.applyMeta(meta),
      error: () => {
        this.error.set('Could not load Interactive Report options.');
        this.metaLoading.set(false);
      },
    });
  }

  private applyMeta(meta: InteractiveMeta): void {
    this.sheetByOptions.set(meta.sheet_by);
    this.dataColumns.set(meta.columns);
    this.sheetBy.set(meta.defaults.sheet_by);
    this.selectedKeys.set([...meta.defaults.columns]);
    this.sheetByLabel.set(
      meta.sheet_by.find((item) => item.key === meta.defaults.sheet_by)?.label || 'District Name',
    );
    this.filterOps.set(meta.filter_ops?.number || [['eq', '='], ['gte', '≥'], ['lte', '≤']]);
    this.maxSheets.set(meta.max_sheets || 300);
    this.metaLoading.set(false);
  }

  @HostListener('document:click')
  protected closeMenus(): void {
    this.openFilter = null;
  }

  @HostListener('document:keydown.escape')
  protected onEscape(): void {
    this.openFilter = null;
  }

  protected columnGroup(key: string): string {
    if (EXTRA_GROUP[key]) {
      return EXTRA_GROUP[key];
    }
    return EXCEL_COLUMNS.find((col) => col.key === key)?.group || 'execution';
  }

  protected wrap(key: string): boolean {
    return !!EXCEL_COLUMNS.find((col) => col.key === key)?.wrap;
  }

  protected center(key: string): boolean {
    const col = EXCEL_COLUMNS.find((item) => item.key === key);
    return col?.align === 'center' || CENTER_KEYS.has(key);
  }

  protected isSelected(key: string): boolean {
    return this.selectedKeys().includes(key);
  }

  private orderedKeys(keys: string[]): string[] {
    const rank = new Map(this.dataColumns().map((col, index) => [col.key, index]));
    return [...new Set(keys)].sort((a, b) => (rank.get(a) ?? 999) - (rank.get(b) ?? 999));
  }

  protected toggleColumn(key: string): void {
    this.selectedKeys.update((keys) =>
      this.orderedKeys(keys.includes(key) ? keys.filter((item) => item !== key) : [...keys, key]),
    );
  }

  protected selectGroup(groupId: string, on: boolean): void {
    const keys =
      this.pickerGroups().find((group) => group.id === groupId)?.columns.map((col) => col.key) ?? [];
    this.selectedKeys.update((current) => {
      const rest = current.filter((key) => !keys.includes(key));
      return this.orderedKeys(on ? [...rest, ...keys] : rest);
    });
  }

  protected selectAllColumns(on: boolean): void {
    this.selectedKeys.set(on ? this.dataColumns().map((col) => col.key) : []);
  }

  protected chooseSheetBy(key: string): void {
    this.sheetBy.set(key);
    const label = this.sheetByOptions().find((item) => item.key === key)?.label || '';
    this.sheetByLabel.set(label);
    const known = this.dataColumns().some((col) => col.key === key);
    if (key && known && !this.selectedKeys().includes(key)) {
      this.selectedKeys.update((keys) => this.orderedKeys([...keys, key]));
    }
  }

  protected goToFilters(): void {
    this.error.set('');
    this.step.set(2);
    this.loadSetup();
  }

  protected goToColumns(): void {
    const setup = this.setup();
    if (setup?.too_many) {
      this.error.set(setup.message || 'Too many sheets. Narrow the filters first.');
      return;
    }
    this.error.set('');
    this.step.set(3);
  }

  protected goToSheets(): void {
    this.step.set(1);
  }

  protected goBackToFilters(): void {
    this.step.set(2);
  }

  protected changeSetup(): void {
    this.step.set(1);
    this.openFilter = null;
  }

  protected buildReport(): void {
    if (!this.selectedKeys().length) {
      this.error.set('Select at least one column for the sheet.');
      return;
    }
    this.error.set('');
    this.step.set(4);
    this.loadPreview();
  }

  protected onAsOnChange(): void {
    if (!this.asOnDate) {
      return;
    }
    if (this.step() === 2) {
      this.loadSetup();
      return;
    }
    if (this.step() === 4) {
      this.loadPreview();
    }
  }

  private buildSetupFilters(): SetupFilters {
    const text: Record<string, string[]> = {};
    for (const [key, values] of Object.entries(this.textSelected)) {
      text[key] = values;
    }
    const number: Record<string, { op: string; value: string }> = {};
    for (const [key, rule] of Object.entries(this.numberRules)) {
      if (rule.value.trim()) {
        number[key] = { op: rule.op, value: rule.value.trim() };
      }
    }
    const date: Record<string, { op: string; value: string }> = {};
    for (const [key, rule] of Object.entries(this.dateRules)) {
      if (rule.value.trim()) {
        date[key] = { op: rule.op, value: rule.value.trim() };
      }
    }
    return { text, number, date };
  }

  private loadSetup(): void {
    const hadSetup = !!this.setup();
    const listScroll = this.openListScroll();
    const seq = ++this.setupSeq;
    this.setupLoading.set(true);
    this.api
      .interactiveSetup({
        as_on_date: this.asOnDate,
        sheet_by: this.sheetBy(),
        setup_filters: this.buildSetupFilters(),
      })
      .subscribe({
        next: (res) => {
          if (seq !== this.setupSeq) {
            return;
          }
          this.applySetup(res, hadSetup);
          this.splitByDistrict.set(!!res.split_by_district);
          if (res.ops?.length) {
            this.filterOps.set(res.ops);
          }
          this.maxSheets.set(res.max_sheets || 300);
          this.setupLoading.set(false);
          this.restoreListScroll(listScroll);
          if (this.step() === 2 && res.too_many) {
            this.error.set(res.message);
          } else if (this.step() === 2) {
            this.error.set('');
          }
        },
        error: (err) => {
          if (seq !== this.setupSeq) {
            return;
          }
          this.setupLoading.set(false);
          this.error.set(err?.error?.error || 'Could not load filter options.');
        },
      });
  }

  private applySetup(res: InteractiveSetup, keepOpenList: boolean): void {
    const previous = this.setup();
    if (!keepOpenList || !previous) {
      this.setup.set(res);
      return;
    }
    const prevByKey = new Map(previous.facets.map((facet) => [facet.key, facet]));
    this.setup.set({
      ...res,
      facets: res.facets.map((facet) => {
        const old = prevByKey.get(facet.key);
        if (facet.key !== this.openTextKey || !old?.values?.length || facet.type !== 'text') {
          return facet;
        }
        const nextByValue = new Map((facet.values || []).map((item) => [item.value, item]));
        const seen = new Set<string>();
        const values = old.values.map((item) => {
          seen.add(item.value);
          const fresh = nextByValue.get(item.value);
          if (fresh && fresh.count === item.count) {
            return item;
          }
          return fresh ? { ...item, count: fresh.count } : { ...item, count: 0 };
        });
        for (const item of facet.values || []) {
          if (!seen.has(item.value)) {
            values.push(item);
          }
        }
        return { ...facet, values };
      }),
    });
  }

  private openListScroll(): number {
    const list = document.querySelector('.filter-card--open .filter-card__list');
    return list instanceof HTMLElement ? list.scrollTop : 0;
  }

  private restoreListScroll(top: number): void {
    if (!top) {
      return;
    }
    requestAnimationFrame(() => {
      const list = document.querySelector('.filter-card--open .filter-card__list');
      if (list instanceof HTMLElement) {
        list.scrollTop = top;
      }
    });
  }

  protected onSetupFiltersChanged(): void {
    if (this.setupTimer) {
      clearTimeout(this.setupTimer);
    }
    this.setupTimer = setTimeout(() => this.loadSetup(), 280);
  }

  protected toggleTextPanel(key: string): void {
    this.textSearch = '';
    this.openTextKey = this.openTextKey === key ? null : key;
  }

  protected visibleTextValues(facet: SetupFacet): SetupFacetValue[] {
    const search = this.textSearch.trim().toLowerCase();
    const values = facet.values || [];
    if (!search || this.openTextKey !== facet.key) {
      return values;
    }
    return values.filter((item) => item.label.toLowerCase().includes(search));
  }

  protected isTextOn(key: string, value: string): boolean {
    const selected = this.textSelected[key];
    return !selected || selected.includes(value);
  }

  protected textFilterMode(key: string): 'all' | 'none' | 'some' {
    const selected = this.textSelected[key];
    if (!selected) {
      return 'all';
    }
    return selected.length ? 'some' : 'none';
  }

  protected textSelectedCount(facet: SetupFacet): string {
    const mode = this.textFilterMode(facet.key);
    if (mode === 'all') {
      return 'All';
    }
    if (mode === 'none') {
      return 'None';
    }
    return `${this.textSelected[facet.key].length} selected`;
  }

  protected toggleTextValue(facet: SetupFacet, value: string): void {
    const all = (facet.values || []).map((item) => item.value);
    const current = this.textSelected[facet.key] ? [...this.textSelected[facet.key]] : [...all];
    const next = current.includes(value)
      ? current.filter((item) => item !== value)
      : [...current, value];
    if (next.length === all.length) {
      delete this.textSelected[facet.key];
    } else {
      this.textSelected[facet.key] = next;
    }
    this.onSetupFiltersChanged();
  }

  protected clearTextFilter(key: string, event: Event): void {
    event.stopPropagation();
    delete this.textSelected[key];
    this.onSetupFiltersChanged();
  }

  protected unselectAllText(key: string, event: Event): void {
    event.stopPropagation();
    this.textSelected[key] = [];
    this.onSetupFiltersChanged();
  }

  protected selectMatchingText(facet: SetupFacet): void {
    const values = this.visibleTextValues(facet).map((item) => item.value);
    const all = (facet.values || []).map((item) => item.value);
    if (!values.length) {
      return;
    }
    if (values.length === all.length) {
      delete this.textSelected[facet.key];
    } else {
      this.textSelected[facet.key] = values;
    }
    this.onSetupFiltersChanged();
  }

  protected numberRule(key: string): { op: string; value: string } {
    return this.numberRules[key] || { op: 'gte', value: '' };
  }

  protected dateRule(key: string): { op: string; value: string } {
    return this.dateRules[key] || { op: 'gte', value: '' };
  }

  protected setNumberOp(key: string, op: string): void {
    const current = this.numberRule(key);
    this.numberRules[key] = { ...current, op };
    if (current.value.trim()) {
      this.onSetupFiltersChanged();
    }
  }

  protected setNumberValue(key: string, value: string): void {
    const current = this.numberRule(key);
    this.numberRules[key] = { op: current.op, value };
    this.onSetupFiltersChanged();
  }

  protected setDateOp(key: string, op: string): void {
    const current = this.dateRule(key);
    this.dateRules[key] = { ...current, op };
    if (current.value.trim()) {
      this.onSetupFiltersChanged();
    }
  }

  protected setDateValue(key: string, value: string): void {
    const current = this.dateRule(key);
    this.dateRules[key] = { op: current.op, value };
    this.onSetupFiltersChanged();
  }

  protected clearSetupFilters(): void {
    this.textSelected = {};
    this.numberRules = {};
    this.dateRules = {};
    this.loadSetup();
  }

  protected needsDistrictHint(): boolean {
    return this.sheetBy() === 'block' || this.sheetBy() === 'constituency';
  }

  private queryPayload(sheet = this.sheet()) {
    return {
      as_on_date: this.asOnDate,
      sheet_by: this.sheetBy(),
      columns: this.orderedKeys(this.selectedKeys()),
      sheet: sheet || undefined,
      filters: this.columnFilters(),
      setup_filters: this.buildSetupFilters(),
      sort: this.sort() || undefined,
      dir: this.sort() ? this.dir() : undefined,
    };
  }

  private loadPreview(): void {
    this.loading.set(true);
    this.sheet.set('');
    this.columnFilters.set({});
    this.sort.set('');
    this.openFilter = null;
    this.expanded.set('');
    this.api.interactivePreview(this.queryPayload('')).subscribe({
      next: (res) => {
        this.how.set(res.how);
        this.significance.set(res.significance);
        this.sheetByLabel.set(res.sheet_by_label || this.sheetByLabel());
        this.sheets.set(res.sheets);
        this.allRows.set(res.rows);
        this.columns.set(res.columns);
        this.splitByDistrict.set(!!res.split_by_district);
        this.exportDistricts.set(res.districts || []);
        this.loading.set(false);
      },
      error: (err) => {
        this.error.set(err?.error?.error || 'Could not build this report from Project metadata.');
        this.loading.set(false);
        this.sheets.set([]);
        this.allRows.set([]);
      },
    });
  }

  protected selectSheet(code: string): void {
    this.sheet.set(code);
    this.columnFilters.set({});
    this.sort.set('');
    this.openFilter = null;
  }

  protected cell(row: ReportPreviewRow, key: string): string {
    const value = row[key];
    return value === undefined || value === null ? '' : String(value);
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
    return values.sort((a, b) => a.localeCompare(b, undefined, { numeric: true }));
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

  protected download(currentSheetOnly = false): void {
    if (this.busy()) {
      return;
    }
    this.busy.set(true);
    this.error.set('');
    const sheet = currentSheetOnly ? this.sheet() : '';
    this.api.interactiveExport(this.queryPayload(sheet)).subscribe({
      next: (blob) => {
        const suffix = this.sheetByLabel() || 'Interactive';
        const zip = this.splitByDistrict() || blob.type.includes('zip');
        const district =
          !zip && this.exportDistricts().length === 1 ? this.exportDistricts()[0] : '';
        const base = district ? `Interactive-${suffix}-${district}` : `Interactive-${suffix}`;
        const name = zip
          ? excelFilename(`${base}-by-district`, this.asOnDate).replace(/\.xlsx$/i, '.zip')
          : excelFilename(base, this.asOnDate);
        this.api.saveBlob(blob, name);
        this.busy.set(false);
      },
      error: (err) => {
        this.busy.set(false);
        this.error.set(err?.error?.error || 'Download failed.');
      },
    });
  }
}
