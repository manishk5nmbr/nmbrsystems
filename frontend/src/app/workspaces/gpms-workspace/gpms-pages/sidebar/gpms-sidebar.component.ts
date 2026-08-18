import { ChangeDetectionStrategy, Component, inject } from '@angular/core';
import { RouterLink, RouterLinkActive } from '@angular/router';
import { LayoutService } from '../../gpms-services/layout.service';
import { NavItem } from '../../gpms-models/project.model';

@Component({
  selector: 'app-gpms-sidebar',
  imports: [RouterLink, RouterLinkActive],
  templateUrl: './gpms-sidebar.component.html',
  styleUrl: './gpms-sidebar.component.scss',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class GpmsSidebarComponent {
  protected readonly layout = inject(LayoutService);
  protected readonly navGroups = buildNavGroups(this.layout.navItems);

  protected onGroupClick(group: string, event: Event): void {
    event.preventDefault();
    event.stopPropagation();
    this.layout.toggleGroup(group);
  }

  protected closeOnNavigate(): void {
    if (window.innerWidth < 768) {
      this.layout.closeMobile();
    }
  }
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
