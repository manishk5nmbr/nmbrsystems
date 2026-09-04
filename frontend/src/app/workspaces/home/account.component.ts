import { Component, OnInit, inject, signal } from '@angular/core';
import { FormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { ActivatedRoute, Router } from '@angular/router';
import { Btn } from '../../shared/components/btn/btn';
import { AuthService } from '../gpms-workspace/gpms-services/authService.service';

@Component({
  selector: 'app-account',
  imports: [ReactiveFormsModule, Btn],
  templateUrl: './account.component.html',
  styleUrl: './account.component.scss',
})
export class AccountComponent implements OnInit {
  private readonly auth = inject(AuthService);
  private readonly fb = inject(FormBuilder);
  private readonly route = inject(ActivatedRoute);
  private readonly router = inject(Router);

  protected readonly mustReset = this.auth.mustResetPassword();
  protected readonly nameSaving = signal(false);
  protected readonly passwordSaving = signal(false);
  protected readonly nameMessage = signal('');
  protected readonly passwordMessage = signal('');
  protected readonly nameError = signal('');
  protected readonly passwordError = signal('');

  protected readonly nameForm = this.fb.group({
    full_name: [this.auth.currentUser()?.full_name ?? '', Validators.required],
  });

  protected readonly passwordForm = this.fb.group({
    new_password: ['', [Validators.required, Validators.minLength(8)]],
    confirm_password: ['', Validators.required],
  });

  ngOnInit(): void {
    if (this.route.snapshot.queryParamMap.get('section') === 'password') {
      queueMicrotask(() => document.getElementById('account-password')?.focus());
    }
  }

  protected saveName(): void {
    if (this.nameForm.invalid) {
      this.nameForm.markAllAsTouched();
      return;
    }
    this.nameError.set('');
    this.nameMessage.set('');
    this.nameSaving.set(true);
    this.auth.updateProfile(this.nameForm.getRawValue().full_name ?? '').subscribe({
      next: () => {
        this.nameMessage.set('Name updated.');
        this.nameSaving.set(false);
      },
      error: (err: { error?: { message?: string } }) => {
        this.nameError.set(err?.error?.message ?? 'Unable to update name.');
        this.nameSaving.set(false);
      },
    });
  }

  protected savePassword(): void {
    const value = this.passwordForm.getRawValue();
    if (this.passwordForm.invalid) {
      this.passwordForm.markAllAsTouched();
      return;
    }
    if (value.new_password !== value.confirm_password) {
      this.passwordError.set('New passwords do not match.');
      return;
    }
    this.passwordError.set('');
    this.passwordMessage.set('');
    this.passwordSaving.set(true);
    this.auth.changePassword(value.new_password ?? '').subscribe({
      next: () => {
        this.passwordMessage.set('Password updated.');
        this.passwordForm.reset();
        this.passwordSaving.set(false);
        if (this.mustReset) {
          this.router.navigateByUrl('/');
        }
      },
      error: (err: { error?: { message?: string } }) => {
        this.passwordError.set(err?.error?.message ?? 'Unable to update password.');
        this.passwordSaving.set(false);
      },
    });
  }
}
