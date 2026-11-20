import { AsyncPipe, NgTemplateOutlet } from '@angular/common';
import { Component, HostListener, computed, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Btn } from '../../../../shared/components/btn/btn';
import { ProtectedSrcPipe } from '../../../../shared/components/protected-file/protected-src.pipe';
import { Spinner } from '../../../../shared/components/spinner/spinner';
import {
  PresentationContentSource,
  PresentationCoverLayout,
  PresentationDesignTemplate,
  PresentationInteractivePresetRef,
  PresentationMeta,
  PresentationPhoto,
  PresentationPreset,
  PresentationPreview,
  PresentationSettings,
  PresentationSetup,
  PresentationSlide,
  PresentationSlideLayout,
  PresentationSlideSource,
  PresentationSlideSpec,
  PresentationTemplate,
  PresentationTheme,
  ReportColumn,
  ReportsApiService,
  SetupFacet,
  SetupFacetValue,
  SetupFilters,
  SetupKeyword,
  SetupRangeRule,
  SetupRuleJoin,
  SetupTextRule,
  localIsoDate,
} from '../../reports-services/reports-api.service';
import { PresetTab, presetOwners, presetsForTab } from '../../reports-services/preset-tabs';
import {
  CompareRow,
  ListDiff,
  compareFilters,
  compareLabel,
  compareLists,
} from '../../reports-services/preset-compare';

/** One enabled slide of a saved deck, as shown in the compare dialog. */
interface CompareSlide {
  key: string;
  label: string;
}

/** Side-by-side setup diff of two saved decks (template, title, filters, slides). */
interface DeckCompare {
  a: PresentationPreset;
  b: PresentationPreset;
  rows: CompareRow[];
  slides: ListDiff<CompareSlide>;
}

const DEFAULT_ROW_COUNT = 7;

// Filter step mirrors the Interactive Report (same backend filter engine).
const FILTER_GROUPS = [
  { id: 'search', label: 'Text search' },
  { id: 'details', label: 'Project details' },
  { id: 'amount', label: 'Amounts' },
  { id: 'dates', label: 'Dates' },
  { id: 'other', label: 'Status & other' },
] as const;
// Default table column sections, same ids as the Interactive report's Columns step.
const COLUMN_GROUPS = [
  { id: 'details', label: 'Project details' },
  { id: 'planning', label: 'Planning' },
  { id: 'approvals', label: 'Approvals & revisions' },
  { id: 'tender', label: 'Tender & agreement' },
  { id: 'progress', label: 'Progress' },
  { id: 'bills', label: 'Bills & payments' },
  { id: 'issues', label: 'Project issues' },
] as const;
const VALUELESS_OPS =new Set(['blank', 'not_blank']);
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
const GLANCE_TITLE = 'Project – At a glance';

const DEFAULT_THEME: PresentationTheme = {
  title_color: '#1A365D',
  text_color: '#1A202C',
  accent_color: '#2B6CB0',
  table_header_color: '#1A365D',
  table_header_text_color: '#FFFFFF',
  title_font_size: 28,
  body_font_size: 11,
  cover_title_size: 32,
  as_on_font_size: 16,
};

/** Keep in sync with report_gen/pptx_inauguration.py::INAUGURATION_KEY. */
const INAUGURATION_DESIGN = 'inauguration_photos';

const DEFAULT_SETTINGS: PresentationSettings = {
  title: '',
  subtitle: '',
  design_template: 'bmsicl_review',
  cover_layout: 'centered',
  rows_limit: DEFAULT_ROW_COUNT,
  logo_data_url: '',
  logo_name: '',
  logo_height_in: 1.1,
  slide_count: 0,
  max_projects: 80,
  theme: { ...DEFAULT_THEME },
  default_columns: [],
  slides: [],
};

@Component({
  selector: 'app-reports-presentations',
  imports: [FormsModule, NgTemplateOutlet, Btn, Spinner, ProtectedSrcPipe, AsyncPipe],
  templateUrl: './reports-presentations.component.html',
  styleUrls: [
    '../r1/reports-r1.component.scss',
    '../interactive/reports-interactive.component.scss',
    '../interactive/report-saved-reports.scss',
    '../interactive/report-filter-sections.scss',
    './reports-presentations.component.scss',
  ],
})
export class ReportsPresentationsComponent {
  private readonly api = inject(ReportsApiService);
  private setupTimer: ReturnType<typeof setTimeout> | null = null;
  private setupSeq = 0;
  private previewSeq = 0;
  private slideSeq = 0;

  protected asOnDate = localIsoDate();
  protected saveTitle = '';
  protected saveDescription = '';
  protected openTextKey: string | null = null;
  // Expanded filter sections: Text search starts open, the rest folded.
  // Folding only hides a section, its filter values stay applied.
  protected openGroups: Record<string, boolean> = { search: true };
  // Expanded default-column sections: Project details starts open.
  protected openColumnGroups: Record<string, boolean> = { details: true };
  protected textSearch = '';
  protected textSelected: Record<string, string[]> = {};
  protected numberRules: Record<string, RuleGroup<SetupRangeRule>> = {};
  protected dateRules: Record<string, RuleGroup<SetupRangeRule>> = {};
  protected textMatch: Record<string, RuleGroup<SetupTextRule>> = {};
  protected readonly maxConditions = MAX_CONDITIONS;
  protected keyword: Required<SetupKeyword> = { ...EMPTY_KEYWORD };
  protected deletingPresetId: number | null = null;
  protected settings: PresentationSettings = {
    ...DEFAULT_SETTINGS,
    theme: { ...DEFAULT_THEME },
    slides: [],
  };
  protected expandedSlideId: string | null = null;
  private kpiDrag:
    | { slideId: string; side: 'kpi_left' | 'kpi_right'; index: number }
    | null = null;

