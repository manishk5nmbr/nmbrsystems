import { AsyncPipe } from '@angular/common';
import { Component, effect, input, output, signal } from '@angular/core';
import { ProtectedSrcPipe } from '../protected-file/protected-src.pipe';
import type { SitePhoto } from './site-photo';

@Component({
  selector: 'app-photo-slideshow',
  imports: [ProtectedSrcPipe, AsyncPipe],
  template: `
    @if (photos().length) {
      <div class="overlay" (click)="closed.emit()">
        <div class="dialog" role="dialog" aria-modal="true" (click)="$event.stopPropagation()">
          <header>
            <h2>Progress photos</h2>
            <button type="button" class="ghost" (click)="closed.emit()">Close</button>
          </header>
          <div class="stage">
            <button type="button" class="nav" [disabled]="photos().length < 2" (click)="prev()">
              Prev
            </button>
            <img
              [src]="current().url | protectedSrc | async"
              [alt]="current().original_name || 'Progress photo'"
            />
            <button type="button" class="nav" [disabled]="photos().length < 2" (click)="next()">
              Next
            </button>
          </div>
          <p class="caption">{{ cursor() + 1 }} of {{ photos().length }}</p>
        </div>
      </div>
    }
  `,
  styles: `
    .overlay {
      position: fixed;
      inset: 0;
      z-index: 2100;
      display: flex;
      align-items: center;
      justify-content: center;
      padding: 1rem;
      background: rgb(15 23 42 / 0.62);
    }

    .dialog {
      width: min(52rem, 100%);
      background: #fff;
      border-radius: 16px;
      box-shadow: 0 18px 40px rgb(15 23 42 / 0.28);
      padding: 0.85rem 1rem 1rem;
    }

    header {
      display: flex;
      justify-content: space-between;
      align-items: center;
      gap: 0.75rem;
      margin-bottom: 0.65rem;
    }

    h2 {
      margin: 0;
      font-size: 1rem;
    }

    .ghost {
      border: 0;
      background: none;
      color: #1f4e79;
      font: inherit;
      font-weight: 700;
      cursor: pointer;
    }

    .stage {
      display: grid;
      grid-template-columns: auto 1fr auto;
      align-items: center;
      gap: 0.65rem;
      min-height: 18rem;
      background: #0b1220;
      border-radius: 12px;
      padding: 0.5rem;
    }

    img {
      width: 100%;
      max-height: min(70vh, 32rem);
      object-fit: contain;
      background: #000;
    }

    .nav {
      border: 0;
      background: rgb(255 255 255 / 0.12);
      color: #fff;
      font: inherit;
      font-weight: 700;
      border-radius: 8px;
      padding: 0.55rem 0.7rem;
      cursor: pointer;
    }

    .nav:disabled {
      opacity: 0.35;
      cursor: default;
    }

    .caption {
      margin: 0.7rem 0 0;
      text-align: center;
      font-size: 0.85rem;
      font-weight: 700;
      color: #475467;
    }
  `,
  host: {
    '(document:keydown.arrowleft)': 'prev()',
    '(document:keydown.arrowright)': 'next()',
    '(document:keydown.escape)': 'closed.emit()',
  },
})
export class PhotoSlideshow {
  readonly photos = input<SitePhoto[]>([]);
  readonly startIndex = input(0);
  readonly closed = output<void>();

  protected readonly cursor = signal(0);

  constructor() {
    effect(() => {
      const max = Math.max(this.photos().length - 1, 0);
      this.cursor.set(Math.min(Math.max(this.startIndex(), 0), max));
    });
  }

  protected current(): SitePhoto {
    return this.photos()[this.cursor()] || this.photos()[0];
  }

  protected prev(): void {
    const total = this.photos().length;
    if (total < 2) {
      return;
    }
    this.cursor.set((this.cursor() - 1 + total) % total);
  }

  protected next(): void {
    const total = this.photos().length;
    if (total < 2) {
      return;
    }
    this.cursor.set((this.cursor() + 1) % total);
  }
}
