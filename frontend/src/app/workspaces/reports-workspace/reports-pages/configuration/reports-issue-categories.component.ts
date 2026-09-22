import { Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import Swal from 'sweetalert2';
import { Btn } from '../../../../shared/components/btn/btn';
import { PageHeader } from '../../../../shared/components/page-header/page-header';
import { Spinner } from '../../../../shared/components/spinner/spinner';
import { IssueCategory, ReportsApiService } from '../../reports-services/reports-api.service';

@Component({
  selector: 'app-reports-issue-categories',
  imports: [FormsModule, PageHeader, Btn, Spinner, RouterLink],
  templateUrl: './reports-issue-categories.component.html',
  styleUrl: './reports-agency-types.component.scss',
})
export class ReportsIssueCategoriesComponent implements OnInit {
  private readonly api = inject(ReportsApiService);
  protected readonly loading = signal(true);
  protected readonly saving = signal(false);
  protected readonly canEdit = signal(false);
  protected readonly error = signal('');
  protected readonly items = signal<IssueCategory[]>([]);
  protected readonly editingId = signal<number | null>(null);
  protected draftName = '';
  protected draftActive = true;
  protected editName = '';

  ngOnInit(): void {
    this.load();
  }

  protected load(): void {
    this.api.issueCategories().subscribe({
      next: (res) => {
        this.items.set(res.items || []);
        this.canEdit.set(!!res.can_edit);
        this.loading.set(false);
      },
      error: (err) => {
        this.loading.set(false);
        this.error.set(err?.error?.error || 'Could not load issue categories.');
      },
    });
  }

  protected add(): void {
    const name = this.draftName.trim();
    if (!name || this.saving() || !this.canEdit()) return;
    this.saving.set(true);
    this.api.saveIssueCategory({ name, is_active: this.draftActive }).subscribe({
      next: (res) => {
        this.items.update((rows) => [...rows, res.item]);
        this.draftName = '';
        this.draftActive = true;
        this.saving.set(false);
      },
      error: (err) => {
        this.saving.set(false);
        this.error.set(err?.error?.error || 'Could not add this issue category.');
      },
    });
  }

  protected startEdit(row: IssueCategory): void {
    this.editingId.set(row.id);
    this.editName = row.name;
  }

  protected cancelEdit(): void {
    this.editingId.set(null);
    this.editName = '';
  }

  protected saveEdit(row: IssueCategory): void {
    const name = this.editName.trim();
    if (!name || this.saving()) return;
    this.saving.set(true);
    this.api.updateIssueCategory(row.id, { name }).subscribe({
      next: (res) => {
        this.items.update((rows) => rows.map((item) => (item.id === row.id ? res.item : item)));
        this.saving.set(false);
        this.cancelEdit();
      },
      error: (err) => {
        this.saving.set(false);
        this.error.set(err?.error?.error || 'Could not update this issue category.');
      },
    });
  }

  protected toggleActive(row: IssueCategory, event: Event): void {
    const input = event.target as HTMLInputElement;
    this.saving.set(true);
    this.api
      .updateIssueCategory(row.id, { name: row.name, is_active: input.checked })
      .subscribe({
        next: (res) => {
          this.items.update((rows) =>
            rows.map((item) => (item.id === row.id ? res.item : item)),
          );
          this.saving.set(false);
        },
        error: (err) => {
          input.checked = row.is_active;
          this.saving.set(false);
          this.error.set(err?.error?.error || 'Could not update this issue category.');
        },
      });
  }

  protected async remove(row: IssueCategory): Promise<void> {
    if (this.saving() || row.issues) return;
    const result = await Swal.fire({
      title: `Delete ${row.name}?`,
      icon: 'warning',
      showCancelButton: true,
      confirmButtonText: 'Delete',
      confirmButtonColor: '#b42318',
    });
    if (!result.isConfirmed) return;
    this.saving.set(true);
    this.api.deleteIssueCategory(row.id).subscribe({
      next: () => {
        this.items.update((rows) => rows.filter((item) => item.id !== row.id));
        this.saving.set(false);
      },
      error: (err) => {
        this.saving.set(false);
        this.error.set(err?.error?.error || 'Could not remove this issue category.');
      },
    });
  }
}
