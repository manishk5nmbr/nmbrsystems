import { Component, computed, inject } from '@angular/core';
import { RouterLink } from '@angular/router';
import { AuthService } from '../gpms-workspace/gpms-services/authService.service';

@Component({
  selector: 'app-home',
  imports: [RouterLink],
  templateUrl: './home.component.html',
  styleUrl: './home.component.scss',
})
export class HomeComponent {
  private readonly auth = inject(AuthService);

  protected readonly isAdmin = this.auth.isAdmin();
  protected readonly workspaces = computed(() => {
    if (!this.auth.canAccessReports()) {
      return [];
    }
    return [
      {
        id: 'reports',
        title: 'Reports',
        description:
          'District-wise master register and official reporting progress.',
        action: 'Open Reports',
        route: '/reports',
      },
    ];
  });
}
