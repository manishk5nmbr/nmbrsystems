import { Component, effect, inject, input, signal } from '@angular/core';
import { Spinner } from '../../../../shared/components/spinner/spinner';
import { ActivityEvent, ReportsApiService } from '../../reports-services/reports-api.service';

@Component({
  selector: 'app-project-activity-log',
  imports: [Spinner],
  styles: `
    :host {
      display: block;
    }

    h3 {
      margin: 0 0 0.65rem;
      font-size: 0.72rem;
      font-weight: 700;
      letter-spacing: 0.06em;
      text-transform: uppercase;
      color: var(--gpms-text-muted);
    }

    .edit-activity__status,
    .edit-activity__empty {
      display: flex;
      align-items: center;
      gap: 0.45rem;
      margin: 0;
      min-height: 2.5rem;
      font-size: 0.8rem;
      color: var(--gpms-text-muted);
    }

    .edit-activity__table {
      width: 100%;
      border-collapse: collapse;
      font-size: 0.78rem;
    }

    th,
    td {
      text-align: left;
      padding: 0.4rem 0.5rem 0.4rem 0;
      border-bottom: 1px solid var(--gpms-border, #eceef2);
      vertical-align: top;
    }

    th {
      font-size: 0.68rem;
      letter-spacing: 0.04em;
      text-transform: uppercase;
      color: var(--gpms-text-muted);
    }

    .clip {
      max-width: 9rem;
      overflow: hidden;
      text-overflow: ellipsis;
      white-space: nowrap;
    }

    .edit-activity__row--undone td {
      color: var(--gpms-text-muted);
      text-decoration: line-through;
    }
  `,
  template: `
    <section class="edit-activity">
      <h3>Activity on this project</h3>
      @if (loading()) {
        <div class="edit-activity__status">
          <app-spinner size="sm" />
          Loading activity…
        </div>
      } @else if (!events().length) {
        <p class="edit-activity__empty">No edits recorded for this project yet.</p>
      } @else {
        <table class="edit-activity__table">
          <thead>
            <tr>
              <th>When</th>
              <th>Who</th>
              <th>Column</th>
              <th>From</th>
              <th>To</th>
            </tr>
          </thead>
          <tbody>
            @for (event of events(); track event.id) {
              <tr [class.edit-activity__row--undone]="event.undone">
                <td>{{ formatWhen(event.created_date) }}</td>
                <td>{{ event.actor_name || '—' }}</td>
                <td>{{ event.field_label || event.field || '—' }}</td>
                <td class="clip" [title]="event.old_value">{{ event.old_value || '—' }}</td>
                <td class="clip" [title]="event.new_value">{{ event.new_value || '—' }}</td>
              </tr>
            }
          </tbody>
        </table>
      }
    </section>
  `,
})
export class ProjectActivityLog {
  private readonly api = inject(ReportsApiService);

  readonly projectId = input<number | null>(null);

  protected readonly events = signal<ActivityEvent[]>([]);
  protected readonly loading = signal(false);

  constructor() {
    effect((onCleanup) => {
      const id = this.projectId();
      if (!id) {
        this.events.set([]);
        this.loading.set(false);
        return;
      }
      this.loading.set(true);
      const sub = this.api.activity({ project_id: id, limit: 80 }).subscribe({
        next: (res) => {
          this.events.set(res.events);
          this.loading.set(false);
        },
        error: () => {
          this.events.set([]);
          this.loading.set(false);
        },
      });
      onCleanup(() => sub.unsubscribe());
    });
  }

  protected formatWhen(value: string | null): string {
    if (!value) {
      return '—';
    }
    const date = new Date(value);
    if (Number.isNaN(date.getTime())) {
      return value;
    }
    return date.toLocaleString('en-IN', { dateStyle: 'medium', timeStyle: 'short' });
  }
}
