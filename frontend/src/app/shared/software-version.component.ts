import { ChangeDetectionStrategy, Component, inject } from '@angular/core';
import { SoftwareVersionService } from './software-version.service';

@Component({
  selector: 'app-software-version',
  template: `
    @if (softwareVersion.version(); as version) {
      <span class="software-version">Version {{ version }}</span>
    }
  `,
  styles: `
    :host {
      display: contents;
    }

    .software-version {
      color: var(--gpms-text-muted);
      font-size: 0.72rem;
      font-weight: 600;
      letter-spacing: 0.02em;
      white-space: nowrap;
    }

    :host-context(.navbar__right) .software-version {
      padding: 0.2rem 0.55rem;
      border: 1px solid var(--gpms-border);
      border-radius: 999px;
      background: var(--gpms-bg);
    }

    :host-context(.login-card) .software-version,
    :host-context(.forgetPassword-card) .software-version,
    :host-context(.resetPassword-card) .software-version {
      display: block;
      margin-top: 0.55rem;
      text-align: center;
    }
  `,
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class SoftwareVersionComponent {
  protected readonly softwareVersion = inject(SoftwareVersionService);
}
