import {
  Component,
  HostListener,
  computed,
  effect,
  inject,
  signal,
  untracked,
} from '@angular/core';
import { NgTemplateOutlet } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { ActivatedRoute, Router } from '@angular/router';
import { Btn } from '../../../../shared/components/btn/btn';
import { Spinner } from '../../../../shared/components/spinner/spinner';
import {
  InteractiveMeta,
  InteractivePreset,
  InteractivePresetFilterItem,
  InteractivePresetPayload,
  InteractiveSetup,
  ReportColumn,
  ReportPreviewRow,
  ReportSheet,
  ReportsApiService,
  SetupFacet,
  SetupFacetValue,
  SetupFilters,
  SetupKeyword,
  SetupRangeRule,
  SetupRuleJoin,
  SetupTextRule,
  excelFilename,
  localIsoDate,
  compareMixedText,
  compareStatusPriority,
  STATUS_PRIORITY_LABEL,
  STATUS_PRIORITY_SORT_KEY,
} from '../../reports-services/reports-api.service';
import { DistrictScopeService } from '../../reports-services/district-scope.service';
import { ReportsColumnOrderService } from '../../reports-services/reports-column-order.service';
import { PresetTab, presetOwners, presetsForTab } from '../../reports-services/preset-tabs';
import {
  CompareRow,
  ListDiff,
  compareFilters,
  compareLabel,
  compareLists,
} from '../../reports-services/preset-compare';
import { MASTER_EXCEL_COLUMNS } from '../projects/excel-columns';

const BLANK = '__blank__';
const MULTI_SEP = '||';
/** Keep in sync with report_gen/views.py::COLUMN_CATEGORIES (Excel / PPT category band). */
const COLUMN_GROUPS = [
  { id: 'details', label: 'Project details' },
  { id: 'planning', label: 'Planning' },
  { id: 'approvals', label: 'Approvals & revisions' },
  { id: 'tender', label: 'Tender & agreement' },
  { id: 'progress', label: 'Progress' },
  { id: 'bills', label: 'Bills & payments' },
  { id: 'issues', label: 'Project issues' },
] as const;
const CENTER_KEYS = new Set([
  'sl_no',
  'aa_amount',
  'revised_aa_amount',
  'agreement_amount',
  'revised_amount',
  'physical_pct',
  'financial_pct',
  'previous_physical_pct',
  'previous_financial_pct',
  'difference_physical_pct',
  'difference_financial_pct',
  'bill_amount_hq',
  'expenditure',
  'fund_requirement',
  'fund_requirement_2026_09',
  'fund_requirement_2026_10',
  'fund_requirement_2026_11',
  'fund_requirement_2026_12',
  'created_date',
  'updated_date',
]);

const FILTER_GROUPS = [
  { id: 'search', label: 'Text search' },
  { id: 'details', label: 'Project details' },
  { id: 'amount', label: 'Amounts' },
  { id: 'dates', label: 'Dates' },
  { id: 'other', label: 'Status & other' },
] as const;
const VALUELESS_OPS = new Set(['blank', 'not_blank']);
const TWO_VALUE_OPS = new Set(['between', 'not_between']);
/** Keep in sync with report_gen/interactive.py::MAX_CONDITIONS. */
const MAX_CONDITIONS = 5;

/** Several conditions on one field, joined by AND / OR (e.g. amount > 50 AND < 100). */
interface RuleGroup<T> {
  join: SetupRuleJoin;
  conditions: T[];
}
const DEFAULT_TEXT_OPS: [string, string][] = [
  ['contains', 'contains'],
  ['not_contains', 'does not contain'],
  ['starts_with', 'starts with'],
  ['ends_with', 'ends with'],
  ['equals', 'equals'],
  ['blank', 'is blank'],
  ['not_blank', 'has a value'],
];
const EMPTY_KEYWORD: Required<SetupKeyword> = { value: '', field: '', mode: 'all' };

type WizardStep = 1 | 2 | 3 | 4;
type HomeTab = PresetTab | 'new';

/** Side-by-side setup diff of two saved reports (sheet split, filters, columns). */
interface PresetCompare {
  a: InteractivePreset;
  b: InteractivePreset;
  sheetSame: boolean;
  filters: CompareRow[];
  columns: ListDiff<ReportColumn>;
}

/** The Projects register list a report was opened from, as sent in the URL. */
function parseRegisterView(raw: string | null): Record<string, string> | null {
  try {
    const view = JSON.parse(raw ?? '');
    return view && typeof view === 'object' && !Array.isArray(view) ? view : null;
  } catch {
    return null;
  }
}

@Component({
  selector: 'app-reports-interactive',
  imports: [FormsModule, NgTemplateOutlet, Btn, Spinner],
  templateUrl: './reports-interactive.component.html',
  styleUrls: [
    '../r1/reports-r1.component.scss',
    './reports-interactive.component.scss',
    './report-saved-reports.scss',
    './report-filter-sections.scss',
  ],
  host: {
    '[class.workbook-mode]': 'step() === 4',
  },
})
export class ReportsInteractiveComponent {
  private readonly api = inject(ReportsApiService);
  private readonly scope = inject(DistrictScopeService);
  private readonly columnOrder = inject(ReportsColumnOrderService);
  private readonly route = inject(ActivatedRoute);
  private readonly router = inject(Router);
  private pendingPresetId: number | null = null;
  protected readonly registerView = signal<Record<string, string> | null>(null);
  protected readonly registerLabel = signal('');
  private readonly reloadOnScope = effect(() => {
    this.scope.revision();
    untracked(() => {
      if (this.step() === 2) {
        this.loadSetup();
      } else if (this.step() === 4) {
        this.loadPreview();
      }
    });
  });

