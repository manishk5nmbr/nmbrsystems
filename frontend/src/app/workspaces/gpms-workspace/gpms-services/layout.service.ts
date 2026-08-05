import { Injectable, signal } from '@angular/core';
import { GPMS_NAV_ITEMS } from '../gpms-config/navigation.config';

@Injectable({ providedIn: 'root' })
export class LayoutService {
  readonly mobileOpen = signal(false);
  readonly desktopCollapsed = signal(true);
  readonly expandedGroups = signal<Record<string, boolean>>({});

  readonly navItems = GPMS_NAV_ITEMS;

  toggleMenu(): void {
    if (window.innerWidth < 768) {
      this.mobileOpen.update((v) => !v);
    } else {
      this.desktopCollapsed.update((v) => !v);
    }
  }

  closeMobile(): void {
    this.mobileOpen.set(false);
  }

  toggleGroup(group: string): void {
    if (this.desktopCollapsed()) {
      return;
    }
    this.expandedGroups.update((state) => ({
      ...state,
      [group]: !state[group],
    }));
  }
}
