import { Component, OnInit, computed, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { PageHeader } from '../../../../shared/components/page-header/page-header';
import { Btn } from '../../../../shared/components/btn/btn';
import { Spinner } from '../../../../shared/components/spinner/spinner';
import { AccessDistrict, TeamMember, UserAccessProfile } from '../../../gpms-workspace/gpms-models/team.model';
import { AuthService } from '../../../gpms-workspace/gpms-services/authService.service';
import { TeamService } from '../../../gpms-workspace/gpms-services/team.service';

interface AccessModule {
  key: string;
  name: string;
}

interface AccessUser extends TeamMember {
  access: UserAccessProfile;
}

type AccessWindowMode = 'always' | 'never' | 'days';

@Component({
  selector: 'app-reports-access-control',
  imports: [PageHeader, Btn, Spinner, FormsModule],
  templateUrl: './reports-access-control.component.html',
  styleUrl: './reports-access-control.component.scss',
})
export class ReportsAccessControlComponent implements OnInit {
  private readonly api = inject(TeamService);
  private readonly auth = inject(AuthService);

  protected readonly loading = signal(true);
  protected readonly saving = signal(false);
  protected readonly error = signal('');
  protected readonly saved = signal('');
  protected readonly modules = signal<AccessModule[]>([]);
  protected readonly districts = signal<AccessDistrict[]>([]);
  protected readonly users = signal<AccessUser[]>([]);
  protected readonly userQuery = signal('');
  protected readonly selectedId = signal<number | null>(null);
  protected readonly districtIds = signal<number[]>([]);
  protected readonly moduleKeys = signal<string[]>([]);
  protected readonly canView = signal(true);
  protected readonly canAdd = signal(false);
  protected readonly canEdit = signal(false);
  protected readonly canDelete = signal(false);
  protected readonly editWindow = signal<AccessWindowMode>('always');
  protected readonly editDays = signal(7);
  protected readonly deleteWindow = signal<AccessWindowMode>('always');
  protected readonly deleteDays = signal(7);

  protected readonly selected = computed(
    () => this.users().find((user) => user.id === this.selectedId()) ?? null,
  );
  protected readonly stateLevel = computed(() => !!this.selected()?.access?.state_level);
  protected readonly filteredUsers = computed(() => {
    const query = this.userQuery().trim().toLowerCase();
    const list = this.users();
    if (!query) {
      return list;
    }
    return list.filter((user) => this.userMatchText(user).includes(query));
  });

  ngOnInit(): void {
    this.load();
  }

  protected load(): void {
    this.loading.set(true);
    this.error.set('');
    this.api.accessCatalog().subscribe({
      next: (res) => {
        this.modules.set(res.modules || []);
        this.districts.set(res.districts || []);
        this.users.set((res.users || []).filter((user): user is AccessUser => !!user.access));
        const current = this.selectedId() ?? res.users?.[0]?.id ?? null;
        this.select(current);
        this.loading.set(false);
      },
      error: (err) => {
        this.loading.set(false);
        this.error.set(err?.error?.message || 'Could not load access control.');
      },
    });
  }

  private userMatchText(user: AccessUser): string {
    return [
      user.full_name,
      user.username,
      user.email,
      user.role,
      user.access?.state_level ? 'all districts' : '',
    ]
      .filter(Boolean)
      .join(' ')
      .toLowerCase();
  }

  protected select(id: number | null): void {
    this.selectedId.set(id);
    const user = this.users().find((row) => row.id === id);
    const access = user?.access;
    this.districtIds.set([...(access?.assigned_district_ids || access?.districts.map((row) => row.id) || [])]);
    this.moduleKeys.set([...(access?.assigned_modules || access?.modules || [])]);
    this.canView.set(access?.can_view !== false);
    this.canAdd.set(!!access?.can_add);
    this.canEdit.set(!!access?.can_edit);
    this.canDelete.set(!!access?.can_delete);
    this.editWindow.set(windowMode(access?.edit_always, access?.edit_days));
    this.editDays.set(displayWindowDays(access?.edit_days));
    this.deleteWindow.set(windowMode(access?.delete_always, access?.delete_days));
    this.deleteDays.set(displayWindowDays(access?.delete_days));
    this.saved.set('');
    this.error.set('');
  }

  protected toggleDistrict(id: number, checked: boolean): void {
    this.districtIds.update((ids) =>
      checked ? [...new Set([...ids, id])] : ids.filter((item) => item !== id),
    );
    this.saved.set('');
  }

  protected selectAllDistricts(): void {
    this.districtIds.set(this.districts().map((row) => row.id));
    this.saved.set('');
  }

  protected clearDistricts(): void {
    this.districtIds.set([]);
    this.saved.set('');
  }

  protected allDistrictsSelected(): boolean {
    const all = this.districts();
    return !!all.length && all.every((row) => this.districtIds().includes(row.id));
  }

  protected setEditWindow(mode: AccessWindowMode): void {
    this.editWindow.set(mode);
    this.saved.set('');
  }

  protected setDeleteWindow(mode: AccessWindowMode): void {
    this.deleteWindow.set(mode);
    this.saved.set('');
  }

  protected setEditDays(value: string | number): void {
    this.editWindow.set('days');
    this.editDays.set(this.clampWindowDays(value));
    this.saved.set('');
  }

  protected setDeleteDays(value: string | number): void {
    this.deleteWindow.set('days');
    this.deleteDays.set(this.clampWindowDays(value));
    this.saved.set('');
  }

  private clampWindowDays(value: string | number): number {
    const days = Number(value);
    if (!Number.isFinite(days) || days < 0) {
      return 0;
    }
    return Math.trunc(days);
  }

  private windowSave(mode: AccessWindowMode, days: number): { always: boolean; days: number | null } {
    if (mode === 'always') {
      return { always: true, days: null };
    }
    if (mode === 'never') {
      return { always: false, days: -1 };
    }
    return { always: false, days: this.clampWindowDays(days) };
  }

  protected toggleModule(key: string, checked: boolean): void {
    this.moduleKeys.update((keys) =>
      checked ? [...new Set([...keys, key])] : keys.filter((item) => item !== key),
    );
    this.saved.set('');
  }

  protected save(): void {
    const user = this.selected();
    if (!user || this.saving() || this.stateLevel()) {
      return;
    }
    this.saving.set(true);
    this.error.set('');
    this.saved.set('');
    const edit = this.windowSave(this.editWindow(), this.editDays());
    const remove = this.windowSave(this.deleteWindow(), this.deleteDays());
    this.api
      .saveAccess(user.id, {
        district_ids: this.districtIds(),
        modules: this.moduleKeys(),
        can_view: this.canView(),
        can_add: this.canAdd(),
        can_edit: this.canEdit(),
        can_delete: this.canDelete(),
        edit_always: edit.always,
        edit_days: edit.days,
        delete_always: remove.always,
        delete_days: remove.days,
      })
      .subscribe({
        next: (res) => {
          this.saving.set(false);
          this.users.update((rows) =>
            rows.map((row) => (row.id === res.user.id ? { ...row, ...res.user } : row)),
          );
          this.select(res.user.id);
          if (res.user.id === this.auth.currentUser()?.id && res.user.access) {
            const current = this.auth.currentUser();
            if (current) {
              this.auth.persist({ ...current, access: res.user.access });
            }
          }
          this.saved.set('Access saved for this user.');
        },
        error: (err) => {
          this.saving.set(false);
          this.error.set(err?.error?.message || err?.error?.error || 'Could not save access.');
        },
      });
  }
}

function windowMode(always: boolean | undefined, days: number | null | undefined): AccessWindowMode {
  if (days === -1) {
    return 'never';
  }
  if (always !== false) {
    return 'always';
  }
  return 'days';
}

function displayWindowDays(days: number | null | undefined): number {
  if (days == null || days < 0) {
    return 7;
  }
  return Math.trunc(days);
}
