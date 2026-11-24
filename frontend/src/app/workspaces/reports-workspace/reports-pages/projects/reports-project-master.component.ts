import { Component, HostListener, computed, effect, inject, OnDestroy, OnInit, signal, untracked } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { ActivatedRoute, Router } from '@angular/router';
import { Subscription } from 'rxjs';
import { ProtectedFileService } from '../../../../shared/components/protected-file/protected-file.service';
import { Spinner } from '../../../../shared/components/spinner/spinner';
import { Btn } from '../../../../shared/components/btn/btn';
import { AuthService } from '../../../gpms-workspace/gpms-services/authService.service';
import {
  DashboardSummary,
  ProjectViewPrefs,
  ReportProject,
  ReportsApiService,
  excelFilename,
  localIsoDate,
} from '../../reports-services/reports-api.service';
import { ReportsColumnOrderService } from '../../reports-services/reports-column-order.service';
import { DistrictScopeService } from '../../reports-services/district-scope.service';
import { ReportsDataTabs } from '../data-tabs/reports-data-tabs.component';
import { ExcelColumn, MASTER_EXCEL_COLUMNS } from './excel-columns';
import { emptyMasterDraft, payloadFromDraft } from './project-master-identity';
import { openGoogleMapDialog, resolveMapCoords } from '../../../../shared/components/photo-capture/photo-location';

const PAGE_SIZE = 50;
const MULTI_SEP = '||';
const BLANK = '__blank__';
/** Filters a dashboard link adds; the API names them for the chips. */
const DASHBOARD_PARAMS = [
  'scheme_id',
  'status_key',
  'physical_band',
  'reported',
  'amount_band',
  'exclude_dropped',
];
/** Dashboards the register may link back to. */
const DASHBOARD_ROUTES = ['/reports/scheme-dashboard', '/reports/amount-brackets'];
/** Columns of a list opened from the dashboard, until the user asks for all of them. */
const COMPACT_COLUMNS = new Set([
  'sl_no',
  'district',
  'block',
  'project_name',
  'fund',
  'status_label',
  'aa_amount',
  'agency',
  'physical_pct',
  'financial_pct',
]);

@Component({
  selector: 'app-reports-project-master',
  imports: [FormsModule, Spinner, ReportsDataTabs, Btn],
  templateUrl: './reports-project-master.component.html',
  styleUrl: './reports-register.scss',
})
export class ReportsProjectMasterComponent implements OnInit, OnDestroy {
  private readonly api = inject(ReportsApiService);
  private readonly auth = inject(AuthService);
  protected readonly files = inject(ProtectedFileService);
  private readonly route = inject(ActivatedRoute);
  private readonly router = inject(Router);
  private readonly columnOrder = inject(ReportsColumnOrderService);
  private readonly scope = inject(DistrictScopeService);
  private scopeSeen = false;
  private readonly reloadOnScope = effect(() => {
    this.scope.revision();
    // First run happens on page open, where ngOnInit already loads.
    if (!this.scopeSeen) {
      this.scopeSeen = true;
      return;
    }
    untracked(() => this.load());
  });

  protected readonly columns = computed(() => {
    const columns = this.columnOrder.order('project-master', MASTER_EXCEL_COLUMNS);
    return this.hasDashboardFilters() && !this.allColumns()
      ? columns.filter((col) => COMPACT_COLUMNS.has(col.key))
      : columns;
  });
  protected readonly pageSize = PAGE_SIZE;
  protected district = '';
  protected q = '';
  protected searchInput = '';
  protected page = 1;
  protected pageInput = 1;
  protected sort = '';
  protected dir: 'asc' | 'desc' = 'asc';
  protected selectedKey: string | null = null;
  protected readonly columnFilters = signal<Record<string, string>>({});
  private readonly dashboardFilters = signal<Record<string, string>>({});
  protected readonly hasDashboardFilters = computed(
    () => Object.keys(this.dashboardFilters()).length > 0,
  );
  protected readonly allColumns = signal(false);
  protected readonly dashboardChips = signal<{ param: string; label: string }[]>([]);
  protected readonly dashboardSummary = signal<DashboardSummary | null>(null);
  protected readonly exporting = signal(false);
  protected readonly downloadMenuOpen = signal(false);
  protected readonly exportError = signal('');
  protected dashboardUrl = '';
  // "Save My View": what this login last saved explicitly (filters, sort, district only).
  protected readonly savedView = signal<ProjectViewPrefs | null>(null);
  protected readonly viewSaving = signal(false);
  protected readonly viewMessage = signal('');
  protected readonly confirmViewReset = signal(false);
  protected openFilter: string | null = null;
  protected filterSearch = '';
  protected filterPos = { top: 0, left: 0 };
  protected readonly facetValues = signal<string[]>([]);
  protected readonly facetLoading = signal(false);
  private scrollToRow: number | null = null;
  private loadSub: Subscription | null = null;
  private facetSub: Subscription | null = null;

