import { Location } from '@angular/common';
import { TestBed } from '@angular/core/testing';
import { of } from 'rxjs';
import { ReportProjectAuditService } from '../../workspaces/reports-workspace/reports-services/report-project-audit.service';
import { ProjectAuditComponent } from './project-audit.component';

function row(id: number) {
  return {
    id,
    action: 'update',
    columns: 'Project name',
    new_columns_val: 'a',
    old_columns_val: 'b',
    updated_by: 'ann',
    updated_on: '01-11-2026 10:00:00',
  };
}

describe('ProjectAuditComponent', () => {
  let projectAuditList: ReturnType<typeof vi.fn>;

  function setup(count = 120) {
    // The server echoes the requested page back, like the real endpoint does.
    projectAuditList = vi.fn((filters: { page?: number }) =>
      of({ items: [row(1), row(2)], count, page: filters.page ?? 1 }),
    );
    TestBed.configureTestingModule({
      imports: [ProjectAuditComponent],
      providers: [
        { provide: ReportProjectAuditService, useValue: { projectAuditList } },
        { provide: Location, useValue: { back: vi.fn() } },
      ],
    });
    const fixture = TestBed.createComponent(ProjectAuditComponent);
    const component = fixture.componentInstance;
    component.ngOnInit();
    projectAuditList.mockClear();
    return component;
  }

  const lastCall = () => projectAuditList.mock.calls.at(-1)![0];

  it('loads newest first, and the dropdown agrees with that', () => {
    const component = setup();
    expect(component.filters.sort_by).toBe('updated_on');
    expect(component.filters.sort_order).toBe('desc');
  });

  it('Apply sends the sort field and order picked in the dropdowns', () => {
    const component = setup();
    component.filters.sort_by = 'action';
    component.filters.sort_order = 'asc';
    component.applyFilters();
    expect(lastCall()).toMatchObject({ sort_by: 'action', sort_order: 'asc' });

    component.filters.sort_by = 'id';
    component.filters.sort_order = 'desc';
    component.applyFilters();
    expect(lastCall()).toMatchObject({ sort_by: 'id', sort_order: 'desc' });
  });

  it('Apply sends the typed page number', () => {
    const component = setup();
    component.filters.page = 2;
    component.applyFilters();
    expect(lastCall()).toMatchObject({ page: 2 });
    expect(component.currentPage()).toBe(2);
  });

  it('Apply goes back to page 1 when the sort field or order changed', () => {
    const component = setup();
    component.filters.page = 3;
    component.filters.sort_by = 'action';
    component.applyFilters();
    expect(lastCall()).toMatchObject({ sort_by: 'action', page: 1 });
    expect(component.currentPage()).toBe(1);
    expect(component.filters.page).toBe(1);

    component.filters.page = 3;
    component.filters.sort_order = 'asc';
    component.applyFilters();
    expect(lastCall()).toMatchObject({ sort_order: 'asc', page: 1 });
    expect(component.currentPage()).toBe(1);
    expect(component.filters.page).toBe(1);
  });

  it('Apply keeps the typed page when only filters change', () => {
    const component = setup();
    component.filters.action = 'update';
    component.filters.page = 3;
    component.applyFilters();
    expect(lastCall()).toMatchObject({ action: 'update', page: 3 });
    expect(component.currentPage()).toBe(3);
  });

  it('Next and Previous send the new page number', () => {
    const component = setup(); // 120 rows / 50 per page = 3 pages
    component.nextPage();
    expect(lastCall()).toMatchObject({ page: 2 });
    expect(component.currentPage()).toBe(2);
    expect(component.filters.page).toBe(2);

    component.nextPage();
    expect(lastCall()).toMatchObject({ page: 3 });

    component.previousPage();
    expect(lastCall()).toMatchObject({ page: 2 });
  });

  it('does not go past the first or last page', () => {
    const component = setup();
    component.previousPage();
    expect(projectAuditList).not.toHaveBeenCalled();

    component.applyFilters();
    component.nextPage();
    component.nextPage();
    projectAuditList.mockClear();
    component.nextPage(); // already on page 3 of 3
    expect(projectAuditList).not.toHaveBeenCalled();
  });

  it('clicking a column header sorts and goes back to page 1', () => {
    const component = setup();
    component.nextPage();
    component.nextPage();
    expect(component.currentPage()).toBe(3);

    component.sort('action');
    expect(lastCall()).toMatchObject({ sort_by: 'action', sort_order: 'asc', page: 1 });
    expect(component.currentPage()).toBe(1);
    expect(component.filters.sort_by).toBe('action');

    component.sort('action'); // same column again flips the order
    expect(lastCall()).toMatchObject({ sort_by: 'action', sort_order: 'desc', page: 1 });
    expect(component.filters.sort_order).toBe('desc');
  });

  it('Clear resets sort, limit and page, and sends them', () => {
    const component = setup();
    component.filters.sort_by = 'action';
    component.filters.sort_order = 'asc';
    component.filters.limit = 200;
    component.filters.page = 2;
    component.applyFilters();

    component.clearFilters();
    expect(lastCall()).toMatchObject({
      sort_by: 'updated_on',
      sort_order: 'desc',
      limit: 50,
      page: 1,
    });
  });

  it('shows the page the server really returned when the typed page is too high', () => {
    const component = setup();
    projectAuditList.mockImplementation(() => of({ items: [row(1)], count: 120, page: 3 }));
    component.filters.page = 999;
    component.applyFilters();
    expect(component.currentPage()).toBe(3);
  });
});
