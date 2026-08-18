import { Component, inject, OnInit } from '@angular/core';
import { ActivatedRoute } from '@angular/router';
import { PageHeader } from '../../../../shared/components/page-header/page-header';

@Component({
  selector: 'app-placeholder-page',
  imports: [PageHeader],
  template: `
    <app-page-header [title]="title" [subtitle]="subtitle" />
    <div class="placeholder gpms-card">
      <p>{{ message }}</p>
    </div>
  `,
  styles: `
    .placeholder {
      padding: var(--gpms-space-xl);
      text-align: center;
      color: var(--gpms-text-muted);
    }
  `,
})
export class PlaceholderPageComponent implements OnInit {
  private readonly activatedRoute = inject(ActivatedRoute);

  title = 'Module';
  subtitle = 'Module coming soon';
  message = 'This section will be connected to the backend API.';

  ngOnInit(): void {
    const data = this.activatedRoute.snapshot.data;
    this.title = data['title'] ?? this.title;
    this.subtitle = data['subtitle'] ?? this.subtitle;
    this.message = data['message'] ?? this.message;
  }
}