  protected asOnDate = localIsoDate();
  protected readonly step = signal<WizardStep>(1);
  protected readonly zoomed = signal(false);
  protected readonly sheetBy = signal('district');
  protected readonly selectedKeys = signal<string[]>([]);
  protected readonly sheet = signal('');
  protected readonly sort = signal(STATUS_PRIORITY_SORT_KEY);
  protected readonly dir = signal<'asc' | 'desc'>('asc');
  protected readonly orderByOptions = signal<ReportColumn[]>([
    {
      key: STATUS_PRIORITY_SORT_KEY,
      label: STATUS_PRIORITY_LABEL,
    },
  ]);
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
  protected readonly includeDistrictSummary = signal(false);
  protected readonly downloadMenuOpen = signal(false);
  protected readonly exportDistricts = signal<string[]>([]);
  protected readonly filterOps = signal<[string, string][]>([]);
  protected readonly textOps = signal<[string, string][]>(DEFAULT_TEXT_OPS);
  protected readonly maxSheets = signal(300);
  protected readonly presets = signal<InteractivePreset[]>([]);
  protected readonly activePreset = signal<InteractivePreset | null>(null);
  protected readonly homeTab = signal<HomeTab>('mine');
  protected readonly isAdmin = signal(false);
  protected readonly ownerFilter = signal<number | null>(null);
  protected readonly sharingPresetId = signal<number | null>(null);
  protected readonly copyingPresetId = signal<number | null>(null);
  protected readonly compareFrom = signal<InteractivePreset | null>(null);
  protected readonly compareToId = signal<number | null>(null);
  protected readonly saveOpen = signal(false);
  protected readonly saveAsNew = signal(false);
  protected readonly savingPreset = signal(false);
  protected textSelected: Record<string, string[]> = {};

  protected toggleZoom(): void {
    this.zoomed.update((isZoomed) => !isZoomed);
  }
  protected numberRules: Record<string, RuleGroup<SetupRangeRule>> = {};
  protected dateRules: Record<string, RuleGroup<SetupRangeRule>> = {};
  protected textMatch: Record<string, RuleGroup<SetupTextRule>> = {};
  protected readonly maxConditions = MAX_CONDITIONS;
  protected keyword: Required<SetupKeyword> = { ...EMPTY_KEYWORD };
  protected openTextKey: string | null = 'district';
  // Expanded filter sections: Text search starts open, the rest folded.
  // Folding only hides a section, its filter values stay applied.
  protected openGroups: Record<string, boolean> = { search: true };
  // Expanded column sections on the Columns step: Project details starts open.
  protected openColumnGroups: Record<string, boolean> = { details: true };
  protected textSearch = '';
  protected saveTitle = '';
  protected saveDesc = '';
  protected saveError = '';
  protected deletingPresetId: number | null = null;
  protected readonly presetSearch = signal('');
  private defaultSheetBy = 'district';
  private defaultColumns: string[] = [];
  private setupTimer: ReturnType<typeof setTimeout> | null = null;
  private setupSeq = 0;

