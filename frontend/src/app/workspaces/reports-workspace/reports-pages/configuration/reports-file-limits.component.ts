import { Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { PageHeader } from '../../../../shared/components/page-header/page-header';
import { Btn } from '../../../../shared/components/btn/btn';
import { Spinner } from '../../../../shared/components/spinner/spinner';
import { FileLimitsService } from '../../reports-services/file-limits.service';
import { ReportsApiService, SoftwareSettings } from '../../reports-services/reports-api.service';

@Component({
  selector: 'app-reports-file-limits',
  imports: [FormsModule, PageHeader, Btn, Spinner, RouterLink],
  templateUrl: './reports-file-limits.component.html',
  styleUrl: './reports-file-limits.component.scss',
})
export class ReportsFileLimitsComponent implements OnInit {
  private readonly api = inject(ReportsApiService);
  private readonly fileLimits = inject(FileLimitsService);

  protected readonly loading = signal(true);
  protected readonly saving = signal(false);
  protected readonly error = signal('');
  protected readonly saved = signal('');
  protected readonly settings = signal<SoftwareSettings | null>(null);
  protected maxImageMb = 10;
  protected maxPdfMb = 10;

  ngOnInit(): void {
    this.load();
  }

  protected minMb(): number {
    return this.settings()?.min_file_limit_mb || 1;
  }

  protected maxMb(): number {
    return this.settings()?.max_file_limit_mb || 100;
  }

  protected imageTypeLabel(): string {
    return (this.settings()?.image_types || ['.jpg']).join(', ');
  }

  protected documentTypeLabel(): string {
    return (this.settings()?.document_types || ['.pdf']).join(', ');
  }

  protected load(): void {
    this.loading.set(true);
    this.error.set('');
    this.api.softwareSettings().subscribe({
      next: (res) => {
        this.settings.set(res);
        this.maxImageMb = res.max_image_mb || 10;
        this.maxPdfMb = res.max_pdf_mb || 10;
        this.fileLimits.apply(res);
        this.loading.set(false);
      },
      error: (err) => {
        this.loading.set(false);
        this.error.set(err?.error?.error || 'Could not load file size limits.');
      },
    });
  }

  protected save(): void {
    if (this.saving() || !this.settings()?.can_edit) {
      return;
    }
    this.saving.set(true);
    this.error.set('');
    this.saved.set('');
    this.api
      .saveSoftwareSettings({
        max_image_mb: Number(this.maxImageMb),
        max_pdf_mb: Number(this.maxPdfMb),
      })
      .subscribe({
        next: (res) => {
          this.settings.set(res);
          this.maxImageMb = res.max_image_mb;
          this.maxPdfMb = res.max_pdf_mb;
          this.fileLimits.apply(res);
          this.saving.set(false);
          this.saved.set('File size limits saved.');
        },
        error: (err) => {
          this.saving.set(false);
          this.error.set(err?.error?.error || 'Could not save file size limits.');
        },
      });
  }
}
