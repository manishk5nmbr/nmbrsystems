import { signal } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { ActivatedRoute, Router, convertToParamMap } from '@angular/router';
import { BehaviorSubject, of } from 'rxjs';
import { ProtectedFileService } from '../../../../shared/components/protected-file/protected-file.service';
import { AuthService } from '../../../gpms-workspace/gpms-services/authService.service';
import { DistrictScopeService } from '../../reports-services/district-scope.service';
import { ProjectViewPrefs, ReportsApiService } from '../../reports-services/reports-api.service';
import { ReportsColumnOrderService } from '../../reports-services/reports-column-order.service';
import { MASTER_EXCEL_COLUMNS } from './excel-columns';
import { ReportsProjectMasterComponent } from './reports-project-master.component';

const SAVED: ProjectViewPrefs = {
  filters: { facility_type: 'HWC||PHC' },
  sort: 'district',
  dir: 'desc',
  district: 'Araria',
};

describe('ReportsProjectMasterComponent - Save My View', () => {
  let params: BehaviorSubject<ReturnType<typeof convertToParamMap>>;
  let api: Record<string, ReturnType<typeof vi.fn>>;
  let navigate: ReturnType<typeof vi.fn>;

  function setup(saved: ProjectViewPrefs | null, url: Record<string, string> = {}) {
    params = new BehaviorSubject(convertToParamMap(url));
    navigate = vi.fn((_c: unknown, extras: { queryParams: Record<string, string | null> }) => {
      // Behave like the router: the URL changes and the query params emit again.
      const next: Record<string, string> = {};
      for (const [key, value] of Object.entries(extras.queryParams)) {
        if (value !== null) next[key] = value;
      }
      params.next(convertToParamMap(next));
      return Promise.resolve(true);
    });
    api = {
      projectView: vi.fn(() => of({ view: saved })),
      saveProjectView: vi.fn((view: ProjectViewPrefs) => of({ view })),
      resetProjectView: vi.fn(() => of({ view: null })),
      projectMaster: vi.fn(() => of({ count: 0, projects: [], districts: [] })),
      projectMasterFacet: vi.fn(() => of({ values: [] })),
      nameRows: vi.fn(() => of({ items: [] })),
      projectMasterExport: vi.fn(() => of(new Blob(['file']))),
      saveBlob: vi.fn(),
    };
    TestBed.configureTestingModule({
      imports: [ReportsProjectMasterComponent],
      providers: [
        { provide: ReportsApiService, useValue: api },
        { provide: Router, useValue: { navigate } },
        {
          provide: ActivatedRoute,
          useValue: {
            queryParamMap: params.asObservable(),
            get snapshot() {
              return { queryParamMap: params.value };
            },
          },
        },
        { provide: ProtectedFileService, useValue: {} },
        {
          provide: AuthService,
          useValue: { canAdd: () => true, isSu: () => false, user: signal({ id: 1 }).asReadonly() },
        },
        { provide: DistrictScopeService, useValue: { revision: signal(0) } },
        { provide: ReportsColumnOrderService, useValue: { order: (_c: string, cols: unknown) => cols } },
      ],
    });
    const fixture = TestBed.createComponent(ReportsProjectMasterComponent);
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    const component = fixture.componentInstance as any;
    component.ngOnInit(); // the template is not needed for this logic
    return component;
  }

  it('restores the saved view when Project View opens with nothing in the URL', () => {
    const component = setup(SAVED);
    expect(navigate).toHaveBeenCalledTimes(1);
    const extras = navigate.mock.calls[0][1];
    expect(extras.queryParams).toEqual({
      district: 'Araria',
      filters: JSON.stringify(SAVED.filters),
      sort: 'district',
      dir: 'desc',
    });
    expect(extras.replaceUrl).toBe(true);
    expect(component.district).toBe('Araria');
    expect(component.columnFilters()).toEqual(SAVED.filters);
    expect(component.sort).toBe('district');
    expect(component.dir).toBe('desc');
    expect(component.viewDirty).toBe(false);
  });

  it('lets the URL win: a link with its own filters is not replaced by the saved view', () => {
    const component = setup(SAVED, { district: 'Banka' });
    expect(navigate).not.toHaveBeenCalled();
    expect(component.district).toBe('Banka');
    expect(component.viewDirty).toBe(true); // differs from what is saved
  });

  it('opens a dashboard link as it is: no saved view, and its filters reach the API', () => {
    const component = setup(SAVED, { status_key: 'completed', scheme_id: '5' });
    expect(navigate).not.toHaveBeenCalled();
    expect(api['projectMaster'].mock.lastCall?.[0]).toMatchObject({
      status_key: 'completed',
      scheme_id: '5',
    });
    expect(component.viewDirty).toBe(false);
  });

  it('removes one dashboard filter, and Clear all removes the rest', () => {
    const component = setup(null, { status_key: 'completed', scheme_id: '5' });
    component.removeDashboardFilter('scheme_id');
    expect(api['projectMaster'].mock.lastCall?.[0].scheme_id).toBeUndefined();
    expect(api['projectMaster'].mock.lastCall?.[0].status_key).toBe('completed');
    component.clearAll();
    expect(api['projectMaster'].mock.lastCall?.[0].status_key).toBeUndefined();
  });

  it('shows compact columns for a dashboard list until all columns are asked for', () => {
    const component = setup(null, { status_key: 'completed' });
    const keys = component.columns().map((col: { key: string }) => col.key);
    expect(keys).toContain('physical_pct');
    expect(keys.length).toBeLessThan(MASTER_EXCEL_COLUMNS.length);
    component.allColumns.set(true);
    expect(component.columns().length).toBe(MASTER_EXCEL_COLUMNS.length);
  });

  it('keeps every column on the normal register', () => {
    const component = setup(null);
    expect(component.columns().length).toBe(MASTER_EXCEL_COLUMNS.length);
  });

  it('downloads the list on screen as Excel or PDF, named after its filters', () => {
    const component = setup(null, { status_key: 'loa', district: 'Patna' });
    component.dashboardChips.set([{ param: 'status_key', label: 'LoA/Agreement' }]);
    component.downloadMenuOpen.set(true);
    component.download('xlsx');
    expect(component.downloadMenuOpen()).toBe(false);
    const [file, query] = api['projectMasterExport'].mock.calls[0];
    expect(file).toBe('xlsx');
    expect(query).toMatchObject({ status_key: 'loa', district: 'Patna' });
    expect(api['saveBlob'].mock.calls[0][1]).toMatch(/^LoA-Agreement_Patna-.*\.xlsx$/);
    component.download('pdf');
    expect(api['projectMasterExport'].mock.calls[1][0]).toBe('pdf');
    expect(api['saveBlob'].mock.calls[1][1]).toMatch(/^LoA-Agreement_Patna-.*\.pdf$/);
    component.download('xlsx_single');
    expect(api['projectMasterExport'].mock.calls[2][0]).toBe('xlsx_single');
    expect(api['saveBlob'].mock.calls[2][1]).toMatch(/\.xlsx$/);
    expect(component.exporting()).toBe(false);
  });

  it('opens Customize Report with the same list', () => {
    const component = setup(null, { status_key: 'tender' });
    component.dashboardChips.set([{ param: 'status_key', label: 'In-Tender' }]);
    component.customizeReport();
    const [commands, extras] = navigate.mock.lastCall as [string[], { queryParams: Record<string, string> }];
    expect(commands).toEqual(['/reports/interactive']);
    expect(JSON.parse(extras.queryParams['register_view'])).toEqual({ status_key: 'tender' });
    expect(extras.queryParams['report_label']).toBe('In-Tender');
  });

  it('only trusts a Back link that points at the dashboard', () => {
    expect(setup(null, { dashboardUrl: 'https://evil.example' }).dashboardUrl).toBe('');
    TestBed.resetTestingModule();
    expect(setup(null, { dashboardUrl: '/reports/scheme-dashboard?scheme=5' }).dashboardUrl).toBe(
      '/reports/scheme-dashboard?scheme=5',
    );
  });

  it('does nothing special when no view was ever saved', () => {
    const component = setup(null);
    expect(navigate).not.toHaveBeenCalled();
    expect(component.viewDirty).toBe(false);
    expect(api['projectMaster']).toHaveBeenCalled();
  });

  it('never saves on its own: changes only mark the view as unsaved', () => {
    const component = setup(SAVED);
    component.columnFilters.set({ block: 'Sadar' });
    component.sort = 'block';
    expect(component.viewDirty).toBe(true);
    expect(api['saveProjectView']).not.toHaveBeenCalled();
    expect(component.savedView()).toEqual(SAVED); // the saved preference is untouched
  });

  it('saves only filters, sort, direction and district, and only when asked', () => {
    const component = setup(SAVED);
    component.q = 'temporary search';
    component.page = 7;
    component.selectedKey = '12:';
    expect(component.viewDirty).toBe(false); // search, page and row are not part of the view
    component.columnFilters.set({ block: 'Sadar' });
    component.saveMyView();
    expect(api['saveProjectView']).toHaveBeenCalledTimes(1);
    const sent = api['saveProjectView'].mock.calls[0][0];
    expect(Object.keys(sent).sort()).toEqual(['dir', 'district', 'filters', 'sort']);
    expect(sent.filters).toEqual({ block: 'Sadar' });
    expect(component.savedView()).toEqual(sent);
    expect(component.viewDirty).toBe(false);
  });

  it('does not call the server when there is nothing new to save', () => {
    const component = setup(SAVED);
    component.saveMyView();
    expect(api['saveProjectView']).not.toHaveBeenCalled();
  });

  it('Clear all is working state only: the saved view stays and is not re-applied', () => {
    const component = setup(SAVED);
    navigate.mockClear();
    component.clearAll(); // writes an empty URL, which emits again
    expect(component.columnFilters()).toEqual({});
    expect(component.viewDirty).toBe(true);
    expect(component.savedView()).toEqual(SAVED);
    expect(api['resetProjectView']).not.toHaveBeenCalled();
    // The empty URL that clearAll produced must not trigger a second restore.
    params.next(convertToParamMap({}));
    expect(navigate).not.toHaveBeenCalledWith(expect.anything(), expect.objectContaining({ replaceUrl: true }));
  });

  it('Reset my view forgets the saved view and clears the screen', () => {
    const component = setup(SAVED);
    component.askResetView();
    expect(component.confirmViewReset()).toBe(true);
    component.resetMyView();
    expect(api['resetProjectView']).toHaveBeenCalledTimes(1);
    expect(component.savedView()).toBeNull();
    expect(component.confirmViewReset()).toBe(false);
    expect(component.columnFilters()).toEqual({});
    expect(component.district).toBe('');
    expect(component.viewDirty).toBe(false);
  });

  // --- column width and text wrapping ---------------------------------------------------------
  const LAYOUT: ProjectViewPrefs = {
    ...SAVED,
    widths: { project_name: 420 },
    wrap_cols: ['project_name'],
  };

  it('restores saved column widths and wrapping when the page opens', () => {
    const component = setup(LAYOUT);
    expect(component.colWidths()).toEqual({ project_name: 420 });
    expect(component.isWrapped('project_name')).toBe(true);
    expect(component.isWrapped('block')).toBe(false);
    expect(component.colStyle('project_name')).toEqual({
      width: '420px',
      'min-width': '420px',
      'max-width': '420px',
    });
    expect(component.colStyle('block')).toBeNull();
    expect(component.viewDirty).toBe(false);
  });

  it('a view saved before widths existed opens with no widths and no wrapping', () => {
    const component = setup(SAVED);
    expect(component.colWidths()).toEqual({});
    expect(component.wrapAll()).toBe(false);
    expect(component.wrapCols()).toEqual([]);
  });

  it('resizing or wrapping marks the view unsaved, and nothing is sent until Save My View', () => {
    const component = setup(SAVED);
    component.setColWidth('block', 200);
    expect(component.viewDirty).toBe(true);
    expect(api['saveProjectView']).not.toHaveBeenCalled();
    component.saveMyView();
    expect(api['saveProjectView'].mock.calls[0][0].widths).toEqual({ block: 200 });
    expect(component.viewDirty).toBe(false);
    component.toggleWrapAll();
    expect(component.viewDirty).toBe(true);
    component.saveMyView();
    const sent = api['saveProjectView'].mock.calls[1][0];
    expect(sent.wrap_all).toBe(true);
    expect(sent.wrap_cols).toBeUndefined();
  });

  it('a view without widths or wrapping is sent in its original shape', () => {
    const component = setup(SAVED);
    component.columnFilters.set({ block: 'Sadar' });
    component.saveMyView();
    expect(Object.keys(api['saveProjectView'].mock.calls[0][0]).sort()).toEqual([
      'dir',
      'district',
      'filters',
      'sort',
    ]);
  });

  it('keeps a resized width inside the allowed range', () => {
    const component = setup(null);
    component.setColWidth('block', 3);
    expect(component.colWidths()['block']).toBe(56);
    component.setColWidth('block', 99999);
    expect(component.colWidths()['block']).toBe(1200);
  });

  it('wraps one column, the whole table, or the whole table except one column', () => {
    const component = setup(null);
    const event = { stopPropagation: vi.fn() } as unknown as Event;
    component.toggleWrapCol('block', event);
    expect(component.isWrapped('block')).toBe(true);
    expect(component.isWrapped('location')).toBe(false);
    component.toggleWrapCol('block', event);
    expect(component.isWrapped('block')).toBe(false);

    component.toggleWrapAll();
    expect(component.isWrapped('location')).toBe(true);
    component.toggleWrapCol('block', event); // switch it off for one column only
    expect(component.wrapAll()).toBe(false);
    expect(component.isWrapped('block')).toBe(false);
    expect(component.isWrapped('location')).toBe(true);
  });

  it('Reset my view also clears widths and wrapping', () => {
    const component = setup(LAYOUT);
    component.resetMyView();
    expect(component.colWidths()).toEqual({});
    expect(component.wrapCols()).toEqual([]);
    expect(component.wrapAll()).toBe(false);
  });

  it('Clear all keeps the column widths and wrapping (they are not filters)', () => {
    const component = setup(LAYOUT);
    component.clearAll();
    expect(component.colWidths()).toEqual({ project_name: 420 });
    expect(component.isWrapped('project_name')).toBe(true);
  });

  it('dragging a header edge resizes the column; releasing the mouse stops it', () => {
    const component = setup(null);
    const table = document.createElement('table');
    table.innerHTML = '<thead><tr><th>A</th></tr></thead>';
    const th = table.querySelector('th') as HTMLElement;
    vi.spyOn(th, 'getBoundingClientRect').mockReturnValue({ width: 150 } as DOMRect);
    const handle = document.createElement('span');
    th.appendChild(handle);
    const down = new MouseEvent('mousedown', { clientX: 100, button: 0 });
    Object.defineProperty(down, 'currentTarget', { value: handle });
    component.startResize('block', down);
    expect(component.resizing()).toBe(true);
    document.dispatchEvent(new MouseEvent('mousemove', { clientX: 160 }));
    expect(component.colWidths()['block']).toBe(210);
    document.dispatchEvent(new MouseEvent('mouseup'));
    expect(component.resizing()).toBe(false);
    document.dispatchEvent(new MouseEvent('mousemove', { clientX: 400 }));
    expect(component.colWidths()['block']).toBe(210); // no longer following the mouse
  });

  it('the first resize pins the other columns at their current width so only one moves', () => {
    const component = setup(null);
    const keys = component.columns().map((col: { key: string }) => col.key);
    const table = document.createElement('table');
    table.innerHTML = `<thead><tr>${keys.map(() => '<th></th>').join('')}</tr></thead>`;
    const ths = Array.from(table.querySelectorAll('th'));
    ths.forEach((th, i) =>
      vi.spyOn(th, 'getBoundingClientRect').mockReturnValue({ width: 100 + i } as DOMRect),
    );
    const handle = document.createElement('span');
    ths[2].appendChild(handle);
    const down = new MouseEvent('mousedown', { clientX: 0, button: 0 });
    Object.defineProperty(down, 'currentTarget', { value: handle });
    component.startResize(keys[2], down);
    document.dispatchEvent(new MouseEvent('mouseup'));
    const widths = component.colWidths();
    expect(widths['sl_no']).toBeUndefined(); // the serial column keeps its fixed width
    expect(widths[keys[1]]).toBe(101);
    expect(widths[keys[3]]).toBe(103);
    expect(Object.keys(widths).length).toBe(keys.length - 1);
  });

  it('double-clicking a header edge fits the column to its widest cell and un-wraps it', () => {
    const component = setup(null);
    component.toggleWrapCol('block', { stopPropagation: vi.fn() } as unknown as Event);
    const table = document.createElement('table');
    table.innerHTML =
      '<thead><tr><th>H</th><th>Block</th></tr></thead><tbody><tr><td>1</td><td>Sadar</td></tr><tr><td>2</td><td>Mohanpur and Kathalbari</td></tr></tbody>';
    const widths = [60, 80, 230];
    const cells = Array.from(table.querySelectorAll('tr')).map((tr) => tr.children[1] as HTMLElement);
    cells.forEach((cell, i) =>
      vi.spyOn(cell, 'getBoundingClientRect').mockReturnValue({ width: widths[i] } as DOMRect),
    );
    const th = table.querySelectorAll('th')[1];
    const handle = document.createElement('span');
    th.appendChild(handle);
    const event = new MouseEvent('dblclick');
    Object.defineProperty(event, 'currentTarget', { value: handle });
    component.autoFit('block', event);
    expect(component.colWidths()['block']).toBe(232);
    expect(component.isWrapped('block')).toBe(false);
    expect(table.classList.contains('sheet--measuring')).toBe(false); // measuring class removed
  });

  it('Undo changes returns to the saved view, including widths and wrapping', () => {
    const component = setup(LAYOUT);
    component.setColWidth('block', 200);
    component.toggleWrapAll();
    component.columnFilters.set({ block: 'Sadar' });
    component.district = 'Banka';
    component.sort = 'block';
    expect(component.viewDirty).toBe(true);
    component.undoChanges();
    expect(component.viewDirty).toBe(false);
    expect(component.colWidths()).toEqual({ project_name: 420 });
    expect(component.wrapAll()).toBe(false);
    expect(component.wrapCols()).toEqual(['project_name']);
    expect(component.columnFilters()).toEqual(SAVED.filters);
    expect(component.district).toBe('Araria');
    expect(component.sort).toBe('district');
    expect(api['saveProjectView']).not.toHaveBeenCalled(); // nothing is sent to the server
    expect(component.savedView()).toEqual(LAYOUT);
  });

  it('Undo changes with nothing ever saved goes back to the defaults', () => {
    const component = setup(null);
    component.setColWidth('block', 200);
    component.toggleWrapAll();
    component.columnFilters.set({ block: 'Sadar' });
    component.undoChanges();
    expect(component.viewDirty).toBe(false);
    expect(component.colWidths()).toEqual({});
    expect(component.wrapAll()).toBe(false);
    expect(component.columnFilters()).toEqual({});
  });

  it('Undo changes does nothing when there is nothing to undo', () => {
    const component = setup(SAVED);
    navigate.mockClear();
    component.undoChanges();
    expect(navigate).not.toHaveBeenCalled();
  });

  it('opens normally if the saved view cannot be loaded', () => {
    params = new BehaviorSubject(convertToParamMap({}));
    const component = setup(null);
    expect(component.savedView()).toBeNull();
  });
});
