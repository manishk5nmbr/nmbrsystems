import { TestBed } from '@angular/core/testing';
import { NEVER, of } from 'rxjs';
import { ReportsPresentationsComponent } from './reports-presentations.component';
import { ReportsApiService } from '../../reports-services/reports-api.service';

function setup() {
  const api = {
    presentationsMeta: () => NEVER,
    presentationPresets: () => NEVER,
    presentationsSetup: () => of({}),
  };
  TestBed.configureTestingModule({
    imports: [ReportsPresentationsComponent],
    providers: [{ provide: ReportsApiService, useValue: api }],
  });
  const cmp = TestBed.createComponent(ReportsPresentationsComponent).componentInstance as any;
  cmp.ensureSlidesSynced = () => {};
  return cmp;
}

describe('ReportsPresentationsComponent step labels', () => {
  it('goes back to the settings from the preview and closes the zoom', () => {
    const cmp = setup();
    cmp.step.set(4);
    cmp.zoomed.set(true);
    cmp.goToStep(3);
    expect(cmp.step()).toBe(3);
    expect(cmp.zoomed()).toBe(false);
  });

  it('goes back to the filters and keeps the preview', () => {
    const cmp = setup();
    cmp.preview.set({ slides: [] });
    cmp.step.set(4);
    cmp.goToStep(2);
    expect(cmp.step()).toBe(2);
    expect(cmp.preview()).not.toBeNull();
  });

  it('goes back to the template and clears the preview', () => {
    const cmp = setup();
    cmp.preview.set({ slides: [] });
    cmp.step.set(4);
    cmp.goToStep(1);
    expect(cmp.step()).toBe(1);
    expect(cmp.preview()).toBeNull();
  });

  it('stops on the filters when going forward from the template', () => {
    const cmp = setup();
    cmp.goToStep(3);
    expect(cmp.step()).toBe(2);
  });

  it('waits for the filter count before going forward to the settings', () => {
    const cmp = setup();
    cmp.step.set(2);
    cmp.setupLoading.set(true);
    cmp.goToStep(3);
    expect(cmp.step()).toBe(2);
    cmp.setupLoading.set(false);
    cmp.goToStep(3);
    expect(cmp.step()).toBe(3);
  });

  it('never opens the preview from a step label', () => {
    const cmp = setup();
    cmp.step.set(3);
    cmp.goToStep(4);
    expect(cmp.step()).toBe(3);
  });
});

describe('ReportsPresentationsComponent inauguration design', () => {
  const designs = [
    { key: 'bmsicl_review', name: 'BMSICL review', theme: { table_header_color: '#4472C4' } },
    { key: 'inauguration_photos', name: 'Inauguration photos', theme: { table_header_color: '#D9D9D9' } },
  ];
  const presetSlide = {
    id: 's',
    title: 'Report',
    layout: 'full_table',
    enabled: true,
    sources: [{ type: 'interactive_preset', preset_id: null }],
  };

  function inauguration() {
    const cmp = setup();
    cmp.designTemplates.set(designs);
    cmp.settings.design_template = 'inauguration_photos';
    cmp.settings.title = 'Photographs of Projects to be Inaugurated on 21-11-2026';
    return cmp;
  }

  it('warns when the filters match more projects than Max projects', () => {
    const cmp = inauguration();
    cmp.settings.max_projects = 80;
    cmp.setup.set({ row_count: 81, facets: [], ops: [] });
    expect(cmp.settingsBlockedReason()).toContain('a slide for each of 81 projects');
    cmp.setup.set({ row_count: 80, facets: [], ops: [] });
    expect(cmp.settingsBlockedReason()).toBe('');
  });

  it('does not check the slide list, which it does not use', () => {
    const cmp = inauguration();
    cmp.settings.slides = [presetSlide];
    expect(cmp.settingsBlockedReason()).toBe('');
    cmp.settings.design_template = 'bmsicl_review';
    expect(cmp.settingsBlockedReason()).toContain('needs a saved Interactive report');
  });

  it('still needs the cover title', () => {
    const cmp = inauguration();
    cmp.settings.title = ' ';
    expect(cmp.settingsBlockedReason()).toBe('Enter a cover title.');
  });

  it('keeps the BMSICL logo on its cover', () => {
    expect(inauguration().hasBuiltInLogo()).toBe(true);
  });

  it('opens a deck saved with a removed design in the review design and colours', () => {
    const cmp = setup();
    cmp.designTemplates.set(designs);
    const merged = cmp.mergeSettings(
      { design_template: 'classic_navy', theme: { table_header_color: '#1A365D' } },
      'custom_deck',
    );
    expect(merged.design_template).toBe('bmsicl_review');
    expect(merged.theme.table_header_color).toBe('#4472C4');
    const kept = cmp.mergeSettings({ design_template: 'inauguration_photos' }, 'custom_deck');
    expect(kept.design_template).toBe('inauguration_photos');
  });
});
