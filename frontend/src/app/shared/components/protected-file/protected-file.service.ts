import { Injectable, inject, signal } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { Observable, of } from 'rxjs';
import { map } from 'rxjs/operators';

export interface ProtectedPreview {
  name: string;
  blobUrl: string;
  kind: 'image' | 'pdf' | 'other' | 'error' | 'loading';
  message?: string;
}

@Injectable({ providedIn: 'root' })
export class ProtectedFileService {
  private readonly http = inject(HttpClient);
  readonly preview = signal<ProtectedPreview | null>(null);

  isLocal(url: string | null | undefined): boolean {
    return !!url && (url.startsWith('blob:') || url.startsWith('data:'));
  }

  toBlobUrl(url: string | null | undefined): Observable<string> {
    if (!url) {
      return of('');
    }
    if (this.isLocal(url)) {
      return of(url);
    }
    return this.load(url).pipe(map((item) => item.url));
  }

  open(url: string | null | undefined, name = '', event?: Event): void {
    event?.preventDefault();
    event?.stopPropagation();
    if (!url) {
      return;
    }
    if (this.isLocal(url)) {
      this.preview.set({ name: name || 'File', blobUrl: url, kind: this.kindFrom(name, '') });
      return;
    }
    this.preview.set({
      name: name || 'File',
      blobUrl: '',
      kind: 'loading',
      message: 'Opening file…',
    });
    this.load(url).subscribe({
      next: (item) => {
        if (/html|json/i.test(item.type)) {
          this.preview.set({
            name: name || 'File',
            blobUrl: '',
            kind: 'error',
            message: 'Could not open this file.',
          });
          return;
        }
        this.preview.set({
          name: name || 'File',
          blobUrl: item.url,
          kind: this.kindFrom(name, item.type),
        });
      },
      error: (err: { status?: number }) => {
        const status = err?.status;
        const message =
          status === 401
            ? 'Sign in again to open this file.'
            : status === 404
              ? 'File is missing on the server.'
              : 'Could not open this file.';
        this.preview.set({
          name: name || 'File',
          blobUrl: '',
          kind: 'error',
          message,
        });
      },
    });
  }

  close(): void {
    this.preview.set(null);
  }

  private load(url: string): Observable<{ url: string; type: string }> {
    const requestUrl = this.resolveUrl(url);
    return this.http.get(requestUrl, { responseType: 'blob', withCredentials: true }).pipe(
      map((blob) => ({ url: URL.createObjectURL(blob), type: blob.type || '' })),
    );
  }

  private resolveUrl(url: string): string {
    if (this.isLocal(url)) {
      return url;
    }
    let path = url;
    if (/^https?:\/\//i.test(url)) {
      try {
        const parsed = new URL(url);
        path = `${parsed.pathname}${parsed.search}`;
      } catch {
        return url;
      }
    } else if (!path.startsWith('/')) {
      path = `/${path}`;
    }
    if (globalThis.location?.port === '4200') {
      return `http://localhost:8000${path}`;
    }
    return path;
  }

  private kindFrom(name: string, type: string): ProtectedPreview['kind'] {
    if (type.includes('html') || type.includes('json')) {
      return 'error';
    }
    if (type.includes('pdf')) {
      return 'pdf';
    }
    if (type.startsWith('image/')) {
      return 'image';
    }
    if (/\.pdf$/i.test(name) && !type) {
      return 'pdf';
    }
    if (/\.(jpg|jpeg|png|gif|webp)$/i.test(name) && (!type || type.startsWith('image/'))) {
      return 'image';
    }
    return 'other';
  }
}
