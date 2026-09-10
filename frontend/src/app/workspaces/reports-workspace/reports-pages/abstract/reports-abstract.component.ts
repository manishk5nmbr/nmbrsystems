import { Component, computed, inject, OnInit, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { Btn } from '../../../../shared/components/btn/btn';
import { Spinner } from '../../../../shared/components/spinner/spinner';
import {
  AbstractLegendItem,
  AbstractStatusMap,
  ReportColumn,
  ReportPreviewRow,
  ReportSheet,
  ReportsApiService,
  excelFilename,
  localIsoDate,
} from '../../reports-services/reports-api.service';

const CODE = 'ABS';
const COUNT_KEYS = new Set([
  'approved',
  'complete',
  'progress',
  'tender',
  'land_issue',
  'not_started',
  'dropped',
  'loa',
  'other',
]);
const MONEY_KEYS = new Set(['total_cost', 'unit_cost']);
const WRAP_KEYS = new Set(['name', 'other_remark']);

@Component({
  selector: 'app-reports-abstract',
  imports: [FormsModule, Btn, Spinner],
  templateUrl: './reports-abstract.component.html',
  styleUrls: ['../projects/reports-projects.component.scss', './reports-abstract.component.scss'],
})
export class ReportsAbstractComponent implements OnInit {
  private readonly api = inject(ReportsApiService);

  protected asOnDate = localIsoDate();
  protected readonly loading = signal(true);
  protected readonly error = signal('');
  protected readonly busy = signal(false);
  protected readonly title = signal('Abstract Summary');
  protected readonly how = signal('');
  protected readonly significance = signal('');
  protected readonly grouping = signal('');
  protected readonly costRule = signal('');
  protected readonly asOnRule = signal('');
  protected readonly legend = signal<AbstractLegendItem[]>([]);
  protected readonly statusMap = signal<AbstractStatusMap[]>([]);
  protected readonly costColumns = signal<ReportColumn[]>([]);
  protected readonly countColumns = signal<ReportColumn[]>([]);
  protected readonly sheets = signal<ReportSheet[]>([]);
  protected readonly allRows = signal<ReportPreviewRow[]>([]);
  protected readonly sheet = signal('PROJECTS');

  protected readonly overviewSheets = computed(() =>
    this.sheets().filter((item) => item.kind !== 'district'),
  );
  protected readonly districtSheets = computed(() =>
    this.sheets().filter((item) => item.kind === 'district'),
  );
  protected readonly activeSheet = computed(
    () => this.sheets().find((item) => item.code === this.sheet()) ?? this.sheets()[0] ?? null,
  );
  protected readonly hasCost = computed(() => this.activeSheet()?.has_cost !== false);
  protected readonly displayColumns = computed(() => {
    const cols = this.hasCost() ? this.costColumns() : this.countColumns();
    if (cols.length) {
      return cols;
    }
    return this.costColumns();
  });
  protected readonly rows = computed(() => {
    const code = this.activeSheet()?.code || this.sheet();
    return this.allRows().filter((row) => row.sheet_code === code);
  });

  ngOnInit(): void {
    this.load();
  }

  protected onAsOnChange(): void {
    if (!this.asOnDate) {
      return;
    }
    this.load();
  }

  protected selectSheet(code: string): void {
    this.sheet.set(code);
  }

  protected isTotal(row: ReportPreviewRow): boolean {
    return row.name === 'Total';
  }

  protected wrap(key: string): boolean {
    return WRAP_KEYS.has(key);
  }

  protected center(key: string): boolean {
    return key !== 'name' && key !== 'other_remark';
  }

  protected cell(row: ReportPreviewRow, key: string): string {
    const value = row[key];
    if (value === null || value === undefined || value === '') {
      return '';
    }
    if (key === 'sl_no' && this.isTotal(row)) {
      return '';
    }
    if (COUNT_KEYS.has(key) && typeof value === 'number') {
      return String(value);
    }
    if (MONEY_KEYS.has(key) && typeof value === 'number') {
      if (Number.isInteger(value)) {
        return String(value);
      }
      return value.toFixed(4).replace(/0+$/, '').replace(/\.$/, '');
    }
    return String(value);
  }

  protected download(): void {
    if (this.busy()) {
      return;
    }
    this.busy.set(true);
    this.error.set('');
    this.api.generate(CODE, this.asOnDate).subscribe({
      next: (res) => {
        this.api.download(res.run).subscribe({
          next: (blob) => {
            this.api.saveBlob(blob, excelFilename('Abstract Summary', this.asOnDate));
            this.busy.set(false);
          },
          error: () => {
            this.busy.set(false);
            this.error.set('Download failed.');
          },
        });
      },
      error: (err) => {
        this.busy.set(false);
        this.error.set(err?.error?.error || 'Generate failed. Import Project metadata first.');
      },
    });
  }

  private load(): void {
    this.loading.set(true);
    this.error.set('');
    this.api.preview(CODE, this.asOnDate).subscribe({
      next: (res) => {
        this.title.set(res.name || 'Abstract Summary');
        this.how.set(res.how || '');
        this.significance.set(res.significance || '');
        this.grouping.set(res.grouping || '');
        this.costRule.set(res.cost_rule || '');
        this.asOnRule.set(res.as_on_rule || '');
        this.legend.set(res.legend || []);
        this.statusMap.set(res.status_map || []);
        this.costColumns.set(res.columns || []);
        this.countColumns.set(res.count_columns || []);
        this.sheets.set(res.sheets || []);
        this.allRows.set(res.rows || []);
        const current = this.sheet();
        if (!res.sheets?.some((item) => item.code === current)) {
          this.sheet.set(res.sheets?.[0]?.code || 'PROJECTS');
        }
        this.loading.set(false);
      },
      error: (err) => {
        this.error.set(err?.error?.error || 'Could not load Abstract Summary from Project metadata.');
        this.loading.set(false);
      },
    });
  }
}
