import { ChangeDetectionStrategy, Component, computed, inject } from '@angular/core';
import { RouterLink, RouterLinkActive } from '@angular/router';
import { LayoutService, SIDEBAR_NAV_STATE } from '../../gpms-services/layout.service';
import { NavItem } from '../../../../shared/nav-item';

const SIDEBAR_ICON_PATHS: Record<string, string> = {
  dashboard: 'M3 13h8V3H3v10zm0 8h8v-6H3v6zm10 0h8V11h-8v10zm0-18v6h8V3h-8z',
  list: 'M3 6h18v2H3V6zm0 5h18v2H3v-2zm0 5h18v2H3v-2z',
  info: 'M12 2C6.48 2 2 6.48 2 12s4.48 10 10 10 10-4.48 10-10S17.52 2 12 2zm1 15h-2v-6h2v6zm0-8h-2V7h2v2z',
  play: 'M8 5v14l11-7z',
  tracker:
    'M19 3H5c-1.1 0-2 .9-2 2v14c0 1.1.9 2 2 2h14c1.1 0 2-.9 2-2V5c0-1.1-.9-2-2-2zM9 17H7v-7h2v7zm4 0h-2V7h2v10zm4 0h-2v-4h2v4z',
  receipt: 'M19 3H5c-1.1 0-2 .9-2 2v14l3-2 3 2 3-2 3 2 3-2 3 2V5c0-1.1-.9-2-2-2z',
  report: 'M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8l-6-6z',
  warning: 'M1 21h22L12 2 1 21zm12-3h-2v-2h2v2zm0-4h-2v-4h2v4z',
  image: 'M21 19V5a2 2 0 0 0-2-2H5a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2z',
  folder: 'M10 4H4a2 2 0 0 0-2 2v12a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2V8a2 2 0 0 0-2-2h-8l-2-2z',
  flag: 'M14.4 6L14 4H5v17h2v-7h5.6l.4 2h7V6h-5.6z',
  chart: 'M3 13h2v8H3v-8zm4-4h2v12H7V9zm4-3h2v15h-2V6zm4 5h2v10h-2V11zm4-7h2v17h-2V4z',
  settings:
    'M19.14 12.94c.04-.31.06-.63.06-.94s-.02-.63-.06-.94l2.03-1.58a.49.49 0 0 0 .12-.62l-1.92-3.32a.5.5 0 0 0-.6-.22l-2.39.96a7.2 7.2 0 0 0-1.63-.94l-.36-2.54A.49.49 0 0 0 14 2h-4a.49.49 0 0 0-.49.42l-.36 2.54c-.59.24-1.13.56-1.63.94l-2.39-.96a.5.5 0 0 0-.6.22L2.61 8.86a.49.49 0 0 0 .12.62l2.03 1.58c-.04.31-.06.63-.06.94s.02.63.06.94l-2.03 1.58a.49.49 0 0 0-.12.62l1.92 3.32c.14.24.44.34.7.22l2.39-.96c.5.38 1.04.7 1.63.94l.36 2.54c.05.24.25.42.49.42h4c.24 0 .44-.18.49-.42l.36-2.54c.59-.24 1.13-.56 1.63-.94l2.39.96c.26.12.56.02.7-.22l1.92-3.32a.49.49 0 0 0-.12-.62l-2.03-1.58zM12 15.5A3.5 3.5 0 1 1 12 8.5a3.5 3.5 0 0 1 0 7z',
  team: 'M16 11c1.66 0 2.99-1.34 2.99-3S17.66 5 16 5c-1.66 0-3 1.34-3 3s1.34 3 3 3zm-8 0c1.66 0 2.99-1.34 2.99-3S9.66 5 8 5C6.34 5 5 6.34 5 8s1.34 3 3 3zm0 2c-2.33 0-7 1.17-7 3.5V19h14v-2.5c0-2.33-4.67-3.5-7-3.5zm8 0c-.29 0-.62.02-.97.05 1.16.84 1.97 1.97 1.97 3.45V19h6v-2.5c0-2.33-4.67-3.5-7-3.5z',
  logout: 'M10 17l5-5-5-5v3H3v4h7v3zm9-14h-7v2h7v14h-7v2h7c1.1 0 2-.9 2-2V5c0-1.1-.9-2-2-2z',
  audit:
    'M13 3a9 9 0 0 0-9 9H1l3.89 3.89.07.14L9 12H6c0-3.87 3.13-7 7-7s7 3.13 7 7-3.13 7-7 7c-1.93 0-3.68-.79-4.94-2.06l-1.42 1.42A8.954 8.954 0 0 0 13 21a9 9 0 0 0 0-18zm-1 5v5l4.28 2.54.72-1.21-3.5-2.08V8H12z',
};

@Component({
  selector: 'app-gpms-sidebar',
  imports: [RouterLink, RouterLinkActive],
  templateUrl: './gpms-sidebar.component.html',
  styleUrl: './gpms-sidebar.component.scss',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class GpmsSidebarComponent {
  protected readonly layout = inject(LayoutService);
  protected readonly sidebarNavState = SIDEBAR_NAV_STATE;
  protected iconPath(name: string): string {
    return SIDEBAR_ICON_PATHS[name] ?? SIDEBAR_ICON_PATHS['list'];
  }
  protected readonly navGroups = computed(() =>
    buildNavGroups(this.layout.navItems()).filter((section) => section.group !== 'Other systems'),
  );
  protected readonly otherItems = computed(
    () => this.layout.navItems().filter((item) => item.group === 'Other systems'),
  );
  protected readonly railItems = computed(() => flattenNavItems(this.layout.navItems()));

  protected isExactRoute(route: string): boolean {
    return route === '/reports';
  }

  protected navTrack(item: NavItem): string {
    return `${item.group ?? ''}:${item.label}:${item.route}`;
  }

  protected isNestedOpen(item: NavItem): boolean {
    return !!this.layout.expandedNested()[item.label];
  }

  protected nestedHasActive(item: NavItem): boolean {
    const url = this.layout.currentUrl();
    return (item.children ?? []).some((child) => url === child.route || url.startsWith(`${child.route}/`));
  }

  protected onGroupClick(group: string, event: Event): void {
    event.preventDefault();
    event.stopPropagation();
    this.layout.toggleGroup(group);
  }

  protected onNestedToggle(item: NavItem, event: Event): void {
    event.preventDefault();
    event.stopPropagation();
    this.layout.toggleNested(item.label);
  }

  protected closeOnNavigate(): void {
    if (window.innerWidth < 768) {
      this.layout.closeMobile();
    }
  }
}

function flattenNavItems(items: NavItem[]): NavItem[] {
  const out: NavItem[] = [];
  for (const item of items) {
    if (item.group === 'Other systems') {
      continue;
    }
    if (item.children?.length) {
      if (item.linkable) {
        out.push({ ...item, children: undefined });
      }
      out.push(...item.children);
    } else {
      out.push(item);
    }
  }
  return out;
}

function buildNavGroups(items: NavItem[]): { group: string; items: NavItem[] }[] {
  const groups = new Map<string, NavItem[]>();
  for (const item of items) {
    const group = item.group ?? 'Other';
    const list = groups.get(group) ?? [];
    list.push(item);
    groups.set(group, list);
  }
  return Array.from(groups.entries()).map(([group, groupItems]) => ({
    group,
    items: groupItems,
  }));
}
