import { ChangeDetectionStrategy, Component, inject } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { LayoutService } from '../../../workspaces/gpms-workspace/gpms-services/layout.service';
import { DistrictScopeService } from '../../../workspaces/reports-workspace/reports-services/district-scope.service';
import { SoftwareVersionComponent } from '../../../shared/software-version.component';
import { UserMenuComponent } from '../../user-menu/user-menu.component';

@Component({
  selector: 'app-navbar',
  imports: [UserMenuComponent, FormsModule, SoftwareVersionComponent],
  templateUrl: './navbar.component.html',
  styleUrl: './navbar.component.scss',
  changeDetection: ChangeDetectionStrategy.OnPush,
})
export class NavbarComponent {
  protected readonly layout = inject(LayoutService);
  protected readonly scope = inject(DistrictScopeService);

  protected onMenuClick(): void {
    this.layout.toggleMenu();
  }

  protected onDistrictChange(value: string): void {
    this.scope.setSelected(value || null);
  }
}