  protected readonly step = signal(1);
  protected readonly zoomed = signal(false);
  protected readonly homeTab = signal<PresetTab | 'new'>('new');
  protected readonly isAdmin = signal(false);
  protected readonly ownerFilter = signal<number | null>(null);
  protected readonly sharingPresetId = signal<number | null>(null);
  protected readonly copyingPresetId = signal<number | null>(null);
  protected readonly compareFrom = signal<PresentationPreset | null>(null);
  protected readonly compareToId = signal<number | null>(null);
  protected readonly compareLabel = compareLabel;
  protected readonly metaLoading = signal(true);
  protected readonly setupLoading = signal(false);
  protected readonly previewLoading = signal(false);
  protected readonly busy = signal(false);
  protected readonly saveBusy = signal(false);
  protected readonly saveOpen = signal(false);
  protected readonly saveAsNew = signal(false);
  protected readonly error = signal('');
  protected readonly templates = signal<PresentationTemplate[]>([]);
  protected readonly designTemplates = signal<PresentationDesignTemplate[]>([]);
  protected readonly coverLayouts = signal<PresentationCoverLayout[]>([]);
  protected readonly slideLayouts = signal<PresentationSlideLayout[]>([]);
  protected readonly contentSources = signal<PresentationContentSource[]>([]);
  protected readonly interactivePresets = signal<PresentationInteractivePresetRef[]>([]);
  protected readonly templateKey = signal('custom_deck');
  protected readonly setup = signal<PresentationSetup | null>(null);
  protected readonly preview = signal<PresentationPreview | null>(null);
  protected readonly presets = signal<PresentationPreset[]>([]);
  protected readonly activePreset = signal<PresentationPreset | null>(null);
  protected readonly filterOps = signal<[string, string][]>([]);
  protected readonly textOps = signal<[string, string][]>(DEFAULT_TEXT_OPS);
  protected readonly dataColumns = signal<ReportColumn[]>([]);
  protected readonly glanceColumns = signal<ReportColumn[]>([]);
  protected readonly kpiFields = signal<{ key: string; label: string; kind: string }[]>([]);
  protected readonly defaultLogo = signal<{
    logo_data_url: string;
    logo_name: string;
    logo_set: boolean;
  }>({
    logo_data_url: '',
    logo_name: '',
    logo_set: false,
  });
  /** default = software config logo; custom = browsed file; none = omit logo */
  protected logoMode: 'default' | 'custom' | 'none' = 'default';
  protected readonly maxFlagship = signal(80);
  protected readonly minTableRows = signal(4);
  protected readonly maxTableRows = signal(15);
  protected readonly maxSlides = signal(40);
  protected readonly maxLogoBytes = signal(800_000);
  protected readonly maxPhotosPerSlide = signal(6);
  protected readonly maxSelectedPhotos = signal(60);
  protected readonly minLogoHeight = signal(0.4);
  protected readonly maxLogoHeight = signal(3.5);
  protected readonly presetSearch = signal('');
  protected readonly photoCatalog = signal<PresentationPhoto[]>([]);
  protected readonly photoCatalogCount = signal(0);
  protected readonly photosLoading = signal(false);
  protected photoSearch = '';
  protected photoDateFrom = '';
  protected photoDateTo = '';
  private photoTimer: ReturnType<typeof setTimeout> | null = null;

  protected readonly selectedTemplate = computed(
    () => this.templates().find((item) => item.key === this.templateKey()) || null,
  );
  protected readonly filterGroups = computed(() => {
    const facets = this.setup()?.facets || [];
    return FILTER_GROUPS.map((group) => ({
      ...group,
      facets: facets.filter((facet) => facet.group === group.id),
    })).filter((group) => group.facets.length);
  });
  protected readonly glanceGroups = computed(() => {
    const columns = this.glanceColumns();
    return COLUMN_GROUPS.map((group) => ({
      ...group,
      columns: columns.filter((col) => (col.group || 'details') === group.id),
    })).filter((group) => group.columns.length);
  });
  protected readonly setupSummary = computed(() => {
    const setup = this.setup();
    if (!setup) {
      return '';
    }
    const projects = setup.row_count;
    return `${projects} project${projects === 1 ? '' : 's'} match`;
  });
  protected readonly filterNextBlockedReason = computed(() => {
    if (this.setupLoading()) {
      return this.setup()
        ? 'Updating the project count for these filters…'
        : 'Counting how many projects these filters match…';
    }
    return '';
  });
  protected readonly slides = computed(() => this.preview()?.slides || []);

