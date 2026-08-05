import { ChangeDetectionStrategy, Component, inject } from '@angular/core';
import { LayoutService } from '../../../workspaces/gpms-workspace/gpms-services/layout.service';

@Component({
  selector: 'app-navbar',
  templateUrl: './navbar.component.html',
  styleUrl: './navbar.component.scss',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class NavbarComponent {
  protected readonly layout = inject(LayoutService);

  protected onMenuClick(): void {
    this.layout.toggleMenu();
  }
}
