import { ChangeDetectionStrategy, Component, inject } from '@angular/core';
import { LayoutService } from '../../../workspaces/gpms-workspace/gpms-services/layout.service';
import { UserMenuComponent } from '../../user-menu/user-menu.component';

@Component({
  selector: 'app-navbar',
  imports: [UserMenuComponent],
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
