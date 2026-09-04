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

  isAdmin(): boolean {
    return this.userState()?.role === 'ADMIN';
  }

  isEngineer(): boolean {
    return this.userState()?.role === 'EDITOR';
  }

  canEditProgressions(): boolean {
    return this.isAdmin() || this.isEngineer();
  }

  mustResetPassword(): boolean {
    return !!this.userState()?.must_reset_password;
  }

  canAccessGpms(): boolean {
    const user = this.userState();
    if (!user) {
      return false;
    }
    if (user.role === 'ADMIN') {
      return true;
    }
    return user.can_access_gpms !== false;
  }

  canAccessReports(): boolean {
    const user = this.userState();
    if (!user) {
      return false;
    }
    if (user.role === 'ADMIN') {
      return true;
    }
    return user.can_access_reports !== false;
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
