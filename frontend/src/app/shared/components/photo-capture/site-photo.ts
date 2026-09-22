export interface SitePhoto {
  key: string;
  id: number | null;
  url: string;
  file?: File;
  latitude?: string;
  longitude?: string;
  address?: string;
  original_name?: string;
}

let photoKey = 0;

export function newPhotoKey(): string {
  photoKey += 1;
  return `photo-${Date.now()}-${photoKey}`;
}

export function photosFromRow(row: unknown): SitePhoto[] {
  if (!row || typeof row !== 'object') {
    return [];
  }
  const source = row as { photos?: unknown; images?: unknown };
  const items = Array.isArray(source.photos) ? source.photos : source.images;
  if (!Array.isArray(items)) {
    return [];
  }
  const photos: SitePhoto[] = [];
  for (const item of items) {
    if (!item || typeof item !== 'object') {
      continue;
    }
    const photo = item as Record<string, unknown>;
    const url = String(photo['url'] || '');
    if (!url) {
      continue;
    }
    const idRaw = photo['id'];
    photos.push({
      key: idRaw != null ? `saved-${idRaw}` : newPhotoKey(),
      id: typeof idRaw === 'number' ? idRaw : null,
      url,
      latitude: String(photo['latitude'] || ''),
      longitude: String(photo['longitude'] || ''),
      address: String(photo['address'] || ''),
      original_name: String(photo['original_name'] || ''),
    });
  }
  return photos;
}

export function revokePhotoUrl(photo: SitePhoto): void {
  if (photo.file && photo.url.startsWith('blob:')) {
    URL.revokeObjectURL(photo.url);
  }
}
