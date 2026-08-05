import { ChangeDetectionStrategy, Component, inject } from '@angular/core';
import { RouterOutlet } from '@angular/router';
import { NavbarComponent } from '../navbar/navbar.component';
import { GpmsSidebarComponent } from '../../../workspaces/gpms-workspace/gpms-pages/sidebar/gpms-sidebar.component';
import { LayoutService } from '../../../workspaces/gpms-workspace/gpms-services/layout.service';

@Component({
  selector: 'app-internal-admin-layout',
  imports: [RouterOutlet, NavbarComponent, GpmsSidebarComponent],
  templateUrl: './internal-admin-layout.component.html',
  styleUrl: './internal-admin-layout.component.scss',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class InternalAdminLayoutComponent {
  protected readonly layout = inject(LayoutService);
}
