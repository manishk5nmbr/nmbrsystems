import { Component, OnInit, inject, signal } from '@angular/core';
import { RouterLink } from '@angular/router';
import { PageHeader } from '../../../../shared/components/page-header/page-header';
import { Btn } from '../../../../shared/components/btn/btn';
import { Spinner } from '../../../../shared/components/spinner/spinner';
import { ReportsApiService, SoftwareSettings } from '../../reports-services/reports-api.service';

@Component({
  selector: 'app-reports-presentation-logo',
  imports: [PageHeader, Btn, Spinner, RouterLink],
  templateUrl: './reports-presentation-logo.component.html',
  styleUrl: './reports-presentation-logo.component.scss',
})
export class ReportsPresentationLogoComponent implements OnInit {
  private readonly api = inject(ReportsApiService);

  protected readonly loading = signal(true);
  protected readonly saving = signal(false);
  protected readonly error = signal('');
  protected readonly saved = signal('');
  protected readonly settings = signal<SoftwareSettings | null>(null);
  protected readonly previewUrl = signal('');
  protected readonly previewName = signal('');
  private pendingDataUrl = '';
  private pendingName = '';

  ngOnInit(): void {
    this.load();
  }

  protected maxBytes(): number {
    return this.settings()?.presentation_logo_max_bytes || 800_000;
  }

  protected hasPending(): boolean {
    return !!this.pendingDataUrl;
  }

  protected load(): void {
    this.loading.set(true);
    this.error.set('');
    this.api.softwareSettings().subscribe({
      next: (res) => {
        this.settings.set(res);
        this.previewUrl.set(res.presentation_logo_data_url || '');
        this.previewName.set(res.presentation_logo_name || '');
        this.pendingDataUrl = '';
        this.pendingName = '';
        this.loading.set(false);
      },
      error: (err) => {
        this.loading.set(false);
        this.error.set(err?.error?.error || 'Could not load presentation logo settings.');
      },
    });
  }

  protected onFileSelected(event: Event): void {
    const input = event.target as HTMLInputElement;
    const file = input.files?.[0];
    if (!file) {
      return;
    }
    if (file.size > this.maxBytes()) {
      this.error.set('Logo must be 800 KB or smaller.');
      input.value = '';
      return;
    }
    const reader = new FileReader();
    reader.onload = () => {
      const result = String(reader.result || '');
      if (!result.startsWith('data:image/')) {
        this.error.set('Choose a PNG, JPG, GIF, or WebP logo.');
        return;
      }
      this.pendingDataUrl = result;
      this.pendingName = file.name;
      this.previewUrl.set(result);
      this.previewName.set(file.name);
      this.error.set('');
      this.saved.set('');
    };
    reader.readAsDataURL(file);
  }

  protected save(): void {
    if (this.saving() || !this.settings()?.can_edit) {
      return;
    }
    if (!this.pendingDataUrl) {
      this.error.set('Choose a logo image before saving.');
      return;
    }
    this.saving.set(true);
    this.error.set('');
    this.saved.set('');
    this.api
      .saveSoftwareSettings({
        presentation_logo_data_url: this.pendingDataUrl,
        presentation_logo_name: this.pendingName,
      })
      .subscribe({
        next: (res) => {
          this.settings.set(res);
          this.previewUrl.set(res.presentation_logo_data_url || '');
          this.previewName.set(res.presentation_logo_name || '');
          this.pendingDataUrl = '';
          this.pendingName = '';
          this.saving.set(false);
          this.saved.set('Default presentation logo saved.');
        },
        error: (err) => {
          this.saving.set(false);
          this.error.set(err?.error?.error || 'Could not save presentation logo.');
        },
      });
  }

  protected clear(): void {
    if (this.saving() || !this.settings()?.can_edit) {
      return;
    }
    this.saving.set(true);
    this.error.set('');
    this.saved.set('');
    this.api.saveSoftwareSettings({ clear_presentation_logo: true }).subscribe({
      next: (res) => {
        this.settings.set(res);
        this.previewUrl.set('');
        this.previewName.set('');
        this.pendingDataUrl = '';
        this.pendingName = '';
        this.saving.set(false);
        this.saved.set('Default presentation logo cleared.');
      },
      error: (err) => {
        this.saving.set(false);
        this.error.set(err?.error?.error || 'Could not clear presentation logo.');
      },
    });
  }
}
