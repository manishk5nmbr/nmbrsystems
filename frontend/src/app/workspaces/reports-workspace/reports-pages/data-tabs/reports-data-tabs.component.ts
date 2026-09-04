import { ChangeDetectionStrategy, Component } from '@angular/core';
import { RouterLink, RouterLinkActive } from '@angular/router';
import { REPORTS_DATA_TABS } from '../../reports-config/navigation.config';

@Component({
  selector: 'app-reports-data-tabs',
  imports: [RouterLink, RouterLinkActive],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <nav class="data-tabs" aria-label="Data">
      @for (tab of tabs; track tab.route) {
        <a
          class="data-tabs__link"
          [routerLink]="tab.route"
          routerLinkActive="data-tabs__link--active"
        >
          {{ tab.label }}
        </a>
      }
    </nav>
  `,
  styles: `
    :host {
      display: block;
      flex-shrink: 0;
      margin: 0 0 0.85rem;
    }

    .data-tabs {
      display: flex;
      gap: 0.4rem;
      overflow-x: auto;
      scrollbar-width: thin;
    }

    .data-tabs__link {
      flex: 0 0 auto;
      display: inline-flex;
      align-items: center;
      text-decoration: none;
      border: 1px solid var(--gpms-border);
      background: #fff;
      color: var(--gpms-text-muted);
      font-size: 0.78rem;
      font-weight: 600;
      padding: 0.4rem 0.9rem;
      border-radius: 999px;

      &:hover {
        color: var(--gpms-text);
        border-color: color-mix(in srgb, var(--gpms-primary) 40%, #fff);
        text-decoration: none;
      }

      &--active {
        color: var(--gpms-primary);
        background: color-mix(in srgb, var(--gpms-primary) 12%, #fff);
        border-color: color-mix(in srgb, var(--gpms-primary) 45%, #fff);
      }
    }
  `,
})
export class ReportsDataTabs {
  protected readonly tabs = REPORTS_DATA_TABS;
}
