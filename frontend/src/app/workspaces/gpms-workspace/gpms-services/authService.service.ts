import { Injectable } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { Router } from '@angular/router';
import { tap } from 'rxjs';

@Injectable({
  providedIn: 'root',
})

export class AuthService {
  private apiUrl = 'http://localhost:8000/api/oauth';

  constructor(private http: HttpClient, private router: Router) {}

  login(email: string, password: string) {
    return this.http
      .post<{ user: unknown }>(
        `${this.apiUrl}/login/`,
        { email, password },
        { withCredentials: true }
      )
      .pipe(
        tap((response) => {
          localStorage.setItem('user', JSON.stringify(response.user));
        })
      );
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

  private finishLogout(): void {
    localStorage.removeItem('user');
    this.router.navigateByUrl('/login');
  }

  isLoggedIn(): boolean {
    return !!localStorage.getItem('user');
  }
}