  protected toggleZoom(): void {
    this.zoomed.update((isZoomed) => !isZoomed);
  }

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
      const hay = [item.title, item.description || '', item.template_name || '']
        .join(' ')
        .toLowerCase();
      return hay.includes(search);
    });
  });
  protected readonly compareOptions = computed(() => {
    const from = this.compareFrom();
    return from ? this.presets().filter((item) => item.id !== from.id) : [];
  });
  protected readonly compareResult = computed<DeckCompare | null>(() => {
    const a = this.compareFrom();
    const b = this.presets().find((item) => item.id === this.compareToId());
    if (!a || !b) {
      return null;
    }
    const titleA = a.deck_title || a.settings?.title || '—';
    const titleB = b.deck_title || b.settings?.title || '—';
    const rows: CompareRow[] = [
      {
        key: 'template',
        label: 'Template',
        a: a.template_name,
        b: b.template_name,
        state: a.template === b.template ? 'same' : 'changed',
      },
      {
        key: 'deck_title',
        label: 'Deck title',
        a: titleA,
        b: titleB,
        state: titleA === titleB ? 'same' : 'changed',
      },
      ...compareFilters(a.filter_items || [], b.filter_items || []),
    ];
    return {
      a,
      b,
      rows,
      slides: compareLists(this.compareSlides(a), this.compareSlides(b), (slide) => slide.key),
    };
  });

  protected readonly filterBlockedReason = (): string => {
    const count = this.setup()?.row_count;
    const limit = this.maxFlagship();
    // The server caps Max projects, so a higher typed value must not hide the block until preview.
    const max = Math.min(this.settings.max_projects || limit, limit);
    if (this.isInauguration()) {
      if (typeof count !== 'number' || count <= max) {
        return '';
      }
      const advice =
        max < limit ? 'Raise Max projects or narrow the filters.' : 'Narrow the filters.';
      return `The inauguration deck would need a slide for each of ${count} projects but Max projects is ${max}. ${advice}`;
    }
    const hasKpiStack = (this.settings.slides || []).some(
      (slide) =>
        slide.enabled !== false &&
        (slide.layout === 'kpi_stack' || slide.layout === 'kpi_photo'),
    );
    if (hasKpiStack && typeof count === 'number' && count > max) {
      const advice =
        max < limit
          ? 'Raise Max projects, disable the KPI slide, or narrow the filters.'
          : 'Disable the KPI slide or narrow the filters.';
      return `KPI cards would create ${count} slides but Max projects is ${max}. ${advice}`;
    }
    return '';
  };

  protected readonly settingsBlockedReason = (): string => {
    if (!(this.settings.title || '').trim()) {
      return 'Enter a cover title.';
    }
    if (this.isInauguration()) {
      // This design builds its own slides, so the slide list's checks do not apply.
      return this.filterBlockedReason();
    }
    const enabled = (this.settings.slides || []).filter((slide) => slide.enabled !== false);
    if (!enabled.length) {
      return 'Enable at least one slide.';
    }
    for (const slide of enabled) {
      const slots = this.layoutSlots(slide.layout);
      if (slots > 0) {
        for (let i = 0; i < slots; i++) {
          const source = slide.sources?.[i];
          if (!source) {
            return `Slide “${slide.title || 'Untitled'}” needs a content source.`;
          }
          if (source.type === 'interactive_preset' && !source.preset_id) {
            return `Slide “${slide.title || 'Untitled'}” needs a saved Interactive report.`;
          }
        }
      }
      if (slide.layout === 'kpi_stack' || slide.layout === 'kpi_photo') {
        const left = slide.kpi_left || [];
        const right = slide.kpi_right || [];
        if (!left.length && !right.length) {
          return `Slide “${slide.title || 'Untitled'}” needs at least one KPI field.`;
        }
      }
      if (
        slide.layout === 'progress_images' &&
        (slide.photo_mode || 'selected') === 'selected' &&
        !(slide.photo_ids || []).length
      ) {
        return `Slide “${slide.title || 'Untitled'}” needs at least one progress photo, or switch to “From filtered projects”.`;
      }
    }
    return this.filterBlockedReason();
  };

  constructor() {
    this.api.presentationsMeta().subscribe({
      next: (meta) => this.applyMeta(meta),
      error: () => {
        this.error.set('Could not load presentation options.');
        this.metaLoading.set(false);
      },
    });
    this.loadPresets();
  }

  private applyMeta(meta: PresentationMeta): void {
    this.templates.set(meta.templates || []);
    this.designTemplates.set(meta.design_templates || []);
    this.coverLayouts.set(meta.cover_layouts || []);
    this.slideLayouts.set(meta.slide_layouts || []);
    this.contentSources.set(meta.content_sources || []);
    this.interactivePresets.set(meta.interactive_presets || []);
    const template = meta.defaults?.template || meta.templates?.[0]?.key || 'custom_deck';
    this.templateKey.set(template);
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
    this.dataColumns.set(meta.columns || []);
    this.glanceColumns.set(meta.glance_columns || []);
    this.kpiFields.set(meta.kpi_fields || []);
    this.maxFlagship.set(meta.limits?.max_flagship_projects || 80);
    this.minTableRows.set(meta.limits?.min_table_rows || 7);
    this.maxTableRows.set(meta.limits?.max_table_rows || 15);
    this.maxSlides.set(meta.limits?.max_slides || 40);
    this.maxLogoBytes.set(meta.limits?.max_logo_bytes || 800_000);
    this.maxPhotosPerSlide.set(meta.limits?.max_photos_per_slide || 6);
    this.maxSelectedPhotos.set(meta.limits?.max_selected_photos || 60);
    this.minLogoHeight.set(meta.limits?.min_logo_height_in || 0.4);
    this.maxLogoHeight.set(meta.limits?.max_logo_height_in || 3.5);
    this.defaultLogo.set({
      logo_data_url: meta.default_logo?.logo_data_url || '',
      logo_name: meta.default_logo?.logo_name || '',
      logo_set: !!meta.default_logo?.logo_set,
    });
    this.settings = this.mergeSettings(meta.defaults?.settings || {}, template);
    this.syncLogoModeFromSettings();
    this.metaLoading.set(false);
  }

  private syncLogoModeFromSettings(): void {
    const def = this.defaultLogo();
    if (!this.settings.logo_data_url) {
      this.logoMode = 'none';
      return;
    }
    if (def.logo_set && this.settings.logo_data_url === def.logo_data_url) {
      this.logoMode = 'default';
      return;
    }
    this.logoMode = 'custom';
  }

  private applyDefaultLogo(): void {
    const def = this.defaultLogo();
    if (!def.logo_set || !def.logo_data_url) {
      this.settings.logo_data_url = '';
      this.settings.logo_name = '';
      this.logoMode = 'none';
      return;
    }
    this.settings.logo_data_url = def.logo_data_url;
    this.settings.logo_name = def.logo_name || 'Default logo';
    this.logoMode = 'default';
  }

  private mergeTheme(...parts: Array<PresentationTheme | null | undefined>): PresentationTheme {
    return { ...DEFAULT_THEME, ...parts.reduce((acc, part) => ({ ...acc, ...(part || {}) }), {}) };
  }

  private mergeSettings(
    raw: Partial<PresentationSettings> | null | undefined,
    template: string,
  ): PresentationSettings {
    const defaults = this.starterSettings(template);
    const incoming: Partial<PresentationSettings> = raw || {};
    // A deck saved with a design that is no longer offered opens in the default design and its
    // colours, as the server does.
    const removed =
      !!incoming.design_template &&
      this.designTemplates().length > 0 &&
      !this.designByKey(incoming.design_template);
    const designKey =
      (removed ? '' : incoming.design_template) ||
      defaults.design_template ||
      DEFAULT_SETTINGS.design_template;
    const design = this.designTemplates().find((item) => item.key === designKey);
    const theme = this.mergeTheme(design?.theme, defaults.theme, removed ? undefined : incoming.theme);
    let slides = (incoming.slides || []).map((slide) => this.normalizeSlide(slide));
    if (!slides.length) {
      slides = (defaults.slides || []).map((slide) => this.normalizeSlide(slide));
    }
    const slideCount =
      incoming.slide_count && incoming.slide_count > 0 ? incoming.slide_count : slides.length;
    slides = this.resizeSlides(slides, slideCount);
    return {
      ...defaults,
      ...incoming,
      design_template: designKey,
      cover_layout: incoming.cover_layout || defaults.cover_layout || 'centered',
      theme,
      default_columns:
        incoming.default_columns?.length || incoming.glance_columns?.length
          ? [...(incoming.default_columns || incoming.glance_columns || [])]
          : [...(defaults.default_columns || [])],
      slides,
      slide_count: slides.length,
      logo_data_url: incoming.logo_data_url || '',
      logo_name: incoming.logo_name || '',
    };
  }

  private starterSettings(template: string): PresentationSettings {
    const design = this.designTemplates()[0];
    const defaults = this.designDefaults(design);
    const slides = this.starterSlides(template, defaults.columns, defaults.left, defaults.right);
    return {
      ...DEFAULT_SETTINGS,
      design_template: design?.key || DEFAULT_SETTINGS.design_template,
      theme: this.mergeTheme(design?.theme),
      logo_height_in: defaults.logo,
      default_columns: [...defaults.columns],
      slides,
      slide_count: slides.length,
      max_projects: this.maxFlagship(),
      rows_limit: defaults.rows,
    };
  }

  private starterSlides(
    template: string,
    defaultCols: string[],
    kpiLeft: string[],
    kpiRight: string[],
  ): PresentationSlideSpec[] {
    const cover = this.normalizeSlide({ id: 'cover', layout: 'cover', title: 'Cover' });
    const thanks = this.normalizeSlide({ id: 'thanks', layout: 'thank_you', title: 'Thank You' });
    if (template === 'scheme_abstract') {
      return [
        cover,
        this.normalizeSlide({
          id: 'summary',
          layout: 'full_table',
          title: GLANCE_TITLE,
          sources: [{ type: 'scheme_abstract', label: 'Scheme abstract', columns: defaultCols }],
        }),
        thanks,
      ];
    }
    return [
      cover,
      this.normalizeSlide({
        id: 'glance',
        layout: 'full_table',
        title: GLANCE_TITLE,
        sources: [{ type: 'live_filters', label: 'Filtered projects', columns: defaultCols }],
      }),
      this.normalizeSlide({
        id: 'kpi',
        layout: 'kpi_photo',
        title: 'Project details',
        sources: [{ type: 'live_filters', label: 'Filtered projects' }],
        kpi_left: kpiLeft,
        kpi_right: kpiRight,
      }),
      thanks,
    ];
  }

  private newSlideId(): string {
    this.slideSeq += 1;
    return `slide-${Date.now()}-${this.slideSeq}`;
  }

  protected layoutSlots(layout: string | null | undefined): number {
    if (
      !layout ||
      layout === 'cover' ||
      layout === 'thank_you' ||
      layout === 'section' ||
      layout === 'progress_images'
    ) {
      return 0;
    }
    return this.slideLayouts().find((item) => item.key === layout)?.slots ?? 1;
  }

  private blankSource(): PresentationSlideSource {
    return { type: 'live_filters', preset_id: null, columns: [], label: '' };
  }

  private normalizeSlide(
    raw: Partial<PresentationSlideSpec> | null | undefined,
  ): PresentationSlideSpec {
    const data: Partial<PresentationSlideSpec> = raw || {};
    data.rows_limit = this.settings.rows_limit;
    let layout = data.layout || 'full_table';
    const allowed = new Set([...this.slideLayouts().map((item) => item.key), 'cover', 'thank_you']);
    if (allowed.size && !allowed.has(layout)) {
      layout = 'full_table';
    }
    const slots = this.layoutSlots(layout);
    let sources: PresentationSlideSource[] = [...(data.sources || [])].map((src) => ({
      type: src.type || 'live_filters',
      preset_id: src.preset_id ?? null,
      columns: [...(src.columns || [])],
      label: src.label || '',
    }));
    while (sources.length < slots) {
      sources.push(this.blankSource());
    }
    sources = slots ? sources.slice(0, slots) : [];
    const photoIds = [...(data.photo_ids || [])]
      .map((id) => Number(id))
      .filter((id) => Number.isFinite(id) && id > 0)
      .slice(0, this.maxSelectedPhotos());
    return {
      id: data.id || this.newSlideId(),
      enabled: data.enabled !== false,
      title: data.title || 'Slide',
      layout,
      rows_limit: data.rows_limit || DEFAULT_ROW_COUNT,
      sources,
      kpi_left: [...(data.kpi_left || [])],
      kpi_right: [...(data.kpi_right || [])],
      photo_mode: data.photo_mode === 'from_filters' ? 'from_filters' : 'selected',
      photo_ids: photoIds,
      photos_per_slide: Math.max(
        1,
        Math.min(Number(data.photos_per_slide) || 4, this.maxPhotosPerSlide()),
      ),
      max_photos: Math.max(1, Math.min(Number(data.max_photos) || 24, this.maxSelectedPhotos())),
      photo_filters: {
        q: data.photo_filters?.q || '',
        date_from: data.photo_filters?.date_from || '',
        date_to: data.photo_filters?.date_to || '',
      },
      link_label: (data.link_label || '').trim().slice(0, 80),
      link_slide_id: data.link_slide_id || '',
      logo_data_url: data.logo_data_url || '',
      logo_name: data.logo_name || '',
    };
  }

  private resizeSlides(slides: PresentationSlideSpec[], count: number): PresentationSlideSpec[] {
    const target = Math.max(1, Math.min(count || slides.length, this.maxSlides()));
    const next = slides.map((slide) => this.normalizeSlide(slide));
    while (next.length < target) {
      next.push(
        this.normalizeSlide({
          layout: 'full_table',
          title: `Report ${next.length}`,
          sources: [this.blankSource()],
        }),
      );
    }
    return next.slice(0, target);
  }

  @HostListener('document:click')
  protected closeFilterPanel(): void {
    this.openTextKey = null;
  }

  @HostListener('document:keydown.escape')
  protected onEscape(): void {
    if (this.saveOpen()) {
      this.closeSave();
      return;
    }
    if (this.zoomed()) {
      this.zoomed.set(false);
      return;
    }
    this.openTextKey = null;
    this.deletingPresetId = null;
  }

  protected setHomeTab(tab: PresetTab | 'new'): void {
    this.homeTab.set(tab);
    this.deletingPresetId = null;
  }

  protected openCompare(item: PresentationPreset): void {
    this.compareFrom.set(item);
    const firstGlobal = this.presets().find((row) => row.id !== item.id && row.is_global);
    this.compareToId.set(firstGlobal?.id ?? null);
  }

  protected closeCompare(): void {
    this.compareFrom.set(null);
    this.compareToId.set(null);
  }

  /** Enabled slides only; matched across decks by layout + title (slide ids differ per deck). */
  private compareSlides(item: PresentationPreset): CompareSlide[] {
    return (item.settings?.slides || [])
      .filter((slide) => slide.enabled !== false)
      .map((slide) => {
        const layout = this.layoutLabel(slide.layout);
        return {
          key: `${slide.layout}:${(slide.title || '').trim().toLowerCase()}`,
          label: slide.title ? `${slide.title} · ${layout}` : layout,
        };
      });
  }

  protected togglePresetGlobal(item: PresentationPreset): void {
    if (this.sharingPresetId() != null) {
      return;
    }
    this.sharingPresetId.set(item.id);
    this.api.sharePresentationPreset(item.id, !item.is_global).subscribe({
      next: (res) => {
        this.presets.update((list) => list.map((row) => (row.id === item.id ? res.item : row)));
        this.sharingPresetId.set(null);
      },
      error: (err) => {
        this.error.set(err?.error?.error || 'Could not change who can see this presentation.');
        this.sharingPresetId.set(null);
      },
    });
  }

  /** Private copy of a Global presentation in My Reports; the Global one stays as it is. */
  protected copyPresetToMine(item: PresentationPreset): void {
    if (this.copyingPresetId() != null || item.in_my_reports) {
      return;
    }
    this.copyingPresetId.set(item.id);
    this.error.set('');
    this.api.copyPresentationPreset(item.id).subscribe({
      next: (res) => {
        this.presets.update((list) => [
          res.item,
          ...list.map((row) => (row.id === item.id ? { ...row, in_my_reports: true } : row)),
        ]);
        this.copyingPresetId.set(null);
      },
      error: (err) => {
        this.error.set(err?.error?.error || 'Could not copy this presentation to My Reports.');
        this.copyingPresetId.set(null);
      },
    });
  }

  protected startNew(): void {
    this.activePreset.set(null);
    this.homeTab.set('new');
    this.step.set(1);
    this.cancelPreview();
  }

  /** Clear the preview and make any in-flight preview response a no-op. */
  private cancelPreview(): void {
    this.previewSeq++;
    this.previewLoading.set(false);
    this.preview.set(null);
  }

  protected selectTemplate(key: string): void {
    this.templateKey.set(key);
    const keepTitle = this.settings.title;
    const keepSubtitle = this.settings.subtitle;
    const keepLogo = {
      logo_data_url: this.settings.logo_data_url,
      logo_name: this.settings.logo_name,
    };
    this.settings = this.mergeSettings(
      {
        ...this.starterSettings(key),
        title: keepTitle,
        subtitle: keepSubtitle,
        ...keepLogo,
        design_template: this.settings.design_template,
        cover_layout: this.settings.cover_layout,
        theme: this.mergeTheme(this.settings.theme),
      },
      key,
    );
    // The starter slides carry the first design's defaults, whichever design stays selected.
    this.applyDesignDefaults(
      this.designTemplates()[0],
      this.designByKey(this.settings.design_template),
    );
  }

  protected goToFilters(): void {
    this.error.set('');
    this.step.set(2);
    this.loadSetup();
  }

  protected goToTemplate(): void {
    this.step.set(1);
    this.homeTab.set('new');
    this.cancelPreview();
  }

  protected goToSettings(): void {
    this.error.set('');
    this.ensureSlidesSynced();
    this.step.set(3);
  }

  protected goToFiltersFromLater(): void {
    this.step.set(2);
    this.ensureSetupLoaded();
  }

  protected goToSettingsFromPreview(): void {
    this.zoomed.set(false);
    this.step.set(3);
    this.ensureSetupLoaded();
  }

  /** Step labels follow the Back and Next buttons. Step 4 only opens by building the preview. */
  protected goToStep(n: number): void {
    const current = this.step();
    if (n < 1 || n > 3 || n === current) {
      return;
    }
    if (n < current) {
      this.error.set('');
      this.zoomed.set(false);
      if (n === 1) {
        this.goToTemplate();
      } else if (n === 2) {
        this.goToFiltersFromLater();
      } else {
        this.goToSettingsFromPreview();
      }
    } else if (current === 1) {
      // Same path as "Next": the filters step loads the setup the later steps need.
      this.goToFilters();
    } else if (!this.setupLoading()) {
      this.goToSettings();
    }
  }

  /** "Use" skips the filter-count request; fetch it once the user goes back into the wizard. */
  private ensureSetupLoaded(): void {
    if (!this.setup() && !this.setupLoading()) {
      this.loadSetup();
    }
  }

  protected onAsOnChange(): void {
    if (this.step() === 2) {
      this.loadSetup();
    }
    if (this.step() === 4) {
      this.buildPreview();
    }
  }

  private ensureSlidesSynced(): void {
    const slides = (this.settings.slides || []).map((slide) => this.normalizeSlide(slide));
    const count = this.settings.slide_count || slides.length;
    this.settings.slides = this.resizeSlides(slides, count);
    this.settings.slide_count = this.settings.slides.length;
  }

  protected selectDesignTemplate(key: string): void {
    const previous = this.designByKey(this.settings.design_template);
    const design = this.designByKey(key);
    this.settings.design_template = key;
    this.settings.theme = this.mergeTheme(design?.theme);
    this.applyDesignDefaults(previous, design);
  }

  /** Both designs always have a logo on the cover: the BMSICL one when none is chosen. */
  protected hasBuiltInLogo(): boolean {
    return (
      this.settings.design_template === DEFAULT_SETTINGS.design_template || this.isInauguration()
    );
  }

  /** The inauguration design builds its own deck: cover, then a photo slide per project. */
  protected isInauguration(): boolean {
    return this.settings.design_template === INAUGURATION_DESIGN;
  }

  /** Lowest Max rows per page the chosen design allows. */
  protected minRows(): number {
    return this.designByKey(this.settings.design_template)?.min_rows || this.minTableRows();
  }

  private designByKey(key?: string): PresentationDesignTemplate | undefined {
    return this.designTemplates().find((item) => item.key === key);
  }

  private designDefaults(design?: PresentationDesignTemplate) {
    const fields = this.kpiFields().map((item) => item.key);
    const columns = this.glanceColumns().map((col) => col.key);
    return {
      rows: design?.rows_limit ?? DEFAULT_ROW_COUNT,
      logo: design?.logo_height_in ?? DEFAULT_SETTINGS.logo_height_in,
      columns: design?.default_columns ?? columns.slice(0, 9),
      left: design?.kpi_left ?? fields.slice(0, 6),
      right: design?.kpi_right ?? fields.slice(6, 14),
    };
  }

  /** Move whatever is still on the old design's defaults to the new one's; user choices stay. */
  private applyDesignDefaults(
    previous?: PresentationDesignTemplate,
    design?: PresentationDesignTemplate,
  ): void {
    const before = this.designDefaults(previous);
    const after = this.designDefaults(design);
    const same = (a: string[] = [], b: string[] = []) =>
      a.length === b.length && a.every((value, index) => value === b[index]);
    const rows = this.settings.rows_limit ?? before.rows;
    this.settings.rows_limit = rows === before.rows ? after.rows : Math.max(rows, this.minRows());
    if (this.settings.logo_height_in === before.logo) {
      this.settings.logo_height_in = after.logo;
    }
    if (same(this.settings.default_columns, before.columns)) {
      this.settings.default_columns = [...after.columns];
    }
    for (const slide of this.settings.slides || []) {
      if (same(slide.kpi_left, before.left) && same(slide.kpi_right, before.right)) {
        slide.kpi_left = [...after.left];
        slide.kpi_right = [...after.right];
      }
      for (const source of slide.sources || []) {
        if (source.type === 'live_filters' && same(source.columns, before.columns)) {
          source.columns = [...after.columns];
        }
      }
    }
  }

  /** Bound from the template for theme color/size controls. */
  protected get deckTheme(): PresentationTheme {
    if (!this.settings.theme) {
      this.settings.theme = this.mergeTheme();
    }
    return this.settings.theme;
  }

  protected onSlideCountChange(value: number | string): void {
    const count = Math.max(1, Math.min(Number(value) || 1, this.maxSlides()));
    this.settings.slide_count = count;
    this.settings.slides = this.resizeSlides(this.settings.slides || [], count);
  }

  protected toggleSlideExpanded(id: string): void {
    this.expandedSlideId = this.expandedSlideId === id ? null : id;
    if (this.expandedSlideId) {
      const slide = (this.settings.slides || []).find((item) => item.id === id);
      if (slide?.layout === 'progress_images' || slide?.layout === 'kpi_photo') {
        this.photoSearch = slide.photo_filters?.q || '';
        this.photoDateFrom = slide.photo_filters?.date_from || '';
        this.photoDateTo = slide.photo_filters?.date_to || '';
        this.loadPhotoCatalog(slide);
      }
    }
  }

  protected setSlideLayout(slide: PresentationSlideSpec, layout: string): void {
    slide.layout = layout;
    const normalized = this.normalizeSlide(slide);
    slide.sources = normalized.sources;
    slide.layout = normalized.layout;
    slide.photo_mode = normalized.photo_mode;
    slide.photo_ids = normalized.photo_ids;
    slide.photos_per_slide = normalized.photos_per_slide;
    slide.max_photos = normalized.max_photos;
    slide.photo_filters = normalized.photo_filters;
    if (
      (layout === 'kpi_stack' || layout === 'kpi_photo') &&
      !(slide.kpi_left || []).length &&
      !(slide.kpi_right || []).length
    ) {
      const defaults = this.designDefaults(this.designByKey(this.settings.design_template));
      slide.kpi_left = [...defaults.left];
      slide.kpi_right = [...defaults.right];
    }
    if (layout === 'progress_images' || layout === 'kpi_photo') {
      this.loadPhotoCatalog(slide);
    }
  }

  protected setPhotoMode(slide: PresentationSlideSpec, mode: string): void {
    slide.photo_mode = mode === 'from_filters' ? 'from_filters' : 'selected';
    if (slide.photo_mode === 'from_filters') {
      this.syncPhotoFilters(slide);
    }
  }

  protected syncPhotoFilters(slide: PresentationSlideSpec): void {
    slide.photo_filters = {
      q: this.photoSearch.trim(),
      date_from: this.photoDateFrom,
      date_to: this.photoDateTo,
    };
  }

  protected onPhotoFiltersChanged(slide: PresentationSlideSpec): void {
    this.syncPhotoFilters(slide);
    if (this.photoTimer) {
      clearTimeout(this.photoTimer);
    }
    this.photoTimer = setTimeout(() => this.loadPhotoCatalog(slide), 280);
  }

  protected loadPhotoCatalog(slide?: PresentationSlideSpec): void {
    const target =
      slide ||
      (this.settings.slides || []).find((item) => item.id === this.expandedSlideId) ||
      null;
    if (target) {
      this.syncPhotoFilters(target);
    }
    this.photosLoading.set(true);
    this.api
      .presentationsPhotos({
        as_on_date: this.asOnDate,
        setup_filters: this.buildSetupFilters(),
        photo_filters: target?.photo_filters || {
          q: this.photoSearch.trim(),
          date_from: this.photoDateFrom,
          date_to: this.photoDateTo,
        },
        limit: 200,
      })
      .subscribe({
        next: (res) => {
          this.photoCatalog.set(res.items || []);
          this.photoCatalogCount.set(res.count || 0);
          this.photosLoading.set(false);
        },
        error: (err) => {
          this.photosLoading.set(false);
          this.error.set(err?.error?.error || 'Could not load progress photos.');
        },
      });
  }

  protected isPhotoSelected(slide: PresentationSlideSpec, photoId: number): boolean {
    return (slide.photo_ids || []).includes(photoId);
  }

  protected togglePhoto(slide: PresentationSlideSpec, photoId: number): void {
    const current = [...(slide.photo_ids || [])];
    if (current.includes(photoId)) {
      slide.photo_ids = current.filter((id) => id !== photoId);
      return;
    }
    if (slide.layout === 'kpi_photo') {
      const chosen = this.photoCatalog().find((item) => item.id === photoId);
      const kept = current.filter((id) => {
        const other = this.photoCatalog().find((item) => item.id === id);
        return !(chosen && other && other.project_id === chosen.project_id);
      });
      slide.photo_ids = [...kept, photoId];
      return;
    }
    if (current.length >= this.maxSelectedPhotos()) {
      this.error.set(`You can select at most ${this.maxSelectedPhotos()} photos.`);
      return;
    }
    slide.photo_ids = [...current, photoId];
  }

  protected selectVisiblePhotos(slide: PresentationSlideSpec): void {
    const ids = this.photoCatalog().map((item) => item.id);
    const merged = [...(slide.photo_ids || [])];
    for (const id of ids) {
      if (!merged.includes(id)) {
        merged.push(id);
      }
      if (merged.length >= this.maxSelectedPhotos()) {
        break;
      }
    }
    slide.photo_ids = merged;
  }

  protected clearSelectedPhotos(slide: PresentationSlideSpec): void {
    slide.photo_ids = [];
  }

  protected setSourceType(source: PresentationSlideSource, type: string): void {
    source.type = type;
    if (type !== 'interactive_preset') {
      source.preset_id = null;
    }
  }

  protected setSourcePreset(source: PresentationSlideSource, presetId: string | number): void {
    const id = Number(presetId);
    source.preset_id = Number.isFinite(id) && id > 0 ? id : null;
    const preset = this.interactivePresets().find((item) => item.id === source.preset_id);
    if (preset && !source.label) {
      source.label = preset.title;
    }
  }

  protected isDefaultColumnSelected(key: string): boolean {
    return (this.settings.default_columns || []).includes(key);
  }

  protected toggleDefaultColumn(key: string): void {
    const current = [...(this.settings.default_columns || [])];
    this.settings.default_columns = current.includes(key)
      ? current.filter((item) => item !== key)
      : [...current, key];
  }

  protected isSourceColumnSelected(source: PresentationSlideSource, key: string): boolean {
    const cols = source.columns?.length ? source.columns : this.settings.default_columns || [];
    return cols.includes(key);
  }

  protected toggleSourceColumn(source: PresentationSlideSource, key: string): void {
    const base = source.columns?.length
      ? [...source.columns]
      : [...(this.settings.default_columns || [])];
    source.columns = base.includes(key) ? base.filter((item) => item !== key) : [...base, key];
  }

  protected isKpiSelected(
    slide: PresentationSlideSpec,
    side: 'kpi_left' | 'kpi_right',
    key: string,
  ): boolean {
    return (slide[side] || []).includes(key);
  }

  protected toggleKpi(
    slide: PresentationSlideSpec,
    side: 'kpi_left' | 'kpi_right',
    key: string,
  ): void {
    const current = [...(slide[side] || [])];
    slide[side] = current.includes(key)
      ? current.filter((item) => item !== key)
      : [...current, key];
  }

  /**
   * Selected indicators are shown first, in the exact order used by the PPT.
   * Unselected indicators remain available below them for quick inclusion.
   */
  protected orderedKpiFields(
    slide: PresentationSlideSpec,
    side: 'kpi_left' | 'kpi_right',
  ): { key: string; label: string; kind: string }[] {
    const fields = this.kpiFields();
    const lookup = new Map(fields.map((field) => [field.key, field]));
    const selected = (slide[side] || [])
      .map((key) => lookup.get(key))
      .filter((field): field is { key: string; label: string; kind: string } => !!field);
    const selectedKeys = new Set(selected.map((field) => field.key));
    return [...selected, ...fields.filter((field) => !selectedKeys.has(field.key))];
  }

  protected kpiPosition(
    slide: PresentationSlideSpec,
    side: 'kpi_left' | 'kpi_right',
    key: string,
  ): number | null {
    const index = (slide[side] || []).indexOf(key);
    return index < 0 ? null : index + 1;
  }

  protected moveKpi(
    slide: PresentationSlideSpec,
    side: 'kpi_left' | 'kpi_right',
    key: string,
    delta: number,
  ): void {
    const fields = [...(slide[side] || [])];
    const index = fields.indexOf(key);
    const target = index + delta;
    if (index < 0 || target < 0 || target >= fields.length) {
      return;
    }
    [fields[index], fields[target]] = [fields[target], fields[index]];
    slide[side] = fields;
  }

  protected onKpiDragStart(
    slide: PresentationSlideSpec,
    side: 'kpi_left' | 'kpi_right',
    key: string,
    event: DragEvent,
  ): void {
    const index = (slide[side] || []).indexOf(key);
    if (index < 0) {
      event.preventDefault();
      return;
    }
    this.kpiDrag = { slideId: slide.id, side, index };
    event.dataTransfer?.setData('text/plain', key);
    if (event.dataTransfer) {
      event.dataTransfer.effectAllowed = 'move';
    }
  }

  protected onKpiDragOver(
    slide: PresentationSlideSpec,
    side: 'kpi_left' | 'kpi_right',
    key: string,
    event: DragEvent,
  ): void {
    const target = (slide[side] || []).indexOf(key);
    if (!this.kpiDrag || this.kpiDrag.slideId !== slide.id || this.kpiDrag.side !== side || target < 0) {
      return;
    }
    event.preventDefault();
    if (event.dataTransfer) {
      event.dataTransfer.dropEffect = 'move';
    }
  }

  protected onKpiDrop(
    slide: PresentationSlideSpec,
    side: 'kpi_left' | 'kpi_right',
    key: string,
    event: DragEvent,
  ): void {
    event.preventDefault();
    const dragged = this.kpiDrag;
    this.kpiDrag = null;
    const target = (slide[side] || []).indexOf(key);
    if (!dragged || dragged.slideId !== slide.id || dragged.side !== side || target < 0 || dragged.index === target) {
      return;
    }
    const fields = [...(slide[side] || [])];
    const [moved] = fields.splice(dragged.index, 1);
    fields.splice(target, 0, moved);
    slide[side] = fields;
  }

  protected onKpiDragEnd(): void {
    this.kpiDrag = null;
  }

  protected moveSlide(index: number, delta: number): void {
    const slides = this.settings.slides || [];
    const target = index + delta;
    if (target < 0 || target >= slides.length) {
      return;
    }
    const copy = [...slides];
    const [item] = copy.splice(index, 1);
    copy.splice(target, 0, item);
    this.settings.slides = copy;
  }

  protected removeSlide(index: number): void {
    const slides = [...(this.settings.slides || [])];
    if (slides.length <= 1) {
      return;
    }
    slides.splice(index, 1);
    this.settings.slides = slides;
    this.settings.slide_count = slides.length;
  }

  protected addSlide(): void {
    if ((this.settings.slides || []).length >= this.maxSlides()) {
      return;
    }
    const slides = [...(this.settings.slides || [])];
    const slide = this.normalizeSlide({
      layout: 'full_table',
      title: `Report ${slides.length}`,
      sources: [this.blankSource()],
    });
    slides.push(slide);
    this.settings.slides = slides;
    this.settings.slide_count = slides.length;
    this.expandedSlideId = slide.id;
  }

  protected linkTargets(slide: PresentationSlideSpec): { id: string; number: number; title: string }[] {
    return (this.settings.slides || [])
      .map((item, index) => ({ item, index }))
      .filter(({ item }) => item.id !== slide.id)
      .map(({ item, index }) => ({
        id: item.id,
        number: index + 1,
        title: item.title || 'Untitled',
      }));
  }

  protected onThankLogoSelected(slide: PresentationSlideSpec, event: Event): void {
    const input = event.target as HTMLInputElement;
    const file = input.files?.[0];
    if (!file) {
      return;
    }
    if (file.size > this.maxLogoBytes()) {
      this.error.set('Logo must be 800 KB or smaller.');
      input.value = '';
      return;
    }
    const reader = new FileReader();
    reader.onload = () => {
      const result = String(reader.result || '');
      if (!result.startsWith('data:image/')) {
        this.error.set('Choose a PNG, JPG, GIF, or WebP logo.');
        return;
      }
      slide.logo_data_url = result;
      slide.logo_name = file.name;
      this.error.set('');
    };
    reader.readAsDataURL(file);
  }

  protected clearThankLogo(slide: PresentationSlideSpec): void {
    slide.logo_data_url = '';
    slide.logo_name = '';
  }

  protected coverLogo(slide: PresentationSlide): string {
    return slide.logo_data_url || this.settings.logo_data_url || '';
  }

  protected scrollToPreview(index: number | null | undefined): void {
    if (index == null || index < 0) {
      return;
    }
    document.getElementById(`preview-slide-${index}`)?.scrollIntoView({
      behavior: 'smooth',
      block: 'start',
    });
  }

  protected layoutLabel(key: string | null | undefined): string {
    if (!key) {
      return 'Slide';
    }
    if (key === 'cover') {
      return 'Cover';
    }
    if (key === 'thank_you') {
      return 'Thank you';
    }
    return this.slideLayouts().find((item) => item.key === key)?.name || key;
  }

  protected kpiPairs(
    value: PresentationSlide['left'] | PresentationSlide['right'],
  ): [string, string][] {
    if (!value || !Array.isArray(value)) {
      return [];
    }
    return value as [string, string][];
  }

  protected tablePanel(
    value: PresentationSlide['left'] | PresentationSlide['right'],
  ): { label?: string; headers?: string[]; rows?: string[][] } | null {
    if (!value || Array.isArray(value)) {
      return null;
    }
    return value;
  }

  /** Column share (%) from the measured PowerPoint widths; null lets the browser decide. */
  protected columnPercent(slide: PresentationSlide, index: number): number | null {
    const widths = slide.col_widths || [];
    const total = widths.reduce((sum, width) => sum + width, 0);
    return total > 0 && widths[index] ? (widths[index] / total) * 100 : null;
  }

  protected isIdentifierCell(slide: PresentationSlide, row: number, col: number): boolean {
    return (slide.identifier_cells || []).some(([r, c]) => r === row && c === col);
  }

  private queryPayload() {
    this.ensureSlidesSynced();
    return {
      as_on_date: this.asOnDate,
      template: this.templateKey(),
      title: this.settings.title || '',
      setup_filters: this.buildSetupFilters(),
      settings: { ...this.settings },
      preset_id: this.activePreset()?.id,
    };
  }

  private buildSetupFilters(): SetupFilters {
    const text: Record<string, string[]> = {};
    for (const [key, values] of Object.entries(this.textSelected)) {
      text[key] = values;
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

  private loadSetup(): void {
    const seq = ++this.setupSeq;
    this.setupLoading.set(true);
    this.api
      .presentationsSetup({
        as_on_date: this.asOnDate,
        setup_filters: this.buildSetupFilters(),
      })
      .subscribe({
        next: (res) => {
          if (seq !== this.setupSeq) {
            return;
          }
          this.setup.set(res);
          if (res.ops?.length) {
            this.filterOps.set(res.ops);
          }
          if (res.text_ops?.length) {
            this.textOps.set(res.text_ops);
          }
          this.setupLoading.set(false);
          this.error.set('');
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

  protected toggleColumnGroup(groupId: string): void {
    const open = this.openColumnGroups;
    this.openColumnGroups = { ...open, [groupId]: !open[groupId] };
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
    this.textSelected = {};
    this.numberRules = {};
    this.dateRules = {};
    this.textMatch = {};
    this.keyword = { ...EMPTY_KEYWORD };
    this.openTextKey = null;
    this.textSearch = '';
    this.loadSetup();
  }

  protected onLogoSelected(event: Event): void {
    const input = event.target as HTMLInputElement;
    const file = input.files?.[0];
    if (!file) {
      return;
    }
    if (file.size > this.maxLogoBytes()) {
      this.error.set('Logo must be 800 KB or smaller.');
      input.value = '';
      return;
    }
    const reader = new FileReader();
    reader.onload = () => {
      const result = String(reader.result || '');
      if (!result.startsWith('data:image/')) {
        this.error.set('Choose a PNG, JPG, GIF, or WebP logo.');
        return;
      }
      this.settings.logo_data_url = result;
      this.settings.logo_name = file.name;
      this.logoMode = 'custom';
      this.error.set('');
    };
    reader.readAsDataURL(file);
  }

  protected clearLogo(): void {
    this.settings.logo_data_url = '';
    this.settings.logo_name = '';
    this.logoMode = 'none';
  }

  protected useDefaultLogo(): void {
    this.applyDefaultLogo();
    this.error.set('');
  }

  protected buildPreview(): void {
    if (this.settingsBlockedReason()) {
      this.error.set(this.settingsBlockedReason());
      return;
    }
    this.previewLoading.set(true);
    this.error.set('');
    const seq = ++this.previewSeq;
    this.api.presentationsPreview(this.queryPayload()).subscribe({
      next: (res) => {
        if (seq !== this.previewSeq) {
          return;
        }
        this.preview.set(res);
        this.step.set(4);
        this.previewLoading.set(false);
        if (res.too_many) {
          this.error.set(res.message || 'Too many projects for this template.');
        }
      },
      error: (err) => {
        if (seq !== this.previewSeq) {
          return;
        }
        this.error.set(err?.error?.error || 'Could not build presentation preview.');
        this.previewLoading.set(false);
        if (!this.preview()) {
          this.step.set(3);
          this.ensureSetupLoaded();
        }
      },
    });
  }

  /** Blocks-only export: one slide per block of the filtered projects (no full deck needed). */
  protected downloadBlocks(): void {
    this.download('blocks');
  }

  protected download(mode?: 'blocks'): void {
    const preview = this.preview();
    if (!preview || (!mode && preview.too_many)) {
      return;
    }
    this.busy.set(true);
    this.error.set('');
    const payload = mode ? { ...this.queryPayload(), export_mode: mode } : this.queryPayload();
    this.api.presentationsExport(payload).subscribe({
      next: (blob) => {
        const url = URL.createObjectURL(blob);
        const link = document.createElement('a');
        link.href = url;
        link.download = `${preview.title || 'presentation'}${mode ? ' - Blocks' : ''}.pptx`;
        link.click();
        URL.revokeObjectURL(url);
        this.busy.set(false);
      },
      error: async (err) => {
        let message = 'Could not download PowerPoint.';
        try {
          const text = await err?.error?.text?.();
          if (text) {
            const parsed = JSON.parse(text);
            message = parsed.error || message;
          }
        } catch {
          /* keep default */
        }
        this.error.set(message);
        this.busy.set(false);
      },
    });
  }

  protected openSave(): void {
    const active = this.activePreset();
    this.saveTitle = active?.title || this.settings.title || this.selectedTemplate()?.name || '';
    this.saveDescription = active?.description || '';
    // Someone else's global deck can only be saved as your own copy.
    this.saveAsNew.set(!active?.can_manage);
    this.saveOpen.set(true);
  }

  protected closeSave(): void {
    this.saveOpen.set(false);
  }

  protected savePreset(): void {
    const title = this.saveTitle.trim();
    if (!title) {
      this.error.set('Give this saved presentation a title.');
      return;
    }
    this.saveBusy.set(true);
    this.ensureSlidesSynced();
    const payload = {
      title,
      description: this.saveDescription.trim(),
      template: this.templateKey(),
      deck_title: this.settings.title || '',
      setup_filters: this.buildSetupFilters(),
      settings: {
        ...this.settings,
        logo_data_url: '',
        slides: (this.settings.slides || []).map((slide) => ({
          ...slide,
          logo_data_url: '',
          logo_name: '',
        })),
      },
    };
    const active = this.activePreset();
    const req =
      active?.can_manage && !this.saveAsNew()
        ? this.api.updatePresentationPreset(active.id, payload)
        : this.api.savePresentationPreset(payload);
    req.subscribe({
      next: (res) => {
        this.activePreset.set(res.item);
        this.presets.update((list) => [res.item, ...list.filter((row) => row.id !== res.item.id)]);
        this.saveBusy.set(false);
        this.saveOpen.set(false);
      },
      error: (err) => {
        this.error.set(err?.error?.error || 'Could not save presentation.');
        this.saveBusy.set(false);
      },
    });
  }

  private loadPresets(): void {
    this.api.presentationPresets().subscribe({
      next: (res) => {
        this.presets.set(res.items || []);
        this.isAdmin.set(!!res.is_admin);
      },
      error: () => this.presets.set([]),
    });
  }

  private applyPreset(item: PresentationPreset): void {
    // Drop responses/timers still in flight for the previously open deck.
    this.setupSeq++;
    if (this.setupTimer) {
      clearTimeout(this.setupTimer);
      this.setupTimer = null;
    }
    this.setupLoading.set(false);
    this.cancelPreview();
    this.deletingPresetId = null;
    this.error.set('');
    this.setup.set(null);
    this.zoomed.set(false);
    this.expandedSlideId = null;
    this.activePreset.set(item);
    this.templateKey.set(item.template);
    this.settings = this.mergeSettings(
      {
        ...(item.settings || {}),
        title: item.settings?.title || item.deck_title || item.title,
        logo_data_url: '',
        logo_name: '',
      },
      item.template,
    );
    this.applyDefaultLogo();
    this.applySavedFilters(item.setup_filters);
    this.openTextKey = null;
    this.textSearch = '';
  }

  /** Open a saved deck straight on its slide preview. */
  protected usePreset(item: PresentationPreset): void {
    this.applyPreset(item);
    this.homeTab.set('new');
    // Filter counts are not needed for the preview; they load when the user opens a wizard step.
    const blocked = this.settingsBlockedReason();
    if (blocked) {
      // Saved deck is incomplete (e.g. a deleted Interactive report) — let the user fix it.
      this.step.set(3);
      this.error.set(blocked);
      this.ensureSetupLoaded();
      return;
    }
    this.step.set(4);
    this.buildPreview();
  }

  /** Open a saved deck in the wizard from the start, so every part can be changed. */
  protected editPreset(item: PresentationPreset): void {
    this.applyPreset(item);
    this.homeTab.set('new');
    this.step.set(1);
  }

  private applySavedFilters(filters?: SetupFilters | null): void {
    this.textSelected = {};
    this.numberRules = {};
    this.dateRules = {};
    this.textMatch = {};
    this.openGroups = { search: true };
    for (const [key, values] of Object.entries(filters?.text || {})) {
      this.textSelected[key] = [...values];
    }
    for (const [key, rule] of Object.entries(filters?.number || {})) {
      this.numberRules[key] = this.toRuleGroup(rule);
    }
    for (const [key, rule] of Object.entries(filters?.date || {})) {
      this.dateRules[key] = this.toRuleGroup(rule);
    }
    for (const [key, rule] of Object.entries(filters?.text_match || {})) {
      this.textMatch[key] = this.toRuleGroup(rule);
    }
    this.keyword = { ...EMPTY_KEYWORD, ...(filters?.keyword || {}) } as Required<SetupKeyword>;
  }

  protected confirmDeletePreset(item: PresentationPreset, event: Event): void {
    event.stopPropagation();
    if (this.deletingPresetId !== item.id) {
      this.deletingPresetId = item.id;
      return;
    }
    this.api.deletePresentationPreset(item.id).subscribe({
      next: () => {
        this.presets.update((list) => list.filter((row) => row.id !== item.id));
        if (this.activePreset()?.id === item.id) {
          this.activePreset.set(null);
        }
        this.deletingPresetId = null;
      },
      error: (err) => {
        this.error.set(err?.error?.error || 'Could not remove saved presentation.');
        this.deletingPresetId = null;
      },
    });
  }

  protected slideTrack(slide: PresentationSlide, index: number): string {
    return `${slide.type}-${index}-${slide.title || ''}`;
  }
}
