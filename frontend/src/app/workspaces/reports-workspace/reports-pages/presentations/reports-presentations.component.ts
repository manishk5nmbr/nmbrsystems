import { AsyncPipe } from '@angular/common';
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
  localIsoDate,
} from '../../reports-services/reports-api.service';

const COLUMN_GROUPS = [
  { id: 'details', label: 'Project details' },
  { id: 'amount', label: 'Amounts & progress' },
  { id: 'dates', label: 'Dates' },
  { id: 'other', label: 'Other' },
] as const;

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

const DEFAULT_SETTINGS: PresentationSettings = {
  title: '',
  subtitle: '',
  design_template: 'classic_navy',
  cover_layout: 'centered',
  logo_data_url: '',
  logo_name: '',
  logo_height_in: 1.1,
  slide_count: 0,
  max_projects: 40,
  theme: { ...DEFAULT_THEME },
  default_columns: [],
  slides: [],
};

@Component({
  selector: 'app-reports-presentations',
  imports: [FormsModule, Btn, Spinner, ProtectedSrcPipe, AsyncPipe],
  templateUrl: './reports-presentations.component.html',
  styleUrls: [
    '../r1/reports-r1.component.scss',
    '../interactive/reports-interactive.component.scss',
    './reports-presentations.component.scss',
  ],
})
export class ReportsPresentationsComponent {
  private readonly api = inject(ReportsApiService);
  private setupTimer: ReturnType<typeof setTimeout> | null = null;
  private setupSeq = 0;
  private slideSeq = 0;

  protected asOnDate = localIsoDate();
  protected saveTitle = '';
  protected saveDescription = '';
  protected openTextKey: string | null = null;
  protected textSearch = '';
  protected textSelected: Record<string, string[]> = {};
  protected numberRules: Record<string, { op: string; value: string }> = {};
  protected dateRules: Record<string, { op: string; value: string }> = {};
  protected deletingPresetId: number | null = null;
  protected settings: PresentationSettings = {
    ...DEFAULT_SETTINGS,
    theme: { ...DEFAULT_THEME },
    slides: [],
  };
  protected expandedSlideId: string | null = null;

