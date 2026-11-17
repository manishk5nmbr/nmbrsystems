import Swal from 'sweetalert2';

export interface SiteFix {
  latitude: string;
  longitude: string;
  address: string;
  capturedAt: string;
  mapUrl: string;
}

export function googleMapsUrl(lat: string, lng: string): string {
  if (!lat || !lng) {
    return '';
  }
  return `https://www.google.com/maps?q=${encodeURIComponent(`${lat},${lng}`)}`;
}

export function googleMapsEmbedUrl(lat: string, lng: string): string {
  if (!lat || !lng) {
    return '';
  }
  const query = encodeURIComponent(`${lat},${lng}`);
  return `https://maps.google.com/maps?q=${query}&z=17&output=embed`;
}

export function isGeneratedMapsUrl(value: string): boolean {
  return /^https?:\/\/(www\.)?(google|maps\.google)\./i.test((value || '').trim());
}

export function parseMapCoords(value: string): { latitude: string; longitude: string } | null {
  const text = (value || '').trim();
  if (!text) {
    return null;
  }
  const q = text.match(/[?&](?:q|query|ll)=(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)/i);
  if (q) {
    return formatPair(q[1], q[2]);
  }
  const at = text.match(/@(-?\d+(?:\.\d+)?),(-?\d+(?:\.\d+)?)/);
  if (at) {
    return formatPair(at[1], at[2]);
  }
  const pair = text.match(/^(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)$/);
  if (pair) {
    return formatPair(pair[1], pair[2]);
  }
  return null;
}

function formatPair(lat: string, lng: string): { latitude: string; longitude: string } | null {
  const latitude = Number(lat);
  const longitude = Number(lng);
  if (!Number.isFinite(latitude) || !Number.isFinite(longitude)) {
    return null;
  }
  if (Math.abs(latitude) > 90 || Math.abs(longitude) > 180) {
    return null;
  }
  return { latitude: latitude.toFixed(7), longitude: longitude.toFixed(7) };
}

export function resolveMapCoords(
  latitude?: string,
  longitude?: string,
  gpsLocation?: string,
): { latitude: string; longitude: string } | null {
  const lat = (latitude || '').trim();
  const lng = (longitude || '').trim();
  if (lat && lng) {
    return { latitude: lat, longitude: lng };
  }
  return parseMapCoords(gpsLocation || '');
}

export function formatCaptureStamp(date = new Date()): string {
  return new Intl.DateTimeFormat('en-IN', {
    day: '2-digit',
    month: 'short',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
    hour12: true,
  }).format(date);
}

export async function readSiteFix(): Promise<SiteFix | null> {
  if (typeof navigator === 'undefined' || !navigator.geolocation) {
    return null;
  }
  const coords = await new Promise<GeolocationCoordinates | null>((resolve) => {
    navigator.geolocation.getCurrentPosition(
      (pos) => resolve(pos.coords),
      () => resolve(null),
      { enableHighAccuracy: true, timeout: 10000, maximumAge: 0 },
    );
  });
  if (!coords) {
    return null;
  }
  const latitude = coords.latitude.toFixed(7);
  const longitude = coords.longitude.toFixed(7);
  const address = await reverseGeocode(coords.latitude, coords.longitude);
  return {
    latitude,
    longitude,
    address,
    capturedAt: formatCaptureStamp(),
    mapUrl: googleMapsUrl(latitude, longitude),
  };
}

export function openGoogleMapDialog(lat: string, lng: string, address = ''): void {
  const mapsUrl = googleMapsUrl(lat, lng);
  const embedUrl = googleMapsEmbedUrl(lat, lng);
  if (!mapsUrl) {
    return;
  }
  void Swal.fire({
    title: address || 'Site location',
    html: `
      <iframe
        title="Google Map"
        src="${embedUrl}"
        style="width:100%;height:22rem;border:0;border-radius:8px;background:#eef1f6"
        allowfullscreen
        loading="lazy"
        referrerpolicy="no-referrer-when-downgrade"
      ></iframe>
      <p class="swal-map-meta"></p>
    `,
    width: '38rem',
    confirmButtonText: 'Close',
    confirmButtonColor: '#1f4e79',
    didOpen: (dialog: HTMLElement) => {
      const meta = dialog.querySelector('.swal-map-meta');
      if (!(meta instanceof HTMLElement)) {
        return;
      }
      meta.style.margin = '0.75rem 0 0';
      meta.style.fontSize = '0.85rem';
      meta.style.lineHeight = '1.45';
      const coords = document.createTextNode(`${lat}, ${lng}`);
      meta.appendChild(coords);
      meta.appendChild(document.createElement('br'));
      const link = document.createElement('a');
      link.href = mapsUrl;
      link.target = '_blank';
      link.rel = 'noopener noreferrer';
      link.textContent = 'Open in Google Maps';
      meta.appendChild(link);
    },
  });
}

async function reverseGeocode(lat: number, lng: number): Promise<string> {
  const url =
    `https://api.bigdatacloud.net/data/reverse-geocode-client` +
    `?latitude=${lat}&longitude=${lng}&localityLanguage=en`;
  try {
    const response = await fetch(url, { signal: AbortSignal.timeout(6000) });
    if (!response.ok) {
      return '';
    }
    const data = (await response.json()) as {
      locality?: string;
      city?: string;
      principalSubdivision?: string;
      countryName?: string;
    };
    const parts = [data.locality || data.city, data.principalSubdivision, data.countryName]
      .map((part) => (part || '').trim())
      .filter((part, index, all) => part && all.indexOf(part) === index);
    return parts.join(', ');
  } catch {
    return '';
  }
}
