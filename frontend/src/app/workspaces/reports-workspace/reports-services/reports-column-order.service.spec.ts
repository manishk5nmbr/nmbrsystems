import { signal } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { Subject } from 'rxjs';
import { AuthService } from '../../gpms-workspace/gpms-services/authService.service';
import { ReportColumnLayout, ReportsApiService } from './reports-api.service';
import { ReportsColumnOrderService } from './reports-column-order.service';

function layoutResponse(keys: string[], hidden: string[] = []) {
  const item: ReportColumnLayout = {
    code: 'project-master',
    name: 'Projects',
    group: 'Register',
    column_keys: keys,
    hidden_keys: hidden,
    columns: [],
  };
  return { items: [item], can_edit: false };
}

describe('ReportsColumnOrderService (login switch)', () => {
  const user = signal<{ id: number } | null>(null);
  let requests: Subject<ReturnType<typeof layoutResponse>>[];

  beforeEach(() => {
    user.set(null);
    requests = [];
    TestBed.configureTestingModule({
      providers: [
        { provide: AuthService, useValue: { user: user.asReadonly() } },
        {
          provide: ReportsApiService,
          useValue: {
            columnLayouts: () => {
              const pending = new Subject<ReturnType<typeof layoutResponse>>();
              requests.push(pending);
              return pending;
            },
          },
        },
      ],
    });
  });

  function create(): ReportsColumnOrderService {
    const service = TestBed.inject(ReportsColumnOrderService);
    TestBed.tick();
    return service;
  }

  it('loads the layout of the login that is signed in', () => {
    user.set({ id: 1 });
    const service = create();
    expect(requests.length).toBe(1);
    requests[0].next(layoutResponse(['a', 'b'], ['b']));
    expect(service.keys('project-master')).toEqual(['a', 'b']);
    expect(service.visibleKeys('project-master')).toEqual(['a']);
  });

  it('drops the previous login layouts at once when another login signs in', () => {
    user.set({ id: 1 });
    const service = create();
    requests[0].next(layoutResponse(['a', 'b']));
    expect(service.keys('project-master')).toEqual(['a', 'b']);

    user.set({ id: 2 });
    TestBed.tick();
    // Nothing of login 1 may be visible while login 2 is still loading.
    expect(service.keys('project-master')).toEqual([]);
    expect(requests.length).toBe(2);
    requests[1].next(layoutResponse(['b', 'a']));
    expect(service.keys('project-master')).toEqual(['b', 'a']);
  });

  it('ignores a late response that belongs to the previous login', () => {
    user.set({ id: 1 });
    const service = create();
    user.set({ id: 2 });
    TestBed.tick();
    requests[1].next(layoutResponse(['own']));
    requests[0].next(layoutResponse(['stale']));
    expect(service.keys('project-master')).toEqual(['own']);
  });

  it('clears everything on logout and does not request layouts', () => {
    user.set({ id: 1 });
    const service = create();
    requests[0].next(layoutResponse(['a']));
    user.set(null);
    TestBed.tick();
    expect(service.keys('project-master')).toEqual([]);
    expect(requests.length).toBe(1);
  });
});