  protected readonly loading = signal(false);
  protected readonly zoomed = signal(false);
  // Column widths (px) and text wrapping: working state, kept by "Save My View".
  protected readonly colWidths = signal<Record<string, number>>({});
  protected readonly wrapAll = signal(false);
  protected readonly wrapCols = signal<string[]>([]);
  protected readonly hasColWidths = computed(() => Object.keys(this.colWidths()).length > 0);
  protected readonly resizing = signal(false);
  protected readonly count = signal(0);
  protected readonly rows = signal<ReportProject[]>([]);
  protected readonly districts = signal<{ name: string; count: number }[]>([]);
  protected readonly createOpen = signal(false);
  protected readonly creating = signal(false);
  protected readonly created = signal(false);
  protected readonly createDistricts = signal<string[]>([]);
  protected createDraft: Record<string, string> = emptyMasterDraft();
  protected createError = '';

  protected get canAdd(): boolean {
    return this.auth.canAdd();
  }
  protected get canDeleteProject(): boolean { return this.auth.isSu(); }
  protected get canExport(): boolean {
    return this.auth.hasModule('interactive');
  }

  protected toggleZoom(): void {
    this.zoomed.update((isZoomed) => !isZoomed);
  }

  private searchTimer: ReturnType<typeof setTimeout> | null = null;

  protected get pageCount(): number {
    return Math.max(1, Math.ceil(this.count() / PAGE_SIZE));
  }

  protected get sheetTitle(): string {
    const names = this.district.split(MULTI_SEP).filter(Boolean);
    if (!names.length) {
      return 'Projects';
    }
    if (names.length === 1) {
      return `District - ${names[0]}`;
    }
    return `${names.length} districts`;
  }

  protected get rangeLabel(): string {
    const total = this.count();
    if (!total) {
      return '0 rows';
    }
    const start = (this.page - 1) * PAGE_SIZE + 1;
    const end = Math.min(this.page * PAGE_SIZE, total);
    return `${start}–${end} of ${total}`;
  }

  protected get districtTotal(): number {
    return this.districts().reduce((sum, item) => sum + item.count, 0);
  }

  ngOnInit(): void {
    // Fetch this login's saved view first so it can be restored before the first load.
    this.api.projectView().subscribe({
      next: (res) => {
        this.savedView.set(res.view);
        this.applyLayout(res.view);
        this.subscribeToQuery(res.view);
      },
      error: () => this.subscribeToQuery(null),
    });
  }

  private subscribeToQuery(saved: ProjectViewPrefs | null): void {
    let first = true;
    this.route.queryParamMap.subscribe((params) => {
      // Restore the saved view once, when Project View opens with no view in the URL. Later
      // changes (including "Clear all") are working state and never re-apply it.
      if (first) {
        first = false;
        const hasViewParams = ['district', 'filters', 'sort', 'dir', ...DASHBOARD_PARAMS].some((k) =>
          params.has(k),
        );
        if (saved && !hasViewParams) {
          this.router.navigate([], {
            relativeTo: this.route,
            queryParams: {
              district: saved.district || null,
              filters: Object.keys(saved.filters).length ? JSON.stringify(saved.filters) : null,
              sort: saved.sort || null,
              dir: saved.sort && saved.dir === 'desc' ? 'desc' : null,
            },
            queryParamsHandling: 'merge',
            replaceUrl: true,
          });
          return;
        }
      }
      this.district = params.get('district') ?? '';
      this.q = params.get('q') ?? '';
      this.searchInput = this.q;
      this.page = Math.max(1, Number(params.get('page') || 1) || 1);
      this.pageInput = this.page;
      this.sort = params.get('sort') ?? '';
      this.dir = params.get('dir') === 'desc' ? 'desc' : 'asc';
      this.columnFilters.set(this.parseFilters(params.get('filters')));
      this.dashboardFilters.set(
        Object.fromEntries(
          DASHBOARD_PARAMS.filter((key) => params.has(key)).map((key) => [key, params.get(key) ?? '']),
        ),
      );
      const dashboardUrl = params.get('dashboardUrl') ?? '';
      this.dashboardUrl = DASHBOARD_ROUTES.some((route) => dashboardUrl.startsWith(route))
        ? dashboardUrl
        : '';
      // Coming back from a record: highlight that row and bring it into view.
      const sel = Number(params.get('sel'));
      this.scrollToRow = sel > 0 ? sel : null;
      if (this.scrollToRow) {
        this.selectedKey = `${this.scrollToRow}:`;
      }
      this.load();
    });
  }

