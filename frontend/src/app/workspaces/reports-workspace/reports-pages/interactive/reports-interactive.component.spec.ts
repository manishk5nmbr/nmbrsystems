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

// Saved before the sheet-by column was locked, so it does not list that column.
const OLD_PRESET = {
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

function setup(meta = META) {
  const api = {
    interactiveMeta: () => of(meta),
    interactivePresets: () => of({ items: [OLD_PRESET], is_admin: false }),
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
      { provide: ActivatedRoute, useValue: { queryParamMap: of(convertToParamMap({})) } },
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

describe('ReportsInteractiveComponent sheet-by column on the Columns step', () => {
  it('ticks and locks the default sheet-by column, and Clear keeps it', () => {
    const { cmp, checkbox } = setup();
    cmp.step.set(3);
    expect(checkbox('District Name').disabled).toBe(true);
    expect(checkbox('District Name').checked).toBe(true);
    cmp.selectAllColumns(false);
    expect(cmp.selectedKeys()).toEqual(['district']);
  });

  it('moves the lock when the sheet-by column changes', () => {
    const { cmp, checkbox } = setup();
    cmp.chooseSheetBy('facility_type');
    cmp.step.set(3);
    expect(checkbox('Facility Type').disabled).toBe(true);
    expect(checkbox('Facility Type').checked).toBe(true);
    expect(checkbox('District Name').disabled).toBe(false);
  });

  it('ticks the sheet-by column of a saved report that does not list it', () => {
    const { cmp, checkbox } = setup();
    cmp.usePreset(OLD_PRESET);
    cmp.goToStep(3);
    expect(checkbox('Facility Type').disabled).toBe(true);
    expect(checkbox('Facility Type').checked).toBe(true);
  });

  it('keeps the sheet-by column of a saved report on Select all', () => {
    const { cmp } = setup();
    cmp.usePreset(OLD_PRESET);
    cmp.goToStep(3);
    cmp.selectAllColumns(true);
    expect(cmp.selectedKeys()).toContain('facility_type');
  });

  it('ticks a missing sheet-by column on Select all and on a group All', () => {
    const { cmp } = setup();
    cmp.selectedKeys.set(['project_name']);
    cmp.selectAllColumns(true);
    expect(cmp.selectedKeys()).toContain('district');
    cmp.selectedKeys.set(['project_name']);
    cmp.selectGroup('details', true);
    expect(cmp.selectedKeys()).toContain('district');
  });

  it('keeps the sheet-by column on a group None', () => {
    const { cmp } = setup();
    cmp.selectGroup('details', false);
    expect(cmp.selectedKeys()).toEqual(['district']);
  });

  it('ticks the sheet-by column on Create a new report when the defaults leave it out', () => {
    const { cmp } = setup({ ...META, defaults: { ...META.defaults, columns: ['project_name'] } });
    cmp.startNew();
    expect(cmp.selectedKeys()).toContain('district');
  });
});
