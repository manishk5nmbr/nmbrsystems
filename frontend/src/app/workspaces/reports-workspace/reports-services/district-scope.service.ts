import { Injectable, computed, effect, inject, signal } from '@angular/core';
import { AuthService } from '../../gpms-workspace/gpms-services/authService.service';
import { AccessDistrict } from '../../gpms-workspace/gpms-models/team.model';

const STORAGE_KEY = 'rg-scope-district';

@Injectable({ providedIn: 'root' })
export class DistrictScopeService {
  private readonly auth = inject(AuthService);
  readonly selectedId = signal<number | null>(DistrictScopeService.readStored());
  readonly revision = signal(0);

  readonly districts = computed<AccessDistrict[]>(() => this.auth.access()?.districts || []);

  constructor() {
    if (!this.auth.access()) {
      this.auth.refreshSession();
    }
    effect(() => {
      const allowed = new Set(this.districts().map((row) => row.id));
      const current = this.selectedId();
      if (current != null && !allowed.has(current)) {
        this.selectedId.set(null);
        sessionStorage.removeItem(STORAGE_KEY);
      }
    });
  }

  setSelected(value: string | number | null): void {
    const id = value === null || value === '' || value === 'all' ? null : Number(value);
    this.selectedId.set(Number.isFinite(id) ? id : null);
    if (this.selectedId() == null) {
      sessionStorage.removeItem(STORAGE_KEY);
    } else {
      sessionStorage.setItem(STORAGE_KEY, String(this.selectedId()));
    }
    this.revision.update((n) => n + 1);
  }

  private static readStored(): number | null {
    const raw = sessionStorage.getItem(STORAGE_KEY);
    if (!raw) {
      return null;
    }
    const id = Number(raw);
    return Number.isFinite(id) ? id : null;
  }
}
