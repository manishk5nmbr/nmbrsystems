import { ChangeDetectionStrategy, Component, inject } from '@angular/core';
import { LayoutService } from '../../../workspaces/gpms-workspace/gpms-services/layout.service';
import { AuthService } from '../../../workspaces/gpms-workspace/gpms-services/authService.service';

@Component({
  selector: 'app-navbar',
  templateUrl: './navbar.component.html',
  styleUrl: './navbar.component.scss',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class NavbarComponent {
  protected readonly layout = inject(LayoutService);
  private readonly authService = inject(AuthService);

  protected onMenuClick(): void {
    this.layout.toggleMenu();
  }

   logout(): void {
    this.authService.logout();
  }
}
