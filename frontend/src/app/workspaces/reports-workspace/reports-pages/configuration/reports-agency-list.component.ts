import { Component, OnInit, inject, signal } from '@angular/core';
import { RouterLink } from '@angular/router';
import { PageHeader } from '../../../../shared/components/page-header/page-header';
import { Btn } from '../../../../shared/components/btn/btn';
import { Spinner } from '../../../../shared/components/spinner/spinner';
import { ReportsApiService, SoftwareSettings } from '../../reports-services/reports-api.service';

@Component({
  selector: 'app-reports-agency-list',
  imports: [PageHeader, Btn, Spinner, RouterLink],
  templateUrl: './reports-agency-list.component.html',
  styleUrl: './reports-agency-list.component.scss',
})
export class ReportsAgencyListComponent implements OnInit {
  private readonly api = inject(ReportsApiService);

  protected readonly loading = signal(true);
  protected readonly saving = signal(false);
  protected readonly error = signal('');
  protected readonly saved = signal('');
  protected readonly settings = signal<SoftwareSettings | null>(null);
  protected readonly selected = signal<string[]>(['ACTIVE']);

  ngOnInit(): void {
    this.load();
  }

  protected load(): void {
    this.loading.set(true);
    this.error.set('');
    this.api.softwareSettings().subscribe({
      next: (res) => {
        this.settings.set(res);
        this.selected.set(res.tender_agency_statuses || ['ACTIVE']);
        this.loading.set(false);
      },
      error: (err) => {
        this.loading.set(false);
        this.error.set(err?.error?.error || 'Could not load agency list settings.');
      },
    });
  }

  protected enabled(value: string): boolean {
    return this.selected().includes(value);
  }

  protected toggle(value: string, required: boolean): void {
    if (required || this.saving()) {
      return;
    }
    this.saved.set('');
    this.selected.update((current) =>
      current.includes(value) ? current.filter((item) => item !== value) : [...current, value],
    );
  }

  protected save(): void {
    if (this.saving()) {
      return;
    }
    this.saving.set(true);
    this.error.set('');
    this.saved.set('');
    this.api.saveSoftwareSettings({ tender_agency_statuses: this.selected() }).subscribe({
      next: (res) => {
        this.settings.set(res);
        this.selected.set(res.tender_agency_statuses || ['ACTIVE']);
        this.saving.set(false);
        this.saved.set('Agency list settings saved.');
      },
      error: (err) => {
        this.saving.set(false);
        this.error.set(err?.error?.error || 'Could not save agency list settings.');
      },
    });
  }
}
