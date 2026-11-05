import { signal } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { ActivatedRoute, Router, convertToParamMap } from '@angular/router';
import { of } from 'rxjs';
import { ReportsInteractiveComponent } from './reports-interactive.component';
import { ReportsApiService } from '../../reports-services/reports-api.service';
import { DistrictScopeService } from '../../reports-services/district-scope.service';
import { ReportsColumnOrderService } from '../../reports-services/reports-column-order.service';

const META = {
  sheet_by: [
    { key: '', label: 'One sheet (no grouping)' },
    { key: 'district', label: 'District Name' },
    { key: 'facility_type', label: 'Facility Type' },
  ],
  columns: [
    { key: 'district', label: 'District Name' },
    { key: 'facility_type', label: 'Facility Type' },
    { key: 'project_name', label: 'Project Name' },
  ],
  defaults: {
    sheet_by: 'district',
    columns: ['district', 'project_name'],
    order_by: '',
    order_dir: 'asc',
  },
  filter_ops: { number: [], date: [], text: [] },
  max_sheets: 300,
};

// Saved with its sheet-by column unticked, so it does not list that column.
const PRESET = {
  id: 7,
  title: 'By facility',
  description: '',
  sheet_by: 'facility_type',
  sheet_by_label: 'Facility Type',
  columns: ['project_name'],
  column_count: 1,
  setup_filters: { text: {}, number: {}, date: {}, text_match: {}, keyword: null },
  can_manage: true,
};

function setup(meta = META, url: Record<string, string> = {}) {
  const api = {
    interactiveMeta: () => of(meta),
    interactivePresets: () => of({ items: [PRESET], is_admin: false }),
    interactiveSetup: () => of({ sheet_count: 1, row_count: 1, too_many: false, facets: [] }),
    interactivePreview: () =>
      of({
        how: '',
        significance: '',
        sheet_by_label: '',
        sheets: [],
        rows: [],
        columns: [],
        districts: [],
      }),
  };
  TestBed.configureTestingModule({
    imports: [ReportsInteractiveComponent],
    providers: [
      { provide: ReportsApiService, useValue: api },
      { provide: DistrictScopeService, useValue: { revision: signal(0) } },
      {
        provide: ReportsColumnOrderService,
        useValue: { visibleKeys: () => [], hiddenKeys: () => [], keys: () => [], reload: () => {} },
      },
      { provide: ActivatedRoute, useValue: { queryParamMap: of(convertToParamMap(url)) } },
      { provide: Router, useValue: { navigate: () => Promise.resolve(true) } },
    ],
  });
  const fixture = TestBed.createComponent(ReportsInteractiveComponent);
  const cmp = fixture.componentInstance as any;
  fixture.detectChanges();
  const checkbox = (label: string) => {
    fixture.detectChanges();
    const card = [...fixture.nativeElement.querySelectorAll('label.check-card')].find(
      (el: Element) => el.textContent!.includes(label),
    ) as HTMLElement;
    return card.querySelector('input') as HTMLInputElement;
  };
  return { cmp, checkbox };
}

describe('ReportsInteractiveComponent opened from a Projects list', () => {
  it('sends the list with the report until the user asks for all projects', () => {
    const { cmp } = setup(META, {
      register_view: '{"status_key":"completed"}',
      report_label: 'Completed',
    });
    expect(cmp.registerLabel()).toBe('Completed');
    expect(cmp.queryPayload().register_view).toEqual({ status_key: 'completed' });
    cmp.clearRegisterView();
    expect(cmp.queryPayload().register_view).toBeUndefined();
  });

  it('ignores a broken link', () => {
    const { cmp } = setup(META, { register_view: 'not json' });
    expect(cmp.registerView()).toBeNull();
  });
});

describe('ReportsInteractiveComponent sheet-by column on the Columns step', () => {
  it('ticks the default sheet-by column without locking it, and Clear removes it', () => {
    const { cmp, checkbox } = setup();
    cmp.step.set(3);
    expect(checkbox('District Name').disabled).toBe(false);
    expect(checkbox('District Name').checked).toBe(true);
    cmp.selectAllColumns(false);
    expect(cmp.selectedKeys()).toEqual([]);
  });

  it('lets the sheet-by column be unticked and stay unticked going back and forward', () => {
    const { cmp, checkbox } = setup();
    cmp.step.set(3);
    checkbox('District Name').click();
    expect(cmp.selectedKeys()).not.toContain('district');
    cmp.goToStep(2);
    cmp.goToStep(3);
    expect(checkbox('District Name').disabled).toBe(false);
    expect(checkbox('District Name').checked).toBe(false);
  });

  it('ticks a newly chosen sheet-by column without locking it', () => {
    const { cmp, checkbox } = setup();
    cmp.chooseSheetBy('facility_type');
    cmp.step.set(3);
    expect(checkbox('Facility Type').disabled).toBe(false);
    expect(checkbox('Facility Type').checked).toBe(true);
  });

  it('opens a saved report with Use as saved, its sheet-by column unlocked', () => {
    const { cmp, checkbox } = setup();
    cmp.usePreset(PRESET);
    cmp.goToStep(3);
    expect(cmp.sheetByLabel()).toBe('Facility Type');
    expect(checkbox('Facility Type').disabled).toBe(false);
    expect(checkbox('Facility Type').checked).toBe(false);
  });

  it('opens a saved report with Edit as saved, its sheet-by column unlocked', () => {
    const { cmp, checkbox } = setup();
    cmp.editPreset(PRESET);
    cmp.step.set(3);
    expect(checkbox('Facility Type').disabled).toBe(false);
    expect(checkbox('Facility Type').checked).toBe(false);
  });

  it('ticks the sheet-by column on Select all and on a group All', () => {
    const { cmp } = setup();
    cmp.selectedKeys.set(['project_name']);
    cmp.selectAllColumns(true);
    expect(cmp.selectedKeys()).toContain('district');
    cmp.selectedKeys.set(['project_name']);
    cmp.selectGroup('details', true);
    expect(cmp.selectedKeys()).toContain('district');
  });

  it('removes the sheet-by column on a group None', () => {
    const { cmp } = setup();
    cmp.selectGroup('details', false);
    expect(cmp.selectedKeys()).not.toContain('district');
  });

  it('ticks the sheet-by column on Create a new report when the defaults leave it out', () => {
    const { cmp } = setup({ ...META, defaults: { ...META.defaults, columns: ['project_name'] } });
    cmp.startNew();
    expect(cmp.selectedKeys()).toContain('district');
  });
});
