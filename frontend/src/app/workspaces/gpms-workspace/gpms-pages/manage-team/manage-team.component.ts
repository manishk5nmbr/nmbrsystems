import { Component, OnInit, inject, signal } from '@angular/core';
import { FormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { PageHeader } from '../../../../shared/components/page-header/page-header';
import { Btn } from '../../../../shared/components/btn/btn';
import { TeamService } from '../../gpms-services/team.service';
import { TEAM_ROLES, TeamMember, TeamRole } from '../../gpms-models/team.model';

@Component({
  selector: 'app-manage-team',
  imports: [ReactiveFormsModule, PageHeader, Btn],
  templateUrl: './manage-team.component.html',
  styleUrl: './manage-team.component.scss',
})
export class ManageTeamComponent implements OnInit {
  private readonly teamService = inject(TeamService);
  private readonly fb = inject(FormBuilder);

  protected readonly roles = TEAM_ROLES;
  protected readonly members = signal<TeamMember[]>([]);
  protected readonly loading = signal(false);
  protected readonly errorMessage = signal('');
  protected readonly showForm = signal(false);
  protected readonly savingRoleFor = signal<number | null>(null);

  protected readonly form = this.fb.group({
    fullName: ['', Validators.required],
    username: ['', Validators.required],
    email: ['', [Validators.required, Validators.email]],
    password: ['', [Validators.required, Validators.minLength(6)]],
    role: ['OPERATOR' as TeamRole, Validators.required],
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

  protected toggleForm(): void {
    this.showForm.update((v) => !v);
    this.errorMessage.set('');
  }

  protected onSubmit(): void {
    if (this.form.invalid) {
      this.form.markAllAsTouched();
      return;
    }

    const { fullName, username, email, password, role } = this.form.getRawValue();
    this.errorMessage.set('');

    this.teamService
      .create({
        full_name: fullName ?? '',
        username: username ?? '',
        email: email ?? '',
        password: password ?? '',
        role: (role ?? 'OPERATOR') as TeamRole,
      })
      .subscribe({
        next: (res) => {
          this.members.update((list) => [...list, res.user]);
          this.form.reset({ role: 'OPERATOR' });
          this.showForm.set(false);
        },
        error: (err) => {
          this.errorMessage.set(err?.error?.message ?? 'Unable to add team member.');
        },
      });
  }

  protected onRoleChange(member: TeamMember, role: string): void {
    const nextRole = role as TeamRole;
    if (nextRole === member.role) {
      return;
    }
    this.savingRoleFor.set(member.id);
    this.teamService.updateRole(member.id, nextRole).subscribe({
      next: (res) => {
        this.members.update((list) => list.map((m) => (m.id === member.id ? res.user : m)));
        this.savingRoleFor.set(null);
      },
      error: () => {
        this.errorMessage.set('Unable to update role.');
        this.savingRoleFor.set(null);
      },
    });
  }

  protected toggleActive(member: TeamMember): void {
    this.teamService.setActive(member.id, !member.is_active).subscribe({
      next: (res) => {
        this.members.update((list) => list.map((m) => (m.id === member.id ? res.user : m)));
      },
      error: () => {
        this.errorMessage.set('Unable to update status.');
      },
    });
  }
}
