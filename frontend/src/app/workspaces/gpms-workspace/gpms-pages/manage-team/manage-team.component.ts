import { Component, OnInit, computed, inject, signal } from '@angular/core';
import { FormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { Btn } from '../../../../shared/components/btn/btn';
import { AuthService } from '../../gpms-services/authService.service';
import { TeamService } from '../../gpms-services/team.service';
import { ROLE_HELP, ROLE_LABELS, TEAM_ROLES, TeamMember, TeamRole } from '../../gpms-models/team.model';

type MemberFilter = 'all' | 'admins' | 'others';

@Component({
  selector: 'app-manage-team',
  imports: [ReactiveFormsModule, Btn],
  templateUrl: './manage-team.component.html',
  styleUrl: './manage-team.component.scss',
})
export class ManageTeamComponent implements OnInit {
  private readonly teamService = inject(TeamService);
  private readonly auth = inject(AuthService);
  private readonly fb = inject(FormBuilder);

  protected readonly roleLabels = ROLE_LABELS;
  protected readonly roleHelp = ROLE_HELP;
  protected readonly members = signal<TeamMember[]>([]);
  protected readonly filter = signal<MemberFilter>('all');
  protected readonly loading = signal(false);
  protected readonly saving = signal(false);
  protected readonly errorMessage = signal('');
  protected readonly savingId = signal<number | null>(null);
  protected readonly isSu = computed(() => this.auth.isSu());
  protected readonly roles = computed<TeamRole[]>(() =>
    this.isSu() ? ['SU', ...TEAM_ROLES] : TEAM_ROLES,
  );

  protected readonly adminCount = computed(
    () => this.members().filter((member) => this.isPrivilegedRole(member.role)).length,
  );
  protected readonly otherCount = computed(
    () => this.members().filter((member) => !this.isPrivilegedRole(member.role)).length,
  );
  protected readonly visibleMembers = computed(() => {
    const filter = this.filter();
    const list = this.members();
    if (filter === 'admins') {
      return list.filter((member) => this.isPrivilegedRole(member.role));
    }
    if (filter === 'others') {
      return list.filter((member) => !this.isPrivilegedRole(member.role));
    }
    return list;
  });
  protected readonly selfId = computed(() => this.auth.currentUser()?.id ?? null);

  protected isPrivilegedRole(role: TeamRole): boolean {
    return role === 'ADMIN' || role === 'SU';
  }

  protected canChangeRole(member: TeamMember): boolean {
    return member.role !== 'SU' || this.isSu();
  }

  protected canRemove(member: TeamMember): boolean {
    return member.id !== this.selfId() && (member.role !== 'SU' || this.isSu());
  }

  protected readonly form = this.fb.group({
    email: ['', [Validators.required, Validators.email]],
    full_name: [''],
    password: [''],
    role: ['EDITOR' as TeamRole, Validators.required],
    can_access_gpms: [false],
    can_access_reports: [true],
  });

  ngOnInit(): void {
    this.fetchMembers();
  }

  protected fetchMembers(): void {
    this.loading.set(true);
    this.teamService.list().subscribe({
      next: (res) => {
        this.members.set(res.results);
        this.loading.set(false);
      },
      error: () => {
        this.errorMessage.set('Unable to load team members.');
        this.loading.set(false);
      },
    });
  }

  protected setFilter(filter: MemberFilter): void {
    this.filter.set(filter);
  }

  protected onSubmit(): void {
    if (this.form.invalid) {
      this.form.markAllAsTouched();
      return;
    }
    const value = this.form.getRawValue();
    this.errorMessage.set('');
    this.saving.set(true);
    this.teamService
      .create({
        email: value.email ?? '',
        full_name: value.full_name ?? '',
        password: value.password || undefined,
        role: (value.role ?? 'EDITOR') as TeamRole,
        can_access_gpms: !!value.can_access_gpms,
        can_access_reports: !!value.can_access_reports,
      })
      .subscribe({
        next: (res) => {
          this.members.update((list) => {
            const rest = list.filter((item) => item.id !== res.user.id);
            return [...rest, res.user];
          });
          this.form.reset({
            role: 'EDITOR',
            can_access_gpms: false,
            can_access_reports: true,
          });
          this.saving.set(false);
        },
        error: (err) => {
          this.errorMessage.set(err?.error?.message ?? 'Unable to add this person.');
          this.saving.set(false);
        },
      });
  }

  protected onRoleChange(member: TeamMember, role: string): void {
    const nextRole = role as TeamRole;
    if (nextRole === member.role) {
      return;
    }
    this.patchMember(member.id, { role: nextRole });
  }

  protected onWorkspaceChange(member: TeamMember, checked: boolean): void {
    this.patchMember(member.id, { can_access_reports: checked });
  }

  protected removeMember(member: TeamMember): void {
    if (member.id === this.selfId()) {
      return;
    }
    const name = member.full_name || member.username;
    if (!window.confirm(`Remove ${name} from the team?`)) {
      return;
    }
    this.errorMessage.set('');
    this.savingId.set(member.id);
    this.teamService.remove(member.id).subscribe({
      next: () => {
        this.members.update((list) => list.filter((item) => item.id !== member.id));
        this.savingId.set(null);
      },
      error: (err) => {
        this.errorMessage.set(err?.error?.message ?? 'Unable to remove this person.');
        this.savingId.set(null);
      },
    });
  }

  private patchMember(
    id: number,
    payload: Partial<Pick<TeamMember, 'role' | 'can_access_gpms' | 'can_access_reports'>>,
  ): void {
    this.savingId.set(id);
    this.teamService.update(id, payload).subscribe({
      next: (res) => {
        this.members.update((list) => list.map((item) => (item.id === id ? res.user : item)));
        this.savingId.set(null);
      },
      error: () => {
        this.errorMessage.set('Unable to update access.');
        this.savingId.set(null);
      },
    });
  }
}
