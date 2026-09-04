import { Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { Btn } from '../../../../shared/components/btn/btn';
import { Spinner } from '../../../../shared/components/spinner/spinner';
import { AuthService } from '../../../gpms-workspace/gpms-services/authService.service';
import {
  ActivityActorOption,
  ActivityEvent,
  ActivityFieldOption,
  ReportsApiService,
} from '../../reports-services/reports-api.service';

const PAGE_SIZE = 50;

@Component({
  selector: 'app-reports-activity',
  imports: [FormsModule, RouterLink, Btn, Spinner],
  templateUrl: './reports-activity.component.html',
  styleUrl: './reports-activity.component.scss',
})
export class ReportsActivityComponent implements OnInit {
  private readonly api = inject(ReportsApiService);
  private readonly auth = inject(AuthService);

  protected readonly isAdmin = this.auth.isAdmin();
  protected readonly events = signal<ActivityEvent[]>([]);
  protected readonly fields = signal<ActivityFieldOption[]>([]);
  protected readonly actors = signal<ActivityActorOption[]>([]);
  protected readonly loading = signal(false);
  protected readonly undoingId = signal<number | null>(null);
  protected readonly error = signal('');
  protected readonly count = signal(0);
  protected page = 1;
  protected q = '';
  protected source = '';
  protected field = '';
  protected actorId = '';
  protected from = '';
  protected to = '';

  ngOnInit(): void {
    this.load();
  }

  protected get pageCount(): number {
    return Math.max(1, Math.ceil(this.count() / PAGE_SIZE));
  }

  protected load(): void {
    this.loading.set(true);
    this.error.set('');
    this.api
      .activity({
        q: this.q || undefined,
        source: this.source || undefined,
        field: this.field || undefined,
        actor_id: this.actorId ? Number(this.actorId) : undefined,
        from: this.from || undefined,
        to: this.to || undefined,
        limit: PAGE_SIZE,
        offset: (this.page - 1) * PAGE_SIZE,
      })
      .subscribe({
        next: (res) => {
          this.loading.set(false);
          this.events.set(res.events);
          this.fields.set(res.fields);
          this.actors.set(res.actors || []);
          this.count.set(res.count);
        },
        error: () => {
          this.loading.set(false);
          this.error.set('Could not load activity.');
        },
      });
  }

  protected applyFilters(): void {
    this.page = 1;
    this.load();
  }

  protected clearFilters(): void {
    this.q = '';
    this.source = '';
    this.field = '';
    this.actorId = '';
    this.from = '';
    this.to = '';
    this.page = 1;
    this.load();
  }

  protected prevPage(): void {
    if (this.page <= 1) {
      return;
    }
    this.page -= 1;
    this.load();
  }

  protected nextPage(): void {
    if (this.page >= this.pageCount) {
      return;
    }
    this.page += 1;
    this.load();
  }

  protected formatWhen(value: string | null): string {
    if (!value) {
      return '';
    }
    const date = new Date(value);
    if (Number.isNaN(date.getTime())) {
      return value;
    }
    return date.toLocaleString('en-IN', { dateStyle: 'medium', timeStyle: 'short' });
  }

  protected sourceLabel(source: string): string {
    if (source === 'import') {
      return 'Import';
    }
    if (source === 'undo') {
      return 'Undo';
    }
    return 'Cell';
  }

  protected undo(event: ActivityEvent): void {
    if (!event.can_undo || this.undoingId()) {
      return;
    }
    this.undoingId.set(event.id);
    this.error.set('');
    this.api.undoActivity(event.id).subscribe({
      next: () => {
        this.undoingId.set(null);
        this.load();
      },
      error: (err) => {
        this.undoingId.set(null);
        this.error.set(err?.error?.error || 'Undo failed.');
      },
    });
  }
}
