import { Component, inject } from '@angular/core';
import { DomSanitizer, SafeResourceUrl } from '@angular/platform-browser';
import { ProtectedFileService } from './protected-file.service';

@Component({
  selector: 'app-file-viewer',
  template: `
    @if (files.preview(); as show) {
      <div class="overlay" (click)="files.close()">
        <div class="dialog" role="dialog" aria-modal="true" (click)="$event.stopPropagation()">
          <header>
            <h2>{{ show.name }}</h2>
            <button type="button" class="ghost" (click)="files.close()">Close</button>
          </header>
          <div class="stage">
            @if (show.kind === 'image') {
              <img [src]="show.blobUrl" [alt]="show.name" />
            } @else if (show.kind === 'pdf') {
              <iframe [src]="safe(show.blobUrl)" [title]="show.name"></iframe>
            } @else if (show.kind === 'loading') {
              <p class="file-error">{{ show.message || 'Opening file…' }}</p>
            } @else if (show.kind === 'error') {
              <p class="file-error">{{ show.message || 'Could not open this file.' }}</p>
            } @else {
              <a [href]="show.blobUrl" [download]="show.name">Download {{ show.name }}</a>
            }
          </div>
        </div>
      </div>
    }
  `,
  styles: `
    .overlay {
      position: fixed;
      inset: 0;
      z-index: 2400;
      display: flex;
      align-items: center;
      justify-content: center;
      padding: 1rem;
      background: rgb(15 23 42 / 0.62);
    }
    .dialog {
      width: min(72rem, 100%);
      height: min(90vh, 52rem);
      display: flex;
      flex-direction: column;
      background: #fff;
      border-radius: 16px;
      box-shadow: 0 18px 40px rgb(15 23 42 / 0.28);
      overflow: hidden;
    }
    header {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 1rem;
      padding: 0.75rem 1rem;
      border-bottom: 1px solid #e6ebf2;
    }
    h2 {
      margin: 0;
      font-size: 1rem;
      overflow: hidden;
      text-overflow: ellipsis;
      white-space: nowrap;
    }
    .ghost {
      border: 0;
      background: transparent;
      color: #334155;
      font: inherit;
      font-weight: 700;
      cursor: pointer;
    }
    .stage {
      flex: 1;
      min-height: 0;
      background: #0f172a;
      display: flex;
      align-items: center;
      justify-content: center;
    }
    img,
    iframe {
      width: 100%;
      height: 100%;
      border: 0;
      object-fit: contain;
    }
    a {
      color: #93c5fd;
      font-weight: 700;
    }
    .file-error {
      margin: 0;
      padding: 1rem;
      color: #fecaca;
      font-weight: 600;
      text-align: center;
    }
  `,
})
export class FileViewer {
  protected readonly files = inject(ProtectedFileService);
  private readonly sanitizer = inject(DomSanitizer);

  protected safe(url: string): SafeResourceUrl {
    return this.sanitizer.bypassSecurityTrustResourceUrl(url);
  }
}
