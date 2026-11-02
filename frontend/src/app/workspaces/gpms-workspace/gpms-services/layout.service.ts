import { Injectable, computed, inject, signal } from '@angular/core';
import { NavigationEnd, NavigationSkipped, NavigationStart, Router } from '@angular/router';
import { REPORTS_NAV_ITEMS } from '../../reports-workspace/reports-config/navigation.config';
import { NavItem } from '../../../shared/nav-item';
import { AuthService } from './authService.service';

/** Router state sent by sidebar links: they always open the page in its default view. */
export const SIDEBAR_NAV_STATE = { sidebarNav: true };

@Injectable({ providedIn: 'root' })
export class LayoutService {
  private readonly router = inject(Router);
  private readonly auth = inject(AuthService);

  readonly mobileOpen = signal(false);
  readonly desktopCollapsed = signal(false);
  readonly expandedGroups = signal<Record<string, boolean>>({});
  readonly expandedNested = signal<Record<string, boolean>>({});
  readonly currentUrl = signal('');
  readonly inReports = signal(false);
  /** Bumped to remount the routed page so it starts from its default view. */
  readonly pageRevision = signal(0);
  private pageActivated = false;
  readonly navItems = computed(() => {
    const allowed = (item: NavItem): NavItem | null => {
      if (item.module && !this.auth.hasModule(item.module)) {
        return null;
      }
      if (item.group === 'Configuration' && !this.auth.isAdmin()) {
        return null;
      }
      const children = (item.children || [])
        .map((child) => allowed(child))
        .filter((child): child is NavItem => !!child);
      if (item.children?.length && !children.length) {
        // A linkable parent is a page of its own, so it stays as a plain link.
        return item.linkable ? { ...item, children: undefined } : null;
      }
      return children.length ? { ...item, children } : item;
    };
    return REPORTS_NAV_ITEMS.map((item) => allowed(item)).filter((item): item is NavItem => !!item);
  });
  readonly brandTitle = computed(() => 'BMSICL Reports');
  readonly brandSub = computed(() => 'Dashboard, data and templates');

  constructor() {
    this.syncFromUrl(this.router.url);
    this.router.events.subscribe((event) => {
      if (event instanceof NavigationStart) {
        this.pageActivated = false;
      } else if (event instanceof NavigationEnd) {
        this.syncFromUrl(event.urlAfterRedirects);
        // Router reused the same page (only query params or :tab changed), so reset it.
        if (!this.pageActivated && this.isSidebarNav()) {
          this.pageRevision.update((n) => n + 1);
        }
      } else if (event instanceof NavigationSkipped && this.isSidebarNav()) {
        // Clicked the tab that is already open; the router ignores same-URL navigation.
        this.pageRevision.update((n) => n + 1);
      }
    });
  }

  /** Called by the router outlet whenever a fresh page component is created. */
  markPageActivated(): void {
    this.pageActivated = true;
  }

  private isSidebarNav(): boolean {
    return !!this.router.currentNavigation()?.extras.state?.['sidebarNav'];
  }

  private syncFromUrl(url: string): void {
    this.currentUrl.set(url.split('?')[0]);
    const reports = url.startsWith('/reports');
    this.inReports.set(reports);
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
