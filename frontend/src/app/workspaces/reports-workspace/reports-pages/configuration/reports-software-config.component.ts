import { Component, computed, signal } from '@angular/core';
import { RouterLink } from '@angular/router';
import { PageHeader } from '../../../../shared/components/page-header/page-header';
import { SOFTWARE_CONFIG_SECTIONS } from '../../reports-config/software-config.catalog';

@Component({
  selector: 'app-reports-software-config',
  imports: [PageHeader, RouterLink],
  templateUrl: './reports-software-config.component.html',
  styleUrl: './reports-software-config.component.scss',
})
export class ReportsSoftwareConfigComponent {
  protected readonly q = signal('');

  protected onSearch(event: Event): void {
    this.q.set((event.target as HTMLInputElement).value);
  }

  protected readonly filtered = computed(() => {
    const search = this.q().trim().toLowerCase();
    return SOFTWARE_CONFIG_SECTIONS.map((section) => ({
      ...section,
      items: section.items.filter((item) => {
        if (!search) {
          return true;
        }
        return [section.title, section.lead, item.title, item.summary].some((value) =>
          value.toLowerCase().includes(search),
        );
      }),
    })).filter((section) => section.items.length);
  });
}
