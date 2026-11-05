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
