import { Injectable, inject, signal } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { Router } from '@angular/router';
import { tap } from 'rxjs';
import { API_ORIGIN } from '../../../shared/api-origin';
import { AuthUser } from '../gpms-models/team.model';

@Injectable({
  providedIn: 'root',
})
export class AuthService {
  private readonly http = inject(HttpClient);
  private readonly router = inject(Router);
  private readonly apiUrl = `${API_ORIGIN}/api/oauth`;
  private readonly userState = signal<AuthUser | null>(AuthService.readStoredUser());

  readonly user = this.userState.asReadonly();

  constructor() {
    this.refreshSession();
  }

  refreshSession(): void {
    if (!this.userState()) {
      return;
    }
    this.http
      .get<{ user: AuthUser }>(`${this.apiUrl}/session/`, { withCredentials: true })
      .subscribe({
        next: (response) => this.persist(response.user),
        error: () => undefined,
      });
  }

  login(email: string, password: string) {
    return this.http
      .post<{ user: AuthUser }>(
        `${this.apiUrl}/login/`,
        { email, password },
        { withCredentials: true },
      )
      .pipe(tap((response) => this.persist(response.user)));
  }

  logout(): void {
    this.http.post(`${this.apiUrl}/logout/`, {}, { withCredentials: true }).subscribe({
      next: () => this.finishLogout(),
      error: () => this.finishLogout(),
    });
  }

  forgotPassword(email: string) {
    return this.http.post<{ message: string }>(`${this.apiUrl}/forgot-password/`, { email });
  }

  resetPassword(uid: string, token: string, password: string) {
    return this.http.post<{ message: string }>(`${this.apiUrl}/reset-password/`, {
      uid,
      token,
      password,
    });
  }

  updateProfile(fullName: string) {
    return this.http
      .post<{ user: AuthUser }>(
        `${this.apiUrl}/profile/`,
        { full_name: fullName },
        { withCredentials: true },
      )
      .pipe(tap((response) => this.persist(response.user)));
  }

  changePassword(newPassword: string) {
    return this.http
      .post<{ message: string; user: AuthUser }>(
        `${this.apiUrl}/change-password/`,
        { new_password: newPassword },
        { withCredentials: true },
      )
      .pipe(tap((response) => this.persist(response.user)));
  }

  currentUser(): AuthUser | null {
    return this.userState();
  }

  isLoggedIn(): boolean {
    return !!this.userState();
  }

  isSu(): boolean {
    return this.userState()?.role === 'SU';
  }

  isAdmin(): boolean {
    const role = this.userState()?.role;
    return role === 'ADMIN' || role === 'SU';
  }

  isEngineer(): boolean {
    return this.userState()?.role === 'EDITOR';
  }

  canEditProgressions(): boolean {
    return this.canEditRecords();
  }

  mustResetPassword(): boolean {
    return !!this.userState()?.must_reset_password;
  }

  canAccessGpms(): boolean {
    const user = this.userState();
    if (!user) {
      return false;
    }
    if (user.role === 'ADMIN' || user.role === 'SU') {
      return true;
    }
    return user.can_access_gpms !== false;
  }

  canAccessReports(): boolean {
    const user = this.userState();
    if (!user) {
      return false;
    }
    if (user.role === 'ADMIN' || user.role === 'SU') {
      return true;
    }
    return user.can_access_reports !== false;
  }

  access() {
    return this.userState()?.access;
  }

  hasModule(module: string): boolean {
    if (module === 'access') {
      return this.isAdmin();
    }
    if (module === 'configuration') {
      return this.isSu();
    }
    if (this.isAdmin()) {
      return true;
    }
    return (this.access()?.modules || []).includes(module);
  }

  canView(): boolean {
    if (this.isAdmin()) {
      return true;
    }
    const access = this.access();
    if (access) {
      return access.can_view !== false;
    }
    return true;
  }

  canAdd(): boolean {
    if (this.isAdmin()) {
      return true;
    }
    const access = this.access();
    if (access) {
      return access.can_add === true;
    }
    return this.isEngineer();
  }

  canEditRecords(): boolean {
    if (this.isAdmin()) {
      return true;
    }
    const access = this.access();
    if (access) {
      return access.can_edit === true;
    }
    return this.isEngineer();
  }

  canDeleteRecords(): boolean {
    if (this.isAdmin()) {
      return true;
    }
    return this.access()?.can_delete === true;
  }

  canEditCreated(created: string | null | undefined, ownerId?: number | null): boolean {
    return this.canMutateOwnRecord(created, ownerId, 'edit');
  }

  canDeleteCreated(created: string | null | undefined, ownerId?: number | null): boolean {
    return this.canMutateOwnRecord(created, ownerId, 'delete');
  }

  private canMutateOwnRecord(
    created: string | null | undefined,
    ownerId: number | null | undefined,
    operation: 'edit' | 'delete',
  ): boolean {
    if (this.isAdmin()) {
      return true;
    }
    if (operation === 'edit' && !this.canEditRecords()) {
      return false;
    }
    if (operation === 'delete' && !this.canDeleteRecords()) {
      return false;
    }
    if (this.currentUser()?.id !== ownerId) {
      return false;
    }
    const access = this.access();
    const always = operation === 'edit' ? access?.edit_always !== false : access?.delete_always !== false;
    const days = operation === 'edit' ? access?.edit_days : access?.delete_days;
    if (days === -1) {
      return false;
    }
    const start = created ? new Date(created.replace(' ', 'T')) : null;
    if (days === 0) {
      return !!start && !Number.isNaN(start.getTime()) && start.toDateString() === new Date().toDateString();
    }
    if (always || days == null) {
      return true;
    }
    if (!start || Number.isNaN(start.getTime())) {
      return false;
    }
    return Date.now() <= start.getTime() + days * 24 * 60 * 60 * 1000;
  }

  persist(user: AuthUser | null): void {
    if (user) {
      localStorage.setItem('user', JSON.stringify(user));
    } else {
      localStorage.removeItem('user');
    }
    this.userState.set(user);
  }

  private finishLogout(): void {
    this.persist(null);
    this.router.navigateByUrl('/login');
  }

  private static readStoredUser(): AuthUser | null {
    const raw = localStorage.getItem('user');
    if (!raw) {
      return null;
    }
    try {
      return JSON.parse(raw) as AuthUser;
    } catch {
      return null;
    }
  }
}
