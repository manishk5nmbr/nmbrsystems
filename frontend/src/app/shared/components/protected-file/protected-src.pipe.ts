import { Pipe, PipeTransform, inject } from '@angular/core';
import { Observable } from 'rxjs';
import { ProtectedFileService } from './protected-file.service';

@Pipe({
  name: 'protectedSrc',
  standalone: true,
})
export class ProtectedSrcPipe implements PipeTransform {
  private readonly files = inject(ProtectedFileService);

  transform(url: string | null | undefined): Observable<string> {
    return this.files.toBlobUrl(url);
  }
}
