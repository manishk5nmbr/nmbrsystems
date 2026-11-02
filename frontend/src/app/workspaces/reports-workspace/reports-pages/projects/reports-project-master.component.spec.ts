import { signal } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { ActivatedRoute, Router, convertToParamMap } from '@angular/router';
import { BehaviorSubject, of } from 'rxjs';
import { ProtectedFileService } from '../../../../shared/components/protected-file/protected-file.service';
import { AuthService } from '../../../gpms-workspace/gpms-services/authService.service';
import { DistrictScopeService } from '../../reports-services/district-scope.service';
import { ProjectViewPrefs, ReportsApiService } from '../../reports-services/reports-api.service';
import { ReportsColumnOrderService } from '../../reports-services/reports-column-order.service';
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

  it('opens normally if the saved view cannot be loaded', () => {
    params = new BehaviorSubject(convertToParamMap({}));
    const component = setup(null);
    expect(component.savedView()).toBeNull();
  });
});
