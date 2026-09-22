import { Injectable, inject, signal } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { API_ORIGIN } from './api-origin';

@Injectable({
  providedIn: 'root',
})
export class SoftwareVersionService {
  private readonly http = inject(HttpClient);
  private readonly versionState = signal('');

  readonly version = this.versionState.asReadonly();

  constructor() {
    this.http
      .get<{ version?: string }>(`${API_ORIGIN}/api/oauth/version/`, { withCredentials: true })
      .subscribe({
        next: (response) => this.versionState.set((response.version || '').trim()),
        error: () => undefined,
      });
  }
}