  ngOnDestroy(): void {
    this.stopResize();
    if (this.searchTimer) {
      clearTimeout(this.searchTimer);
    }
    this.loadSub?.unsubscribe();
    this.facetSub?.unsubscribe();
  }

  protected get hasColumnFilters(): boolean {
    return Object.keys(this.columnFilters()).length > 0;
  }

  protected amountLabel(value: number): string {
    return value.toLocaleString('en-IN');
  }

  protected pctLabel(value: number | null): string {
    return value == null ? '–' : `${value}%`;
  }

  protected removeDashboardFilter(param: string): void {
    this.dashboardFilters.update((filters) => {
      const next = { ...filters };
      delete next[param];
      return next;
    });
    this.page = 1;
    this.writeQuery();
  }

  protected backToDashboard(): void {
    void this.router.navigateByUrl(this.dashboardUrl);
  }

  /** The list in words: its filters, then its districts. */
  private listLabels(): string[] {
    return [
      ...this.dashboardChips().map((chip) => chip.label),
      ...this.district.split(MULTI_SEP).filter(Boolean),
    ];
  }

  protected toggleDownloadMenu(event: Event): void {
    event.stopPropagation();
    this.downloadMenuOpen.update((open) => !open);
  }

  protected download(file: 'xlsx' | 'xlsx_single' | 'pdf'): void {
    this.downloadMenuOpen.set(false);
    if (this.exporting()) {
      return;
    }
    this.exporting.set(true);
    this.exportError.set('');
    const name = this.listLabels().join('_').replace(/[\\/:*?"<>|]+/g, '-') || 'Projects';
    this.api
      .projectMasterExport(file, {
        ...this.listQuery(),
        sort: this.sort || undefined,
        dir: this.sort ? this.dir : undefined,
      })
      .subscribe({
        next: (blob) => {
          const filename = excelFilename(name, localIsoDate());
          this.api.saveBlob(blob, file === 'pdf' ? filename.replace(/\.xlsx$/i, '.pdf') : filename);
          this.exporting.set(false);
        },
        error: () => {
          this.exporting.set(false);
          this.exportError.set('Could not build the file. Please try again.');
        },
      });
  }

  protected customizeReport(): void {
    void this.router.navigate(['/reports/interactive'], {
      queryParams: {
        register_view: JSON.stringify(this.listQuery()),
        report_label: this.listLabels().join(' · '),
      },
    });
  }

  protected onSearchInput(): void {
    if (this.searchTimer) {
      clearTimeout(this.searchTimer);
    }
    this.searchTimer = setTimeout(() => this.commitSearch(), 300);
  }

  protected commitSearch(): void {
    if (this.searchTimer) {
      clearTimeout(this.searchTimer);
      this.searchTimer = null;
    }
    const next = this.searchInput.trim();
    if (next === this.q) {
      return;
    }
    this.q = next;
    this.page = 1;
    this.writeQuery();
  }

  protected isDistrictChipActive(name: string): boolean {
    return this.district.split(MULTI_SEP).includes(name);
  }

  protected toggleDistrict(name: string): void {
    if (!name) {
      this.district = '';
      this.page = 1;
      this.writeQuery();
      return;
    }
    const current = this.district.split(MULTI_SEP).filter(Boolean);
    const next = current.includes(name)
      ? current.filter((item) => item !== name)
      : [...current, name];
    this.district = next.join(MULTI_SEP);
    this.page = 1;
    this.writeQuery();
  }

  protected sortBy(key: string, dir: 'asc' | 'desc'): void {
    this.sort = key;
    this.dir = dir;
    this.writeQuery();
  }

  protected cell(row: ReportProject, key: string): string {
    const value = (row as unknown as Record<string, unknown>)[key];
    if (value == null || value === '') {
      return '';
    }
    return String(value);
  }

  protected hasGpsMap(row: ReportProject): boolean {
    return !!resolveMapCoords(row.latitude, row.longitude, row.gps_location);
  }

  protected openGpsMap(row: ReportProject, event: Event): void {
    event.preventDefault();
    event.stopPropagation();
    const coords = resolveMapCoords(row.latitude, row.longitude, row.gps_location);
    if (!coords) {
      return;
    }
    openGoogleMapDialog(coords.latitude, coords.longitude, row.location || '');
  }

  protected pctWidth(row: ReportProject, key: string): string {
    const raw = this.cell(row, key).replace('%', '');
    const n = Number(raw);
    if (!Number.isFinite(n) || n <= 0) {
      return '0%';
    }
    return `${Math.min(100, n)}%`;
  }

  protected isSelected(row: ReportProject, col: ExcelColumn): boolean {
    return this.selectedKey === `${row.id}:${col.key}`;
  }

  protected isRowSelected(row: ReportProject): boolean {
    return !!this.selectedKey?.startsWith(`${row.id}:`);
  }

  protected selectCell(row: ReportProject, col: ExcelColumn, event: Event): void {
    event.stopPropagation();
    // stopPropagation keeps this click from reaching document:click, so close the menu here.
    this.openFilter = null;
    this.selectedKey = `${row.id}:${col.key}`;
  }

  protected isFiltered(key: string): boolean {
    return (key === 'district' && !!this.district) || key in this.columnFilters();
  }

  protected filterValues(key: string): string[] {
    const search = this.filterSearch.trim().toLowerCase();
    // Options come from the server (all matching projects), not the current page.
    return this.facetValues().filter(
      (value) => !search || (value || '(blanks)').toLowerCase().includes(search),
    ).sort((a, b) => a.localeCompare(b));
  }
  protected toggleFilter(key: string, event: Event): void {
    event.stopPropagation();
    this.filterSearch = '';
    if (this.openFilter === key) { this.openFilter = null; return; }
    const rect = (event.currentTarget as HTMLElement).getBoundingClientRect();
    this.filterPos = { top: rect.bottom + 8, left: Math.max(8, Math.min(rect.left, window.innerWidth - 288)) };
    this.openFilter = key;
    this.loadFacet(key);
  }
  private loadFacet(key: string): void {
    this.facetSub?.unsubscribe();
    this.facetValues.set([]);
    this.facetLoading.set(true);
    this.facetSub = this.api.projectMasterFacet(key, this.listQuery()).subscribe({
      next: (res) => {
        this.facetValues.set(res.values || []);
        this.facetLoading.set(false);
      },
      error: () => this.facetLoading.set(false),
    });
  }
  protected isFilterValueActive(key: string, value: string): boolean {
    return (this.columnFilters()[key] || '').split(MULTI_SEP).includes(value || BLANK);
  }
  protected toggleFilterValue(key: string, value: string): void {
    const encoded = value || BLANK;
    this.columnFilters.update((filters) => {
      const selected = (filters[key] || '').split(MULTI_SEP).filter(Boolean);
      const next = selected.includes(encoded) ? selected.filter((item) => item !== encoded) : [...selected, encoded];
      const updated = { ...filters };
      if (next.length) updated[key] = next.join(MULTI_SEP); else delete updated[key];
      return updated;
    });
    this.page = 1;
    this.pageInput = 1;
    this.writeQuery();
  }
  protected clearColumnFilter(key: string): void { this.columnFilters.update((filters) => { const next = { ...filters }; delete next[key]; return next; }); this.page = 1; this.pageInput = 1; this.writeQuery(); }
  protected deleteProject(row: ReportProject, event: Event): void {
    event.stopPropagation();
    const reason = window.prompt(`Why should “${row.project_name}” be deleted?`);
    if (!reason?.trim() || !window.confirm('Archive this project and permanently delete it from Project Master?')) return;
    this.api.deleteProjectMaster(row.id, reason.trim()).subscribe({ next: () => this.load(), error: (err) => window.alert(err?.error?.error || 'Could not delete project.') });
  }

  protected openRecord(row: ReportProject, event?: Event): void {
    event?.stopPropagation();
    event?.preventDefault();
    // Remember the filtered list (and this row) so "← Projects" comes back to it.
    const returnUrl = this.router.serializeUrl(
      this.router.createUrlTree([], {
        relativeTo: this.route,
        queryParams: { sel: row.id },
        queryParamsHandling: 'merge',
      }),
    );
    this.router.navigate(['/reports/register', row.id, 'stages'], {
      queryParams: { returnUrl },
    });
  }

  protected openCreate(): void {
    if (!this.canAdd || this.creating()) {
      return;
    }
    this.createError = '';
    this.createDraft = emptyMasterDraft();
    const names = this.district.split(MULTI_SEP).filter(Boolean);
    if (names.length === 1) {
      this.createDraft['district'] = names[0];
    }
    // Full district master list (same source the stages form uses), loaded once.
    if (!this.createDistricts().length) {
      const fallback = () => this.createDistricts.set(this.districts().map((item) => item.name));
      this.api.nameRows('districts').subscribe({
        next: (res) => {
          const items = (res.items || []).map((item) => item.name).filter(Boolean);
          if (items.length) {
            this.createDistricts.set(items);
          } else {
            fallback();
          }
        },
        error: fallback,
      });
    }
    this.createOpen.set(true);
  }

  protected closeCreate(): void {
    if (this.creating()) {
      return;
    }
    this.createOpen.set(false);
    this.createError = '';
    this.createDraft = emptyMasterDraft();
  }

  protected saveCreate(): void {
    if (!this.canAdd || this.creating()) {
      return;
    }
    const payload = payloadFromDraft(this.createDraft);
    if (!payload['district']) {
      this.createError = 'District Name is required';
      return;
    }
    if (!payload['project_name']) {
      this.createError = 'Name of Project is required';
      return;
    }
    this.creating.set(true);
    this.createError = '';
    this.api.createProjectMaster(payload).subscribe({
      next: (res) => {
        const project = res?.project;
        if (!project?.id) {
          // No id came back: fall back to refreshing the list.
          this.creating.set(false);
          this.createOpen.set(false);
          this.createDraft = emptyMasterDraft();
          this.page = 1;
          this.writeQuery();
          return;
        }
        // Show "Created" briefly, then open the new project's stages like Edit does.
        // "← Projects" returns newest-first, so the new row is on page 1 and highlighted.
        const returnUrl = this.router.serializeUrl(
          this.router.createUrlTree([], {
            relativeTo: this.route,
            queryParams: { sort: 'created_date', dir: 'desc', sel: project.id },
          }),
        );
        this.created.set(true);
        setTimeout(() => {
          this.creating.set(false);
          this.created.set(false);
          this.createOpen.set(false);
          this.createDraft = emptyMasterDraft();
          this.router.navigate(['/reports/register', project.id, 'stages'], {
            queryParams: { returnUrl },
          });
        }, 600);
      },
      error: (err) => {
        this.creating.set(false);
        this.createError = err?.error?.error || 'Could not add this project.';
      },
    });
  }

  protected prevPage(): void {
    if (this.page <= 1) {
      return;
    }
    this.page -= 1;
    this.pageInput = this.page;
    this.writeQuery();
  }

  protected nextPage(): void {
    if (this.page >= this.pageCount) {
      return;
    }
    this.page += 1;
    this.pageInput = this.page;
    this.writeQuery();
  }

  protected goToPage(): void {
    const next = Math.min(this.pageCount, Math.max(1, Number(this.pageInput) || 1));
    this.pageInput = next;
    if (next === this.page) {
      return;
    }
    this.page = next;
    this.writeQuery();
  }

  private viewKey(view: ProjectViewPrefs | null): string {
    const v = view ?? { filters: {}, sort: '', dir: 'asc', district: '' };
    const sortedKeys = <T>(obj: Record<string, T>) =>
      Object.fromEntries(Object.entries(obj).sort(([a], [b]) => a.localeCompare(b)));
    const wrapAll = !!v.wrap_all;
    return JSON.stringify({
      filters: sortedKeys(v.filters),
      sort: v.sort,
      dir: v.sort ? v.dir : 'asc',
      district: v.district,
      widths: sortedKeys(v.widths ?? {}),
      wrap_all: wrapAll,
      // With the whole table wrapped, the per-column list means nothing.
      wrap_cols: wrapAll ? [] : [...(v.wrap_cols ?? [])].sort(),
    });
  }

  /** The view on screen right now. Search text, page and the highlighted row are not part of it. */
  private currentView(): ProjectViewPrefs {
    const view: ProjectViewPrefs = {
      filters: { ...this.columnFilters() },
      sort: this.sort,
      dir: this.sort && this.dir === 'desc' ? 'desc' : 'asc',
      district: this.district,
    };
    // Sent only when set, like the server stores them.
    if (this.hasColWidths()) {
      view.widths = { ...this.colWidths() };
    }
    if (this.wrapAll()) {
      view.wrap_all = true;
    } else if (this.wrapCols().length) {
      view.wrap_cols = [...this.wrapCols()];
    }
    return view;
  }

  /** Put a saved view's column widths and wrapping on screen (what is not saved is cleared). */
  private applyLayout(view: ProjectViewPrefs | null): void {
    this.colWidths.set({ ...(view?.widths ?? {}) });
    this.wrapAll.set(!!view?.wrap_all);
    this.wrapCols.set(view?.wrap_all ? [] : [...(view?.wrap_cols ?? [])]);
  }

  // --- Column width and text wrapping ------------------------------------------------------
  protected static readonly MIN_COL_WIDTH = 56;
  protected static readonly MAX_COL_WIDTH = 1200;
  private dragCleanup: (() => void) | null = null;

  /** Inline size for a resized column (header and cells); null leaves the default CSS width. */
  protected colStyle(key: string): Record<string, string> | null {
    const width = this.colWidths()[key];
    if (!width) {
      return null;
    }
    return { width: `${width}px`, 'min-width': `${width}px`, 'max-width': `${width}px` };
  }

  protected isWrapped(key: string): boolean {
    return this.wrapAll() || this.wrapCols().includes(key);
  }

  protected toggleWrapAll(): void {
    this.wrapAll.update((on) => !on);
    this.wrapCols.set([]);
  }

  protected toggleWrapCol(key: string, event: Event): void {
    event.stopPropagation();
    if (this.wrapAll()) {
      // Whole table was wrapped: switch it off for this column only.
      this.wrapAll.set(false);
      this.wrapCols.set(this.columns().map((col) => col.key).filter((k) => k !== key));
      return;
    }
    this.wrapCols.update((keys) => (keys.includes(key) ? keys.filter((k) => k !== key) : [...keys, key]));
  }

  /**
   * First resize: pin every column at the width it has now, so only the dragged column
   * changes (the table stops stretching to fill the screen once any width is set).
   */
  private freezeColWidths(th: HTMLElement): void {
    if (this.hasColWidths()) {
      return;
    }
    const frozen: Record<string, number> = {};
    Array.from(th.parentElement?.children ?? []).forEach((cell, index) => {
      const key = this.columns()[index]?.key;
      if (key && key !== 'sl_no') {
        frozen[key] = Math.round(
          Math.min(ReportsProjectMasterComponent.MAX_COL_WIDTH, Math.max(ReportsProjectMasterComponent.MIN_COL_WIDTH, cell.getBoundingClientRect().width)),
        );
      }
    });
    this.colWidths.set(frozen);
  }

  private setColWidth(key: string, width: number): void {
    const clamped = Math.round(
      Math.min(ReportsProjectMasterComponent.MAX_COL_WIDTH, Math.max(ReportsProjectMasterComponent.MIN_COL_WIDTH, width)),
    );
    this.colWidths.update((widths) => ({ ...widths, [key]: clamped }));
  }

  /** Drag the right edge of a header to resize its column. */
  protected startResize(key: string, event: MouseEvent): void {
    if (event.button !== 0) {
      return;
    }
    event.preventDefault();
    event.stopPropagation(); // not a sort click, not a double-click on the row
    const th = (event.currentTarget as HTMLElement).closest('th');
    if (!th) {
      return;
    }
    this.stopResize();
    const startX = event.clientX;
    const startWidth = th.getBoundingClientRect().width;
    this.freezeColWidths(th);
    const move = (e: MouseEvent) => this.setColWidth(key, startWidth + (e.clientX - startX));
    const up = () => this.stopResize();
    document.addEventListener('mousemove', move);
    document.addEventListener('mouseup', up);
    document.body.style.cursor = 'col-resize';
    document.body.style.userSelect = 'none';
    this.resizing.set(true);
    this.dragCleanup = () => {
      document.removeEventListener('mousemove', move);
      document.removeEventListener('mouseup', up);
      document.body.style.cursor = '';
      document.body.style.userSelect = '';
      this.resizing.set(false);
    };
  }

  private stopResize(): void {
    this.dragCleanup?.();
    this.dragCleanup = null;
  }

  /** Double-click a header edge: fit the column to its longest cell, like Excel. */
  protected autoFit(key: string, event: MouseEvent): void {
    event.preventDefault();
    event.stopPropagation();
    this.stopResize();
    const th = (event.currentTarget as HTMLElement).closest('th');
    const table = th?.closest('table');
    if (!th || !table) {
      return;
    }
    const index = Array.from(th.parentElement?.children ?? []).indexOf(th);
    this.freezeColWidths(th);
    // Let the table lay every column out at its natural one-line width, measure, then undo.
    table.classList.add('sheet--measuring');
    const widest = Math.ceil(
      Math.max(
        ...Array.from(table.rows).map((row) => row.cells[index]?.getBoundingClientRect().width ?? 0),
      ),
    );
    table.classList.remove('sheet--measuring');
    if (widest > 0) {
      this.setColWidth(key, widest + 2);
      // A fitted column shows its text on one line.
      this.wrapAll.set(false);
      this.wrapCols.update((keys) => keys.filter((k) => k !== key));
    }
  }

  /** True when the screen differs from what was last saved (or from "nothing saved"). */
  protected get viewDirty(): boolean {
    // A list opened from the dashboard is a one-off look, not a change to the saved view.
    if (this.hasDashboardFilters()) {
      return false;
    }
    return this.viewKey(this.currentView()) !== this.viewKey(this.savedView());
  }

  protected saveMyView(): void {
    if (!this.viewDirty || this.viewSaving()) {
      return;
    }
    this.viewSaving.set(true);
    this.viewMessage.set('');
    this.api.saveProjectView(this.currentView()).subscribe({
      next: (res) => {
        this.savedView.set(res.view);
        this.viewSaving.set(false);
        this.viewMessage.set('Saved. Project View will open with this view.');
      },
      error: (err) => {
        this.viewSaving.set(false);
        this.viewMessage.set(err?.error?.error || 'Could not save your view.');
      },
    });
  }

  /**
   * Throw away what is unsaved: filters, sort, district, column widths and wrapping go back to
   * the last saved view (or to the defaults when nothing was ever saved). Search stays.
   */
  protected undoChanges(): void {
    if (!this.viewDirty || this.viewSaving()) {
      return;
    }
    const saved = this.savedView();
    this.applyLayout(saved);
    this.columnFilters.set({ ...(saved?.filters ?? {}) });
    this.district = saved?.district ?? '';
    this.sort = saved?.sort ?? '';
    this.dir = saved?.sort && saved.dir === 'desc' ? 'desc' : 'asc';
    this.page = 1;
    this.pageInput = 1;
    this.viewMessage.set('Changes undone.');
    this.writeQuery();
  }

  protected askResetView(): void {
    this.confirmViewReset.set(true);
  }

  protected cancelResetView(): void {
    this.confirmViewReset.set(false);
  }

  /** Forget the saved view and clear what is on screen. */
  protected resetMyView(): void {
    if (this.viewSaving()) {
      return;
    }
    this.viewSaving.set(true);
    this.api.resetProjectView().subscribe({
      next: () => {
        this.savedView.set(null);
        this.applyLayout(null);
        this.viewSaving.set(false);
        this.confirmViewReset.set(false);
        this.viewMessage.set('Your saved view was removed.');
        this.clearAll();
      },
      error: (err) => {
        this.viewSaving.set(false);
        this.viewMessage.set(err?.error?.error || 'Could not reset your view.');
      },
    });
  }

  protected clearAll(): void {
    this.district = '';
    this.q = '';
    this.searchInput = '';
    this.page = 1;
    this.sort = '';
    this.dir = 'asc';
    this.columnFilters.set({});
    this.dashboardFilters.set({});
    this.allColumns.set(false);
    this.writeQuery();
  }

  @HostListener('document:click')
  protected closeMenus(): void {
    this.openFilter = null;
    this.downloadMenuOpen.set(false);
  }

  @HostListener('document:keydown.escape')
  protected onEscape(): void {
    if (this.createOpen()) {
      this.closeCreate();
      return;
    }
    if (this.openFilter) {
      this.openFilter = null;
      return;
    }
    this.selectedKey = null;
  }

  private writeQuery(): void {
    const queryParams: Record<string, string | number | null> = {
      district: this.district || null,
      q: this.q || null,
      page: this.page > 1 ? this.page : null,
      sort: this.sort || null,
      dir: this.sort && this.dir === 'desc' ? 'desc' : null,
      filters: this.hasColumnFilters ? JSON.stringify(this.columnFilters()) : null,
      ...Object.fromEntries(DASHBOARD_PARAMS.map((key) => [key, this.dashboardFilters()[key] ?? null])),
      // The returned-to row highlight is a one-off; drop it once the user moves on.
      sel: null,
    };
    // The router ignores navigation to the same URL, so reload directly then.
    const current = this.route.snapshot.queryParamMap;
    const unchanged = Object.entries(queryParams).every(
      ([key, value]) => current.get(key) === (value === null ? null : String(value)),
    );
    if (unchanged) {
      this.load();
      return;
    }
    this.router.navigate([], {
      relativeTo: this.route,
      queryParams,
      queryParamsHandling: 'merge',
    });
  }

  // Column filters live in the URL so they survive opening a record and coming back.
  private parseFilters(raw: string | null): Record<string, string> {
    if (!raw) {
      return {};
    }
    try {
      const parsed: unknown = JSON.parse(raw);
      if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) {
        return {};
      }
      return Object.fromEntries(
        Object.entries(parsed).filter(([, value]) => typeof value === 'string' && value),
      ) as Record<string, string>;
    } catch {
      return {};
    }
  }

  private revealReturnedRow(): void {
    const id = this.scrollToRow;
    if (!id) {
      return;
    }
    this.scrollToRow = null;
    // Wait for the new rows to render before scrolling.
    setTimeout(() =>
      document.querySelector(`tr[data-row-id="${id}"]`)?.scrollIntoView({ block: 'center' }),
    );
  }

  private listQuery() {
    return {
      q: this.q || undefined,
      district: this.district || undefined,
      ...this.dashboardFilters(),
      filters: Object.keys(this.columnFilters()).length ? JSON.stringify(Object.fromEntries(Object.entries(this.columnFilters()).map(([key, value]) => [key, value.split(MULTI_SEP).map((item) => item === BLANK ? '' : item)]))) : undefined,
    };
  }

  private load(): void {
    this.loading.set(true);
    // Cancel an in-flight request so an older response cannot overwrite a newer one.
    this.loadSub?.unsubscribe();
    this.loadSub = this.api
      .projectMaster({
        ...this.listQuery(),
        limit: PAGE_SIZE,
        offset: (this.page - 1) * PAGE_SIZE,
        sort: this.sort || undefined,
        dir: this.sort ? this.dir : undefined,
      })
      .subscribe({
        next: (res) => {
          this.count.set(res.count);
          this.rows.set(res.projects || []);
          this.dashboardChips.set(res.dashboard_filters || []);
          this.dashboardSummary.set(res.dashboard_summary ?? null);
          this.districts.set(
            (res.districts || []).filter((item) => item.name && item.name !== 'Unassigned'),
          );
          this.loading.set(false);
          this.revealReturnedRow();
        },
        error: () => {
          this.rows.set([]);
          this.count.set(0);
          this.loading.set(false);
        },
      });
  }
}
