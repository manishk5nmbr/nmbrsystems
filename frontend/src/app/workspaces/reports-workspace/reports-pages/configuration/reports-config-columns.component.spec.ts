import { signal } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { of } from 'rxjs';
import { AuthService } from '../../../gpms-workspace/gpms-services/authService.service';
import {
  ColumnLayoutUser,
  ReportColumnLayout,
  ReportsApiService,
} from '../../reports-services/reports-api.service';
import { ReportsColumnOrderService } from '../../reports-services/reports-column-order.service';
import { ReportsConfigColumnsComponent } from './reports-config-columns.component';

function layout(code: string, extra: Partial<ReportColumnLayout> = {}): ReportColumnLayout {
  return {
    code,
    name: code,
    group: 'Report Templates',
    column_keys: ['sl_no', 'a', 'b'],
    hidden_keys: [],
    columns: [
      { key: 'sl_no', label: 'Sl. No.', pinned: true, visible: true },
      { key: 'a', label: 'A', visible: true },
      { key: 'b', label: 'B', visible: true },
    ],
    ...extra,
  };
}

const OTHER: ColumnLayoutUser = {
  user_id: 2,
  username: 'other',
  email: 'other@example.com',
  full_name: 'Other User',
  role: 'EDITOR',
  layouts: [{ code: 'project-master', updated_date: '' }],
};

describe('ReportsConfigColumnsComponent', () => {
  let api: Record<string, ReturnType<typeof vi.fn>>;

  function setup(admin: boolean, sharedEditable = false) {
    api = {
      columnLayouts: vi.fn(() =>
        of({
          items: [layout('project-master'), layout('interactive'), layout('ABS')],
          can_edit: sharedEditable,
        }),
      ),
      columnLayoutUsers: vi.fn(() => of({ items: [OTHER] })),
      columnLayoutForUser: vi.fn(() =>
        of(layout('project-master', { source: 'personal', read_only: true, user_id: 2 })),
      ),
      resetColumnLayout: vi.fn(() => of({ code: 'project-master', user_id: 2, deleted: 1 })),
      saveColumnLayout: vi.fn(),
    };
    TestBed.configureTestingModule({
      imports: [ReportsConfigColumnsComponent],
      providers: [
        {
          provide: AuthService,
          useValue: { isAdmin: () => admin, user: signal({ id: 1 }).asReadonly() },
        },
        { provide: ReportsApiService, useValue: api },
        { provide: ReportsColumnOrderService, useValue: { replace: vi.fn() } },
      ],
    });
    const fixture = TestBed.createComponent(ReportsConfigColumnsComponent);
    fixture.detectChanges();
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    return { fixture, component: fixture.componentInstance as any };
  }

  it('lets any login edit Project View and Interactive but not shared reports', () => {
    const { component } = setup(false, false);
    component.select('project-master');
    expect(component.canEdit()).toBe(true);
    component.select('interactive');
    expect(component.canEdit()).toBe(true);
    component.select('ABS');
    expect(component.canEdit()).toBe(false);
    expect(api['columnLayoutUsers']).not.toHaveBeenCalled();
  });

  it('lets a Super User edit shared reports too', () => {
    const { component } = setup(true, true);
    component.select('ABS');
    expect(component.canEdit()).toBe(true);
  });

  it('shows another login read-only and never saves while viewing', () => {
    const { component } = setup(true);
    component.select('project-master');
    component.viewUser('2');
    expect(api['columnLayoutForUser']).toHaveBeenCalledWith('project-master', 2);
    expect(component.viewing()).toBe(true);
    expect(component.canEdit()).toBe(false);
    component.save();
    expect(api['saveColumnLayout']).not.toHaveBeenCalled();
    component.viewUser('');
    expect(component.viewing()).toBe(false);
    expect(component.canEdit()).toBe(true);
  });

  it('resets only after confirmation and only for the selected login', () => {
    const { component } = setup(true);
    component.select('project-master');
    component.viewUser('2');
    expect(component.canReset()).toBe(true);
    component.doReset(); // not confirmed yet: nothing is deleted
    expect(api['resetColumnLayout']).not.toHaveBeenCalled();
    component.askReset();
    expect(component.confirmReset()).toBe(true);
    expect(api['resetColumnLayout']).not.toHaveBeenCalled();
    component.doReset();
    expect(api['resetColumnLayout']).toHaveBeenCalledTimes(1);
    expect(api['resetColumnLayout']).toHaveBeenCalledWith('project-master', 2);
    expect(component.confirmReset()).toBe(false);
  });

  it('offers no reset when the login has no personal layout or the report is shared', () => {
    const { component } = setup(true, true);
    api['columnLayoutForUser'].mockReturnValue(
      of(layout('project-master', { source: 'global', read_only: true, user_id: 2 })),
    );
    component.select('project-master');
    component.viewUser('2');
    expect(component.canReset()).toBe(false);
    component.select('ABS');
    expect(component.canReset()).toBe(false);
  });
});