  protected readonly step = signal(1);
  protected readonly zoomed = signal(false);
  protected readonly homeTab = signal<'saved' | 'new'>('new');
  protected readonly metaLoading = signal(true);
  protected readonly setupLoading = signal(false);
  protected readonly previewLoading = signal(false);
  protected readonly busy = signal(false);
  protected readonly saveBusy = signal(false);
  protected readonly saveOpen = signal(false);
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
    return COLUMN_GROUPS.map((group) => ({
      ...group,
      facets: facets.filter((facet) => facet.group === group.id),
    })).filter((group) => group.facets.length);
  });
  protected readonly setupSummary = computed(() => {
    const setup = this.setup();
    if (!setup) {
      return '';
    }
    const projects = setup.row_count;
    return `${projects} project${projects === 1 ? '' : 's'} match`;
  });
  protected readonly slides = computed(() => this.preview()?.slides || []);

  protected toggleZoom(): void {
    this.zoomed.update((isZoomed) => !isZoomed);
  }

  protected readonly visiblePresets = computed(() => {
    const search = this.presetSearch().trim().toLowerCase();
    const items = this.presets();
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
  protected readonly filterBlockedReason = (): string => {
    const count = this.setup()?.row_count;
    const max = this.settings.max_projects || this.maxFlagship();
    const hasKpiStack = (this.settings.slides || []).some(
      (slide) =>
        slide.enabled !== false &&
        (slide.layout === 'kpi_stack' || slide.layout === 'kpi_photo'),
    );
    if (hasKpiStack && typeof count === 'number' && count > max) {
      return (
        `KPI cards would create ${count} slides but Max projects is ${max}. ` +
        `Raise Max projects, disable the KPI slide, or narrow the filters.`
      );
    }
    return '';
  };

  protected readonly settingsBlockedReason = (): string => {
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
    this.glanceColumns.set(meta.glance_columns || []);
    this.kpiFields.set(meta.kpi_fields || []);
    this.maxFlagship.set(meta.limits?.max_flagship_projects || 80);
    this.minTableRows.set(meta.limits?.min_table_rows || 4);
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
    const designKey = incoming.design_template || defaults.design_template || 'classic_navy';
    const design = this.designTemplates().find((item) => item.key === designKey);
    const theme = this.mergeTheme(design?.theme, defaults.theme, incoming.theme);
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
    const theme = this.mergeTheme(design?.theme);
    const defaultCols = this.glanceColumns().length
      ? this.glanceColumns()
          .slice(0, 9)
          .map((col) => col.key)
      : [];
    const kpiLeft = this.kpiFields()
      .slice(0, 6)
      .map((item) => item.key);
    const kpiRight = this.kpiFields()
      .slice(6, 14)
      .map((item) => item.key);
    const slides = this.starterSlides(template, defaultCols, kpiLeft, kpiRight);
    return {
      ...DEFAULT_SETTINGS,
      design_template: design?.key || 'classic_navy',
      theme,
      default_columns: defaultCols,
      slides,
      slide_count: slides.length,
      max_projects: 40,
    };
  }

  private starterSlides(
    template: string,
    defaultCols: string[],
    kpiLeft: string[],
    kpiRight: string[],
  ): PresentationSlideSpec[] {
    if (template === 'scheme_abstract') {
      return [
        this.normalizeSlide({ id: 'cover', layout: 'cover', title: 'Cover' }),
        this.normalizeSlide({
          id: 'summary',
          layout: 'full_table',
          title: 'Project — At a glance',
          sources: [{ type: 'scheme_abstract', label: 'Scheme abstract', columns: defaultCols }],
        }),
        this.normalizeSlide({ id: 'thanks', layout: 'thank_you', title: 'Thank You' }),
      ];
    }
    if (template === 'flagship_review') {
      return [
        this.normalizeSlide({ id: 'cover', layout: 'cover', title: 'Cover' }),
        this.normalizeSlide({
          id: 'glance',
          layout: 'full_table',
          title: 'Project — At a glance',
          sources: [{ type: 'live_filters', label: 'Filtered projects', columns: defaultCols }],
        }),
        this.normalizeSlide({
          id: 'kpi',
          layout: 'kpi_stack',
          title: 'Project details',
          sources: [{ type: 'live_filters', label: 'Filtered projects' }],
          kpi_left: kpiLeft,
          kpi_right: kpiRight,
        }),
        this.normalizeSlide({ id: 'thanks', layout: 'thank_you', title: 'Thank You' }),
      ];
    }
    return [
      this.normalizeSlide({ id: 'cover', layout: 'cover', title: 'Cover' }),
      this.normalizeSlide({
        id: 'report-1',
        layout: 'full_table',
        title: 'Report 1',
        sources: [{ type: 'live_filters', label: 'Filtered projects', columns: defaultCols }],
      }),
      this.normalizeSlide({ id: 'thanks', layout: 'thank_you', title: 'Thank You' }),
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
      rows_limit: data.rows_limit || 8,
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

  protected setHomeTab(tab: 'saved' | 'new'): void {
    this.homeTab.set(tab);
    this.deletingPresetId = null;
  }

  protected startNew(): void {
    this.activePreset.set(null);
    this.homeTab.set('new');
    this.step.set(1);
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
  }

  protected goToFilters(): void {
    this.error.set('');
    this.step.set(2);
    this.loadSetup();
  }

  protected goToTemplate(): void {
    this.step.set(1);
    this.homeTab.set('new');
    this.preview.set(null);
  }

  protected goToSettings(): void {
    this.error.set('');
    this.ensureSlidesSynced();
    this.step.set(3);
  }

  protected goToFiltersFromLater(): void {
    this.step.set(2);
  }

  protected goToSettingsFromPreview(): void {
    this.zoomed.set(false);
    this.step.set(3);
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
    this.settings.design_template = key;
    const design = this.designTemplates().find((item) => item.key === key);
    this.settings.theme = this.mergeTheme(design?.theme);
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
      const fields = this.kpiFields();
      slide.kpi_left = fields.slice(0, 6).map((item) => item.key);
      slide.kpi_right = fields.slice(6, 14).map((item) => item.key);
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

  private queryPayload() {
    this.ensureSlidesSynced();
    return {
      as_on_date: this.asOnDate,
      template: this.templateKey(),
      title: this.settings.title || '',
      setup_filters: this.buildSetupFilters(),
      settings: { ...this.settings },
    };
  }

  private buildSetupFilters(): SetupFilters {
    const text: Record<string, string[]> = {};
    for (const [key, values] of Object.entries(this.textSelected)) {
      text[key] = values;
    }
    const number: Record<string, { op: string; value: string }> = {};
    for (const [key, rule] of Object.entries(this.numberRules)) {
      const value = this.ruleText(rule.value);
      if (value) {
        number[key] = { op: rule.op, value };
      }
    }
    const date: Record<string, { op: string; value: string }> = {};
    for (const [key, rule] of Object.entries(this.dateRules)) {
      const value = this.ruleText(rule.value);
      if (value) {
        date[key] = { op: rule.op, value };
      }
    }
    return { text, number, date };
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

  private ruleText(value: string | number | null | undefined): string {
    return value === null || value === undefined ? '' : String(value).trim();
  }

  protected setNumberOp(key: string, op: string): void {
    const current = this.numberRule(key);
    this.numberRules[key] = { ...current, op };
    this.onSetupFiltersChanged();
  }

  protected setNumberValue(key: string, value: string): void {
    const current = this.numberRule(key);
    this.numberRules[key] = { op: current.op, value: this.ruleText(value) };
    this.onSetupFiltersChanged();
  }

  protected setDateOp(key: string, op: string): void {
    const current = this.dateRule(key);
    this.dateRules[key] = { ...current, op };
    this.onSetupFiltersChanged();
  }

  protected setDateValue(key: string, value: string): void {
    const current = this.dateRule(key);
    this.dateRules[key] = { op: current.op, value: this.ruleText(value) };
    this.onSetupFiltersChanged();
  }

  protected clearSetupFilters(): void {
    this.textSelected = {};
    this.numberRules = {};
    this.dateRules = {};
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
    this.api.presentationsPreview(this.queryPayload()).subscribe({
      next: (res) => {
        this.preview.set(res);
        this.step.set(4);
        this.previewLoading.set(false);
        if (res.too_many) {
          this.error.set(res.message || 'Too many projects for this template.');
        }
      },
      error: (err) => {
        this.error.set(err?.error?.error || 'Could not build presentation preview.');
        this.previewLoading.set(false);
      },
    });
  }

  protected download(): void {
    const preview = this.preview();
    if (!preview || preview.too_many) {
      return;
    }
    this.busy.set(true);
    this.api.presentationsExport(this.queryPayload()).subscribe({
      next: (blob) => {
        const url = URL.createObjectURL(blob);
        const link = document.createElement('a');
        link.href = url;
        link.download = `${preview.title || 'presentation'}.pptx`;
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
    const req = active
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
      next: (res) => this.presets.set(res.items || []),
      error: () => this.presets.set([]),
    });
  }

  protected loadPreset(item: PresentationPreset): void {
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
    this.homeTab.set('new');
    this.step.set(2);
    this.loadSetup();
  }

  private applySavedFilters(filters?: SetupFilters | null): void {
    this.textSelected = {};
    this.numberRules = {};
    this.dateRules = {};
    for (const [key, values] of Object.entries(filters?.text || {})) {
      this.textSelected[key] = [...values];
    }
    for (const [key, rule] of Object.entries(filters?.number || {})) {
      this.numberRules[key] = { ...rule };
    }
    for (const [key, rule] of Object.entries(filters?.date || {})) {
      this.dateRules[key] = { ...rule };
    }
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
