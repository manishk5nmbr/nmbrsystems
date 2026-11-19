import { Component, OnInit, computed, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { PageHeader } from '../../../../shared/components/page-header/page-header';
import { Btn } from '../../../../shared/components/btn/btn';
import { Spinner } from '../../../../shared/components/spinner/spinner';
import { ReportsApiService, SoftwareSettings } from '../../reports-services/reports-api.service';

/** Edges typed as "0.5, 1, 5" -> sorted, de-duplicated numbers; null when any part is not a number > 0. */
export function parseEdges(text: string): number[] | null {
  const parts = text
    .split(/[,;\s]+/)
    .map((part) => part.trim())
    .filter(Boolean);
  const numbers = parts.map(Number);
  if (!parts.length || numbers.some((n) => !Number.isFinite(n) || n <= 0)) {
    return null;
  }
  return [...new Set(numbers)].sort((a, b) => a - b);
}

/** Bracket labels for the preview, same wording as the dashboard. */
export function bracketLabels(edges: number[]): string[] {
  if (!edges.length) {
    return [];
  }
  return [
    `< ${edges[0]}`,
    ...edges.slice(1).map((edge, i) => `${edges[i]} – ${edge}`),
    `≥ ${edges[edges.length - 1]}`,
  ];
}

@Component({
  selector: 'app-reports-amount-brackets',
  imports: [FormsModule, PageHeader, Btn, Spinner, RouterLink],
  templateUrl: './reports-amount-brackets.component.html',
  styleUrls: ['./reports-file-limits.component.scss', './reports-amount-brackets.component.scss'],
})
export class ReportsAmountBracketsComponent implements OnInit {
  private readonly api = inject(ReportsApiService);

  protected readonly loading = signal(true);
  protected readonly saving = signal(false);
  protected readonly error = signal('');
  protected readonly saved = signal('');
  protected readonly settings = signal<SoftwareSettings | null>(null);
  protected readonly edgesText = signal('');

  protected readonly preview = computed(() => {
    const edges = parseEdges(this.edgesText());
    return edges ? bracketLabels(edges) : [];
  });
  protected readonly invalid = computed(() => parseEdges(this.edgesText()) === null);

  ngOnInit(): void {
    this.api.softwareSettings().subscribe({
      next: (res) => {
        this.apply(res);
        this.loading.set(false);
      },
      error: (err) => {
        this.loading.set(false);
        this.error.set(err?.error?.error || 'Could not load amount ranges.');
      },
    });
  }

  protected resetToDefault(): void {
    this.edgesText.set((this.settings()?.default_amount_bracket_edges ?? []).join(', '));
  }

  protected save(): void {
    const edges = parseEdges(this.edgesText());
    if (this.saving() || !this.settings()?.can_edit || !edges) {
      return;
    }
    this.saving.set(true);
    this.error.set('');
    this.saved.set('');
    this.api.saveSoftwareSettings({ amount_bracket_edges: edges.map(String) }).subscribe({
      next: (res) => {
        this.apply(res);
        this.saving.set(false);
        this.saved.set('Amount ranges saved. The dashboard uses them from the next load.');
      },
      error: (err) => {
        this.saving.set(false);
        this.error.set(err?.error?.error || 'Could not save amount ranges.');
      },
    });
  }

  private apply(res: SoftwareSettings): void {
    this.settings.set(res);
    this.edgesText.set((res.amount_bracket_edges ?? []).join(', '));
  }
}
