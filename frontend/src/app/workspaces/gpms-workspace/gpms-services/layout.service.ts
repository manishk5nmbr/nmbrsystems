import { Injectable, computed, inject, signal } from '@angular/core';
import { NavigationEnd, Router } from '@angular/router';
import { filter } from 'rxjs';
import { REPORTS_NAV_ITEMS } from '../../reports-workspace/reports-config/navigation.config';
import { NavItem } from '../../../shared/nav-item';

@Injectable({ providedIn: 'root' })
export class LayoutService {
  private readonly router = inject(Router);

  readonly mobileOpen = signal(false);
  readonly desktopCollapsed = signal(false);
  readonly expandedGroups = signal<Record<string, boolean>>({});
  readonly expandedNested = signal<Record<string, boolean>>({});
  readonly currentUrl = signal('');
  readonly inReports = signal(false);
  readonly navItems = signal<NavItem[]>(REPORTS_NAV_ITEMS);
  readonly brandTitle = computed(() => 'BMSICL Reports');
  readonly brandSub = computed(() => 'Dashboard, data and templates');

  constructor() {
    this.syncFromUrl(this.router.url);
    this.router.events.pipe(filter((event): event is NavigationEnd => event instanceof NavigationEnd)).subscribe((event) => {
      this.syncFromUrl(event.urlAfterRedirects);
    });
  }

  private syncFromUrl(url: string): void {
    this.currentUrl.set(url.split('?')[0]);
    const reports = url.startsWith('/reports');
    this.inReports.set(reports);
    this.navItems.set(REPORTS_NAV_ITEMS);
    this.expandedGroups.update((state) => {
      const next = { ...state };
      for (const item of REPORTS_NAV_ITEMS) {
        const group = item.group;
        if (group && next[group] === undefined) {
          next[group] = true;
        }
      }
      return next;
    });
    this.expandedNested.update((state) => {
      const next = { ...state };
      for (const item of REPORTS_NAV_ITEMS) {
        if (item.children?.length && next[item.label] === undefined) {
          next[item.label] = true;
        }
      }
      return next;
    });
  }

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

  toggleNested(label: string): void {
    if (this.desktopCollapsed()) {
      return;
    }
    this.expandedNested.update((state) => ({
      ...state,
      [label]: !state[label],
    }));
  }
}