  protected readonly grouped = computed(() => !!this.sheetBy());
  protected readonly allChipLabel = computed(() =>
    this.grouped() ? 'All sheets' : 'All projects',
  );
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
    if (!sortKey || sortKey === STATUS_PRIORITY_SORT_KEY || sortKey === 'sl_no') {
      list = [...list].sort(compareStatusPriority);
    } else {
      list = [...list].sort((a, b) => {
        const cmp = compareMixedText(this.cell(a, sortKey), this.cell(b, sortKey));
        return dir === 'desc' ? -cmp : cmp;
      });
    }
    return list.map((row, index) => ({ ...row, sl_no: index + 1 }));
  });
  protected readonly orderByLabel = computed(() => {
    const key = this.sort();
    return (
      this.orderByOptions().find((item) => item.key === key)?.label ||
      this.dataColumns().find((item) => item.key === key)?.label ||
      'Status priority'
    );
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
  protected readonly nextBlockedReason = computed(() => {
    if (this.setupLoading()) {
      return this.setup()
        ? 'Updating the sheet count for these filters…'
        : 'Counting how many Excel sheets these filters would create…';
    }
    const setup = this.setup();
    if (setup?.too_many) {
      return (
        setup.message ||
        `This grouping would create more than ${this.maxSheets()} Excel sheets. Narrow the filters first.`
      );
    }
    return '';
  });
  protected readonly previewBlockedReason = computed(() =>
    this.selectedCount() ? '' : 'Select at least one column to build the preview.',
  );
  protected readonly presetOwners = computed(() => presetOwners(this.presets()));
  protected readonly mineCount = computed(() => presetsForTab(this.presets(), 'mine').length);
  protected readonly globalCount = computed(() => presetsForTab(this.presets(), 'global').length);
  protected readonly visiblePresets = computed(() => {
    const search = this.presetSearch().trim().toLowerCase();
    const tab = this.homeTab();
    const items = tab === 'new' ? [] : presetsForTab(this.presets(), tab, this.ownerFilter());
    if (!search) {
      return items;
    }
    return items.filter((item) => {
      const hay = [
        item.title,
        item.description || '',
        item.sheet_by_label || '',
        ...this.presetColumns(item).map((col) => col.label),
        ...this.presetFilters(item).map((filter) => `${filter.label} ${filter.summary}`),
      ]
        .join(' ')
        .toLowerCase();
      return hay.includes(search);
    });
  });
  protected readonly compareOptions = computed(() => {
    const from = this.compareFrom();
    return from ? this.presets().filter((item) => item.id !== from.id) : [];
  });
  protected readonly compareResult = computed<PresetCompare | null>(() => {
    const a = this.compareFrom();
    const b = this.presets().find((item) => item.id === this.compareToId());
    if (!a || !b) {
      return null;
    }
    return {
      a,
      b,
      sheetSame: (a.sheet_by || '') === (b.sheet_by || ''),
      filters: compareFilters(this.presetFilters(a), this.presetFilters(b)),
      columns: compareLists(this.presetColumns(a), this.presetColumns(b), (col) => col.key),
    };
  });
  protected readonly compareLabel = compareLabel;

  constructor() {
    this.route.queryParamMap.subscribe((params) => {
      const raw = params.get('preset');
      const id = raw ? Number(raw) : NaN;
      this.pendingPresetId = Number.isFinite(id) && id > 0 ? id : null;
      this.registerView.set(parseRegisterView(params.get('register_view')));
      this.registerLabel.set(params.get('report_label') ?? '');
      this.tryApplyPendingPreset();
    });
    this.api.interactiveMeta().subscribe({
      next: (meta) => this.applyMeta(meta),
      error: () => {
        this.error.set('Could not load Interactive Report options.');
        this.metaLoading.set(false);
      },
    });
    this.loadPresets();
  }

  private applyMeta(meta: InteractiveMeta): void {
    this.sheetByOptions.set(meta.sheet_by);
    this.dataColumns.set(meta.columns);
    this.sheetBy.set(meta.defaults.sheet_by);
    this.selectedKeys.set([...meta.defaults.columns]);
    this.defaultSheetBy = meta.defaults.sheet_by;
    this.defaultColumns = [...meta.defaults.columns];
    this.sheetByLabel.set(
      meta.sheet_by.find((item) => item.key === meta.defaults.sheet_by)?.label || 'District Name',
    );
    this.filterOps.set(
      meta.filter_ops?.number || [
        ['eq', '='],
        ['gte', '≥'],
        ['lte', '≤'],
      ],
    );
    if (meta.filter_ops?.text?.length) {
      this.textOps.set(meta.filter_ops.text);
    }
    this.maxSheets.set(meta.max_sheets || 300);
    const orderOptions = meta.order_by?.length
      ? meta.order_by
      : [
          {
            key: STATUS_PRIORITY_SORT_KEY,
            label: STATUS_PRIORITY_LABEL,
          },
          ...meta.columns,
        ];
    this.orderByOptions.set(orderOptions);
    this.sort.set(meta.defaults.order_by || STATUS_PRIORITY_SORT_KEY);
    this.dir.set(meta.defaults.order_dir === 'desc' ? 'desc' : 'asc');
    this.metaLoading.set(false);
    this.tryApplyPendingPreset();
  }

  @HostListener('document:click')
  protected closeMenus(): void {
    this.openFilter = null;
    this.openTextKey = null;
    this.downloadMenuOpen.set(false);
  }

  @HostListener('document:keydown.escape')
  protected onEscape(): void {
    if (this.saveOpen()) {
      this.closeSave();
      return;
    }
    this.openFilter = null;
    this.downloadMenuOpen.set(false);
  }

  protected toggleDownloadMenu(event: Event): void {
    event.stopPropagation();
    this.downloadMenuOpen.update((open) => !open);
  }

  /** Menu label of the grouped Excel download (one sheet per group, or a ZIP). */
  protected excelMenuLabel(): string {
    const summary = this.includeDistrictSummary() ? ' (with summary)' : '';
    if (this.splitByDistrict()) {
      return `Excel ZIP District Wise${summary}`;
    }
    const group = this.sheetBy() ? this.sheetByLabel() : '';
    return `${group ? `Excel ${group} Wise` : 'Excel'}${summary}`;
  }

  protected columnGroup(key: string): string {
    return MASTER_EXCEL_COLUMNS.find((col) => col.key === key)?.group || 'details';
  }

  protected wrap(key: string): boolean {
    return !!MASTER_EXCEL_COLUMNS.find((col) => col.key === key)?.wrap;
  }

  protected center(key: string): boolean {
    const col = MASTER_EXCEL_COLUMNS.find((item) => item.key === key);
    return col?.align === 'center' || CENTER_KEYS.has(key);
  }

  protected isSelected(key: string): boolean {
    return this.selectedKeys().includes(key);
  }

  private orderedKeys(keys: string[]): string[] {
    const unique = [...new Set(keys)];
    const preset = this.activePreset();
    const preferred = preset
      ? this.columnOrder.visibleKeys(`interactive-preset-${preset.id}`).length
        ? this.columnOrder.visibleKeys(`interactive-preset-${preset.id}`)
        : (preset.columns || []).filter(
            (key) => !this.columnOrder.hiddenKeys(`interactive-preset-${preset.id}`).includes(key),
          )
      : this.columnOrder.visibleKeys('interactive').length
        ? this.columnOrder.visibleKeys('interactive')
        : this.columnOrder.keys('interactive');
    const catalogRank = new Map(this.dataColumns().map((col, index) => [col.key, index]));
    if (!preferred.length) {
      return unique.sort((a, b) => (catalogRank.get(a) ?? 999) - (catalogRank.get(b) ?? 999));
    }
    const rank = new Map(preferred.map((key, index) => [key, index]));
    return unique.sort((a, b) => {
      const left = rank.has(a) ? rank.get(a)! : 1000 + (catalogRank.get(a) ?? 999);
      const right = rank.has(b) ? rank.get(b)! : 1000 + (catalogRank.get(b) ?? 999);
      return left - right;
    });
  }

  protected toggleColumn(key: string): void {
    this.selectedKeys.update((keys) =>
      this.orderedKeys(keys.includes(key) ? keys.filter((item) => item !== key) : [...keys, key]),
    );
  }

  protected selectGroup(groupId: string, on: boolean): void {
    const keys =
      this.pickerGroups()
        .find((group) => group.id === groupId)
        ?.columns.map((col) => col.key) ?? [];
    this.selectedKeys.update((current) => {
      const rest = current.filter((key) => !keys.includes(key));
      return this.orderedKeys(on ? [...rest, ...keys] : rest);
    });
  }

  protected toggleColumnGroup(groupId: string): void {
    const open = this.openColumnGroups;
    this.openColumnGroups = { ...open, [groupId]: !open[groupId] };
  }

  protected selectAllColumns(on: boolean): void {
    const keys = on ? this.dataColumns().map((col) => col.key) : [];
    this.selectedKeys.set(this.orderedKeys(keys));
  }

  private setSheetBy(key: string): void {
    this.sheetBy.set(key);
    const label = this.sheetByOptions().find((item) => item.key === key)?.label || '';
    this.sheetByLabel.set(label);
  }

  /** Picking a sheet-by column ticks it; it can still be unticked on the Columns step. */
  protected chooseSheetBy(key: string): void {
    this.setSheetBy(key);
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
    this.scrubEmptyTextFilters();
    this.error.set('');
    this.step.set(3);
  }

  protected goToStep(n: number): void {
    const current = this.step();
    if (n < 1 || n > 3 || n === current) {
      return;
    }
    if (n < current) {
      this.error.set('');
      this.step.set(n as WizardStep);
      if (n === 2) {
        this.loadSetup();
      }
    } else if (current === 1) {
      // Same path as "Next": the filters step loads the setup the later steps need.
      this.goToFilters();
    } else {
      this.goToColumns();
    }
  }

  protected goToSheets(): void {
    this.step.set(1);
    this.homeTab.set('new');
  }

  protected goBackToFilters(): void {
    this.error.set('');
    this.step.set(2);
    this.loadSetup();
  }

  protected changeSetup(): void {
    this.step.set(1);
    this.homeTab.set('new');
    this.openFilter = null;
  }

   protected goToSavedReports(): void {
    this.homeTab.set('mine');
  }

  protected buildReport(): void {
    if (!this.selectedKeys().length) {
      this.error.set('Select at least one column for the sheet.');
      return;
    }
    this.scrubEmptyTextFilters();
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
      // Empty means UI "None" and would match zero rows — omit so it does not wipe the report.
      if (values.length) {
        text[key] = values;
      }
    }
    const number: Record<string, SetupRangeRule> = {};
    for (const [key, group] of Object.entries(this.numberRules)) {
      const active = this.activeRangeGroup(group);
      if (active) {
        number[key] = active;
      }
    }
    const date: Record<string, SetupRangeRule> = {};
    for (const [key, group] of Object.entries(this.dateRules)) {
      const active = this.activeRangeGroup(group);
      if (active) {
        date[key] = active;
      }
    }
    const text_match: Record<string, SetupTextRule> = {};
    for (const [key, group] of Object.entries(this.textMatch)) {
      const active = this.activeTextGroup(group);
      if (active) {
        text_match[key] = active;
      }
    }
    const keyword = this.keyword.value.trim()
      ? { ...this.keyword, value: this.keyword.value.trim() }
      : null;
    return { text, number, date, text_match, keyword };
  }

  /** Returns the condition as it should be sent, or null when it would not filter anything. */
  private activeRangeRule(rule: SetupRangeRule): SetupRangeRule | null {
    if (this.isValueless(rule.op)) {
      return { op: rule.op, value: '' };
    }
    const value = this.ruleText(rule.value);
    if (this.isTwoValue(rule.op)) {
      const valueTo = this.ruleText(rule.value_to);
      return value || valueTo ? { op: rule.op, value, value_to: valueTo } : null;
    }
    return value ? { op: rule.op, value } : null;
  }

  private activeTextRule(rule: SetupTextRule): SetupTextRule | null {
    if (this.isValueless(rule.op)) {
      return { op: rule.op, value: '' };
    }
    const value = this.ruleText(rule.value);
    return value ? { op: rule.op, value } : null;
  }

  /** One complete condition is sent flat; several go as {first..., join, conditions}. */
  private packConditions<T extends { op: string; value: string }>(
    join: SetupRuleJoin,
    active: T[],
  ): (T & { join?: SetupRuleJoin; conditions?: T[] }) | null {
    if (!active.length) {
      return null;
    }
    return active.length === 1 ? active[0] : { ...active[0], join, conditions: active };
  }

  private activeRangeGroup(group: RuleGroup<SetupRangeRule>): SetupRangeRule | null {
    const active = group.conditions
      .map((rule) => this.activeRangeRule(rule))
      .filter((rule): rule is SetupRangeRule => !!rule);
    return this.packConditions(group.join, active);
  }

  private activeTextGroup(group: RuleGroup<SetupTextRule>): SetupTextRule | null {
    const active = group.conditions
      .map((rule) => this.activeTextRule(rule))
      .filter((rule): rule is SetupTextRule => !!rule);
    return this.packConditions(group.join, active);
  }

  protected isValueless(op: string | undefined): boolean {
    return VALUELESS_OPS.has(op || '');
  }

  protected isTwoValue(op: string | undefined): boolean {
    return TWO_VALUE_OPS.has(op || '');
  }

  protected clearRegisterView(): void {
    this.registerView.set(null);
    void this.router.navigate([], {
      relativeTo: this.route,
      queryParams: { register_view: null, report_label: null },
      queryParamsHandling: 'merge',
    });
    this.loadSetup();
    if (this.step() === 4) {
      this.loadPreview();
    }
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
        register_view: this.registerView() ?? undefined,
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
          if (res.text_ops?.length) {
            this.textOps.set(res.text_ops);
          }
          this.maxSheets.set(res.max_sheets || 300);
          this.setupLoading.set(false);
          this.restoreListScroll(listScroll);
          if (this.step() === 2 && !res.too_many) {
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

  /** A section the user has not touched opens by itself when it holds an active filter. */
  protected isGroupOpen(group: { id: string; facets: SetupFacet[] }): boolean {
    return this.openGroups[group.id] ?? this.groupHasActiveFilter(group.facets);
  }

  protected toggleGroup(group: { id: string; facets: SetupFacet[] }): void {
    this.openGroups = { ...this.openGroups, [group.id]: !this.isGroupOpen(group) };
  }

  private groupHasActiveFilter(facets: SetupFacet[]): boolean {
    const filters = this.buildSetupFilters();
    return facets.some(
      (facet) =>
        facet.key in (filters.text || {}) ||
        facet.key in (filters.number || {}) ||
        facet.key in (filters.date || {}) ||
        facet.key in (filters.text_match || {}),
    );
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
    const picked =
      mode === 'all'
        ? 'All'
        : mode === 'none'
          ? 'None'
          : `${this.textSelected[facet.key].length} selected`;
    const summary = this.textRuleSummary(this.activeTextGroup(this.textGroup(facet.key)));
    if (!summary) {
      return picked;
    }
    return mode === 'all' ? summary : `${summary} · ${picked}`;
  }

  private textRuleSummary(rule: SetupTextRule | null): string {
    if (!rule) {
      return '';
    }
    const parts = (rule.conditions?.length ? rule.conditions : [rule]).map((item) => {
      const label = this.textOps().find((pair) => pair[0] === item.op)?.[1] || item.op;
      return this.isValueless(item.op) ? label : `${label} “${item.value}”`;
    });
    return parts.join(` ${(rule.join || 'and').toUpperCase()} `);
  }

  private rangeRuleSummary(rule: SetupRangeRule): string {
    const opLabel = (op: string) => this.filterOps().find((pair) => pair[0] === op)?.[1] || op;
    const parts = (rule.conditions?.length ? rule.conditions : [rule]).map((item) => {
      if (this.isValueless(item.op)) {
        return opLabel(item.op);
      }
      if (this.isTwoValue(item.op)) {
        return `${opLabel(item.op)} ${item.value || '…'} and ${item.value_to || '…'}`;
      }
      return `${opLabel(item.op)} ${item.value}`.trim();
    });
    return parts.join(` ${(rule.join || 'and').toUpperCase()} `);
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

  private ruleText(value: string | number | null | undefined): string {
    return value === null || value === undefined ? '' : String(value).trim();
  }

  // ---- Amount / date conditions (several per field) ----

  private rangeStore(facet: SetupFacet): Record<string, RuleGroup<SetupRangeRule>> {
    return facet.type === 'number' ? this.numberRules : this.dateRules;
  }

  protected rangeGroup(facet: SetupFacet): RuleGroup<SetupRangeRule> {
    return (
      this.rangeStore(facet)[facet.key] || { join: 'and', conditions: [{ op: 'gte', value: '' }] }
    );
  }

  /** Apply an edit and refetch only when it changes what is actually filtered. */
  private editRangeGroup(
    facet: SetupFacet,
    mutate: (group: RuleGroup<SetupRangeRule>) => RuleGroup<SetupRangeRule>,
  ): void {
    const current = this.rangeGroup(facet);
    const next = mutate(current);
    this.rangeStore(facet)[facet.key] = next;
    const before = JSON.stringify(this.activeRangeGroup(current));
    const after = JSON.stringify(this.activeRangeGroup(next));
    if (before !== after) {
      this.onSetupFiltersChanged();
    }
  }

  private patchRangeCondition(
    facet: SetupFacet,
    index: number,
    patch: Partial<SetupRangeRule>,
  ): void {
    this.editRangeGroup(facet, (group) => ({
      ...group,
      conditions: group.conditions.map((rule, i) => (i === index ? { ...rule, ...patch } : rule)),
    }));
  }

  protected setRangeOp(facet: SetupFacet, index: number, op: string): void {
    this.patchRangeCondition(facet, index, { op });
  }

  protected setRangeValue(facet: SetupFacet, index: number, value: string | number | null): void {
    this.patchRangeCondition(facet, index, { value: this.ruleText(value) });
  }

  protected setRangeValueTo(facet: SetupFacet, index: number, value: string | number | null): void {
    this.patchRangeCondition(facet, index, { value_to: this.ruleText(value) });
  }

  protected setRangeJoin(facet: SetupFacet, join: SetupRuleJoin): void {
    this.editRangeGroup(facet, (group) => ({ ...group, join }));
  }

  protected addRangeCondition(facet: SetupFacet): void {
    this.editRangeGroup(facet, (group) => {
      if (group.conditions.length >= MAX_CONDITIONS) {
        return group;
      }
      // After a lower bound, suggest an upper bound (and vice versa) — the common range case.
      const last = group.conditions[group.conditions.length - 1]?.op || '';
      const op = last === 'gt' || last === 'gte' ? 'lte' : 'gte';
      return { ...group, conditions: [...group.conditions, { op, value: '' }] };
    });
  }

  protected removeRangeCondition(facet: SetupFacet, index: number): void {
    this.editRangeGroup(facet, (group) => {
      const conditions = group.conditions.filter((_rule, i) => i !== index);
      return { ...group, conditions: conditions.length ? conditions : [{ op: 'gte', value: '' }] };
    });
  }

  // ---- Text rule conditions (several per field) ----

  protected textGroup(key: string): RuleGroup<SetupTextRule> {
    return this.textMatch[key] || { join: 'and', conditions: [{ op: 'contains', value: '' }] };
  }

  private editTextGroup(
    key: string,
    mutate: (group: RuleGroup<SetupTextRule>) => RuleGroup<SetupTextRule>,
  ): void {
    const current = this.textGroup(key);
    const next = mutate(current);
    this.textMatch[key] = next;
    const before = JSON.stringify(this.activeTextGroup(current));
    const after = JSON.stringify(this.activeTextGroup(next));
    if (before !== after) {
      this.onSetupFiltersChanged();
    }
  }

  private patchTextCondition(key: string, index: number, patch: Partial<SetupTextRule>): void {
    this.editTextGroup(key, (group) => ({
      ...group,
      conditions: group.conditions.map((rule, i) => (i === index ? { ...rule, ...patch } : rule)),
    }));
  }

  protected setTextMatchOp(key: string, index: number, op: string): void {
    this.patchTextCondition(key, index, { op });
  }

  protected setTextMatchValue(key: string, index: number, value: string): void {
    this.patchTextCondition(key, index, { value: value ?? '' });
  }

  protected setTextJoin(key: string, join: SetupRuleJoin): void {
    this.editTextGroup(key, (group) => ({ ...group, join }));
  }

  protected addTextCondition(key: string): void {
    this.editTextGroup(key, (group) =>
      group.conditions.length >= MAX_CONDITIONS
        ? group
        : { ...group, conditions: [...group.conditions, { op: 'contains', value: '' }] },
    );
  }

  protected removeTextCondition(key: string, index: number): void {
    this.editTextGroup(key, (group) => {
      const conditions = group.conditions.filter((_rule, i) => i !== index);
      return {
        ...group,
        conditions: conditions.length ? conditions : [{ op: 'contains', value: '' }],
      };
    });
  }

  protected clearTextMatch(key: string): void {
    const had = !!this.activeTextGroup(this.textGroup(key));
    delete this.textMatch[key];
    if (had) {
      this.onSetupFiltersChanged();
    }
  }

  private toRuleGroup<T extends { op: string; value: string; value_to?: string }>(
    rule: T & { join?: SetupRuleJoin; conditions?: T[] },
  ): RuleGroup<T> {
    const source = rule.conditions?.length ? rule.conditions : [rule];
    return {
      join: rule.join === 'or' ? 'or' : 'and',
      conditions: source.map((item) => {
        // Drop nested join/conditions so each row is a plain condition.
        const plain = { ...item } as T & { join?: unknown; conditions?: unknown };
        delete plain.join;
        delete plain.conditions;
        return plain;
      }),
    };
  }

  protected setKeyword(patch: Partial<SetupKeyword>): void {
    const hadValue = !!this.keyword.value.trim();
    this.keyword = { ...this.keyword, ...patch } as Required<SetupKeyword>;
    // Changing scope/mode with an empty box filters nothing — skip the refetch.
    if (hadValue || this.keyword.value.trim()) {
      this.onSetupFiltersChanged();
    }
  }

  protected clearSetupFilters(): void {
    this.resetFilterState();
    this.loadSetup();
  }

  private resetFilterState(): void {
    this.textSelected = {};
    this.numberRules = {};
    this.dateRules = {};
    this.textMatch = {};
    this.keyword = { ...EMPTY_KEYWORD };
    this.openGroups = { search: true };
  }

  protected needsDistrictHint(): boolean {
    return this.sheetBy() === 'block' || this.sheetBy() === 'constituency';
  }

  protected setIncludeDistrictSummary(value: boolean): void {
    this.includeDistrictSummary.set(value);
  }

  private queryPayload(sheet = this.sheet()) {
    const sortKey = this.sort();
    return {
      as_on_date: this.asOnDate,
      sheet_by: this.sheetBy(),
      columns: [...this.selectedKeys()],
      sheet: sheet || undefined,
      filters: this.columnFilters(),
      setup_filters: this.buildSetupFilters(),
      register_view: this.registerView() ?? undefined,
      sort: sortKey || STATUS_PRIORITY_SORT_KEY,
      dir: sortKey && sortKey !== STATUS_PRIORITY_SORT_KEY ? this.dir() : 'asc',
      include_district_summary: this.includeDistrictSummary(),
    };
  }

  private loadPreview(): void {
    this.scrubEmptyTextFilters();
    this.loading.set(true);
    this.sheet.set('');
    this.columnFilters.set({});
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
        if (this.step() === 4) {
          this.step.set(2);
          this.loadSetup();
        }
      },
    });
  }

  protected selectSheet(code: string): void {
    this.sheet.set(code);
    this.columnFilters.set({});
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

  protected setOrderBy(key: string): void {
    const next = (key || STATUS_PRIORITY_SORT_KEY).trim() || STATUS_PRIORITY_SORT_KEY;
    this.sort.set(next);
    if (next === STATUS_PRIORITY_SORT_KEY) {
      this.dir.set('asc');
    }
  }

  protected setOrderDir(dir: string): void {
    if (this.sort() === STATUS_PRIORITY_SORT_KEY) {
      return;
    }
    this.dir.set(dir === 'desc' ? 'desc' : 'asc');
  }

  protected isStatusPrioritySort(): boolean {
    return this.sort() === STATUS_PRIORITY_SORT_KEY;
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
    this.sort.set(STATUS_PRIORITY_SORT_KEY);
    this.dir.set('asc');
  }

  protected download(
    currentSheetOnly = false,
    file: 'xlsx' | 'xlsx_single' | 'pdf' = 'xlsx',
  ): void {
    this.downloadMenuOpen.set(false);
    if (this.busy()) {
      return;
    }
    this.busy.set(true);
    this.error.set('');
    const sheet = currentSheetOnly ? this.sheet() : '';
    const title =
      this.activePreset()?.title || this.registerLabel() || 'Interactive Excel Report';
    this.api.interactiveExport({ ...this.queryPayload(sheet), title, file }).subscribe({
      next: (blob) => {
        const suffix =
          file === 'xlsx_single' ? 'Single-Sheet' : this.sheetByLabel() || 'Interactive';
        const zip = blob.type.includes('zip');
        const pdf = file === 'pdf';
        const district =
          !zip && !pdf && this.exportDistricts().length === 1 ? this.exportDistricts()[0] : '';
        const base = district ? `Interactive-${suffix}-${district}` : `Interactive-${suffix}`;
        const name = zip
          ? excelFilename(`${base}-by-district`, this.asOnDate).replace(/\.xlsx$/i, '.zip')
          : pdf
            ? excelFilename(base, this.asOnDate).replace(/\.xlsx$/i, '.pdf')
            : excelFilename(base, this.asOnDate);
        this.api.saveBlob(blob, name);
        this.busy.set(false);
      },
      error: async (err) => {
        let message = '';
        if (err?.error instanceof Blob) {
          try {
            message = JSON.parse(await err.error.text())?.error || '';
          } catch {
            message = '';
          }
        }
        this.busy.set(false);
        this.error.set(message || 'Download failed.');
      },
    });
  }

  private loadPresets(): void {
    this.api.interactivePresets().subscribe({
      next: (res) => {
        this.presets.set(res.items || []);
        this.isAdmin.set(!!res.is_admin);
        this.tryApplyPendingPreset();
      },
      error: () => this.presets.set([]),
    });
  }

  private tryApplyPendingPreset(): void {
    const id = this.pendingPresetId;
    if (id == null || this.metaLoading()) {
      return;
    }
    const item = this.presets().find((row) => row.id === id);
    if (!item) {
      return;
    }
    this.pendingPresetId = null;
    this.usePreset(item);
    void this.router.navigate([], {
      relativeTo: this.route,
      queryParams: { preset: null },
      queryParamsHandling: 'merge',
      replaceUrl: true,
    });
  }

  protected setHomeTab(tab: HomeTab): void {
    this.homeTab.set(tab);
    this.deletingPresetId = null;
  }

  protected togglePresetGlobal(item: InteractivePreset): void {
    if (this.sharingPresetId() != null) {
      return;
    }
    this.sharingPresetId.set(item.id);
    this.api.shareInteractivePreset(item.id, !item.is_global).subscribe({
      next: (res) => {
        this.presets.update((list) => list.map((row) => (row.id === item.id ? res.item : row)));
        this.sharingPresetId.set(null);
      },
      error: (err) => {
        this.error.set(err?.error?.error || 'Could not change who can see this report.');
        this.sharingPresetId.set(null);
      },
    });
  }

  /** Private copy of a Global report in My Reports; the Global one stays as it is. */
  protected copyPresetToMine(item: InteractivePreset): void {
    if (this.copyingPresetId() != null || item.in_my_reports) {
      return;
    }
    this.copyingPresetId.set(item.id);
    this.error.set('');
    this.api.copyInteractivePreset(item.id).subscribe({
      next: (res) => {
        this.presets.update((list) => [
          res.item,
          ...list.map((row) => (row.id === item.id ? { ...row, in_my_reports: true } : row)),
        ]);
        this.copyingPresetId.set(null);
      },
      error: (err) => {
        this.error.set(err?.error?.error || 'Could not copy this report to My Reports.');
        this.copyingPresetId.set(null);
      },
    });
  }

  protected openCompare(item: InteractivePreset): void {
    this.compareFrom.set(item);
    // Comparing your own report against a global one is the common case — preselect it.
    const firstGlobal = this.presets().find((row) => row.id !== item.id && row.is_global);
    this.compareToId.set(firstGlobal?.id ?? null);
  }

  protected closeCompare(): void {
    this.compareFrom.set(null);
    this.compareToId.set(null);
  }

  protected presetColumns(item: InteractivePreset): ReportColumn[] {
    if (item.column_items?.length) {
      return item.column_items;
    }
    const lookup = new Map(this.dataColumns().map((col) => [col.key, col.label]));
    return (item.columns || []).map((key) => ({ key, label: lookup.get(key) || key }));
  }

  protected presetFilters(item: InteractivePreset): InteractivePresetFilterItem[] {
    if (item.filter_items) {
      return item.filter_items;
    }
    const filters = item.setup_filters;
    if (!filters) {
      return [];
    }
    const lookup = new Map(this.dataColumns().map((col) => [col.key, col.label]));
    const opLabel = (op: string) => this.filterOps().find((pair) => pair[0] === op)?.[1] || op;
    const items: InteractivePresetFilterItem[] = [];
    for (const [key, values] of Object.entries(filters.text || {})) {
      items.push({
        key,
        label: lookup.get(key) || key,
        type: 'text',
        values,
        summary: values.map((value) => this.filterValueLabel(value)).join(', ') || 'None',
      });
    }
    for (const kind of ['number', 'date'] as const) {
      for (const [key, rule] of Object.entries(filters[kind] || {})) {
        items.push({
          key,
          label: lookup.get(key) || key,
          type: kind,
          op: rule.op,
          op_label: opLabel(rule.op),
          value: rule.value,
          value_to: rule.value_to,
          summary: this.rangeRuleSummary(rule),
        });
      }
    }
    for (const [key, rule] of Object.entries(filters.text_match || {})) {
      items.push({
        key,
        label: lookup.get(key) || key,
        type: 'match',
        op: rule.op,
        op_label: this.textOps().find((pair) => pair[0] === rule.op)?.[1] || rule.op,
        value: rule.value,
        summary: this.textRuleSummary(rule),
      });
    }
    if (filters.keyword?.value) {
      items.push({
        key: 'keyword',
        label: 'Keyword search',
        type: 'keyword',
        value: filters.keyword.value,
        summary: `“${filters.keyword.value}”`,
      });
    }
    return items;
  }

  protected filterValueLabel(value: string): string {
    return value ? value : '(Blank)';
  }

  private applySavedFilters(filters?: SetupFilters | null): void {
    const text: Record<string, string[]> = {};
    for (const [key, values] of Object.entries(filters?.text || {})) {
      if (values.length) {
        text[key] = [...values];
      }
    }
    const number: Record<string, RuleGroup<SetupRangeRule>> = {};
    for (const [key, rule] of Object.entries(filters?.number || {})) {
      number[key] = this.toRuleGroup(rule);
    }
    const date: Record<string, RuleGroup<SetupRangeRule>> = {};
    for (const [key, rule] of Object.entries(filters?.date || {})) {
      date[key] = this.toRuleGroup(rule);
    }
    const textMatch: Record<string, RuleGroup<SetupTextRule>> = {};
    for (const [key, rule] of Object.entries(filters?.text_match || {})) {
      textMatch[key] = this.toRuleGroup(rule);
    }
    this.textSelected = text;
    this.numberRules = number;
    this.dateRules = date;
    this.textMatch = textMatch;
    this.openGroups = { search: true };
    this.keyword = { ...EMPTY_KEYWORD, ...(filters?.keyword || {}) } as Required<SetupKeyword>;
  }

  /** Empty text filters mean UI "None" and match zero rows — drop them before preview/save. */
  private scrubEmptyTextFilters(): void {
    for (const key of Object.keys(this.textSelected)) {
      if (!this.textSelected[key]?.length) {
        delete this.textSelected[key];
      }
    }
  }

  protected startNew(): void {
    this.activePreset.set(null);
    this.deletingPresetId = null;
    this.resetFilterState();
    this.setup.set(null);
    this.selectedKeys.set([...this.defaultColumns]);
    // After the default columns are in place, so the sheet-by column starts ticked.
    this.chooseSheetBy(this.defaultSheetBy);
    this.step.set(1);
    this.homeTab.set('new');
    this.error.set('');
    this.groupSearch = '';
  }

  private applyPreset(item: InteractivePreset): void {
    this.deletingPresetId = null;
    this.error.set('');
    const known = new Set(this.dataColumns().map((col) => col.key));
    const columns = (item.columns || []).filter((key) => known.has(key));
    // Keep the saved report's column sequence — do not re-rank by the global catalog.
    this.applySavedFilters(item.setup_filters);
    this.activePreset.set(item);
    const layoutCode = `interactive-preset-${item.id}`;
    const preferred = this.columnOrder.visibleKeys(layoutCode);
    const ordered = (preferred.length ? preferred : columns).filter((key) => known.has(key));
    this.selectedKeys.set(ordered.length ? ordered : [...this.defaultColumns]);
    // Not chooseSheetBy: a sheet-by column the report left unticked stays unticked.
    this.setSheetBy(item.sheet_by);
  }

  protected usePreset(item: InteractivePreset): void {
    this.applyPreset(item);
    this.step.set(4);
    this.loadPreview();
  }

  protected editPreset(item: InteractivePreset): void {
    this.applyPreset(item);
    this.openFilter = null;
    this.groupSearch = '';
    this.step.set(1);
    this.homeTab.set('new');
  }

  protected openSave(): void {
    const current = this.activePreset();
    this.saveTitle = current?.title || '';
    this.saveDesc = current?.description || '';
    // Someone else's global report can only be saved as your own copy.
    this.saveAsNew.set(!current?.can_manage);
    this.saveError = '';
    this.saveOpen.set(true);
  }

  protected closeSave(): void {
    if (this.savingPreset()) {
      return;
    }
    this.saveOpen.set(false);
    this.saveError = '';
  }

  private selectionPayload(): InteractivePresetPayload {
    this.scrubEmptyTextFilters();
    return {
      title: this.saveTitle.trim(),
      description: this.saveDesc.trim(),
      sheet_by: this.sheetBy(),
      columns: [...this.selectedKeys()],
      setup_filters: this.buildSetupFilters(),
    };
  }

  protected savePreset(): void {
    if (!this.saveTitle.trim()) {
      this.saveError = 'Give this saved report a title.';
      return;
    }
    if (!this.selectedKeys().length) {
      this.saveError = 'Select at least one column before saving.';
      return;
    }
    this.savingPreset.set(true);
    this.saveError = '';
    const payload = this.selectionPayload();
    const current = this.activePreset();
    const req =
      current?.can_manage && !this.saveAsNew()
        ? this.api.updateInteractivePreset(current.id, payload)
        : this.api.saveInteractivePreset(payload);
    req.subscribe({
      next: (res) => {
        const item = res.item;
        this.presets.update((list) => [item, ...list.filter((row) => row.id !== item.id)]);
        this.activePreset.set(item);
        this.columnOrder.reload();
        this.savingPreset.set(false);
        this.saveOpen.set(false);
      },
      error: (err) => {
        this.savingPreset.set(false);
        this.saveError = err?.error?.error || 'Could not save this report.';
      },
    });
  }

  protected confirmDeletePreset(item: InteractivePreset, event: Event): void {
    event.stopPropagation();
    if (this.deletingPresetId !== item.id) {
      this.deletingPresetId = item.id;
      return;
    }
    this.api.deleteInteractivePreset(item.id).subscribe({
      next: () => {
        this.presets.update((list) => list.filter((row) => row.id !== item.id));
        if (this.activePreset()?.id === item.id) {
          this.activePreset.set(null);
        }
        this.columnOrder.reload();
        this.deletingPresetId = null;
      },
      error: (err) => {
        this.error.set(err?.error?.error || 'Could not delete this saved report.');
        this.deletingPresetId = null;
      },
    });
  }
}
