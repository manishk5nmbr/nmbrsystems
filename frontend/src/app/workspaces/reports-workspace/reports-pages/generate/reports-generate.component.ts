import { Component, computed, inject, OnInit, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { ActivatedRoute } from '@angular/router';
import { PageHeader } from '../../../../shared/components/page-header/page-header';
import { Btn } from '../../../../shared/components/btn/btn';
import {
  ReportDefinition,
  ReportRun,
  ReportsApiService,
  excelFilename,
  localIsoDate,
} from '../../reports-services/reports-api.service';

@Component({
  selector: 'app-reports-generate',
  imports: [PageHeader, FormsModule, Btn],
  templateUrl: './reports-generate.component.html',
  styleUrl: './reports-generate.component.scss',
})
export class ReportsGenerateComponent implements OnInit {
  private readonly api = inject(ReportsApiService);
  private readonly route = inject(ActivatedRoute);

  protected asOnDate = localIsoDate();
  protected readonly code = signal('R1');
  protected readonly reports = signal<ReportDefinition[]>([]);
  protected readonly runs = signal<ReportRun[]>([]);
  protected readonly busy = signal('');
  protected readonly error = signal('');

  protected readonly current = computed(
    () => this.reports().find((item) => item.code === this.code()) ?? null,
  );
  protected readonly visibleRuns = computed(() =>
    this.runs().filter((run) => run.code === this.code()),
  );
  protected readonly pageTitle = computed(() => {
    const report = this.current();
    return report ? `${report.code} · ${report.name}` : this.code();
  });
  protected readonly pageSubtitle = computed(
    () => this.current()?.source || 'Filter of Project metadata as of the chosen date.',
  );

  ngOnInit(): void {
    this.route.paramMap.subscribe((params) => {
      this.code.set((params.get('code') || 'R1').toUpperCase());
    });
    this.api.definitions().subscribe({ next: (d) => this.reports.set(d.reports) });
    this.refreshRuns();
  }

  protected generate(reportCode: string): void {
    this.busy.set(reportCode);
    this.error.set('');
    this.api.generate(reportCode, this.asOnDate).subscribe({
      next: (res) => {
        this.busy.set('');
        this.refreshRuns();
        this.saveBlob(res.run);
      },
      error: (err) => {
        this.busy.set('');
        this.error.set(err?.error?.error || 'Generate failed. Import Project metadata first.');
      },
    });
  }

  protected download(run: ReportRun): void {
    this.saveBlob(run);
  }

  private refreshRuns(): void {
    this.api.runs().subscribe({ next: (res) => this.runs.set(res.runs) });
  }

  private saveBlob(run: ReportRun): void {
    this.api.download(run).subscribe({
      next: (blob) => {
        this.api.saveBlob(blob, excelFilename(run.code, run.as_on_date));
      },
    });
  }
}
