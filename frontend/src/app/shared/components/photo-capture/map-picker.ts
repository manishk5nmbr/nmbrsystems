import Swal from 'sweetalert2';
import { googleMapsUrl } from './photo-location';

const OSM_CSS = 'https://unpkg.com/leaflet@1.9.4/dist/leaflet.css';
const OSM_JS = 'https://unpkg.com/leaflet@1.9.4/dist/leaflet.js';
const BIHAR = { lat: 25.5941, lng: 85.1376, zoom: 7 };

export interface PickedMapPoint {
  latitude: string;
  longitude: string;
  mapUrl: string;
}

interface LeafletNs {
  map: (el: HTMLElement, opts?: object) => LeafletMap;
  tileLayer: (url: string, opts?: object) => { addTo: (map: LeafletMap) => void };
  circleMarker: (latlng: LeafletLatLng, opts?: object) => LeafletMarker;
  latLng: (lat: number, lng: number) => LeafletLatLng;
}

interface LeafletMap {
  setView: (latlng: [number, number], zoom: number) => LeafletMap;
  on: (event: string, handler: (e: { latlng: LeafletLatLng }) => void) => void;
  invalidateSize: () => void;
  remove: () => void;
}

interface LeafletMarker {
  addTo: (map: LeafletMap) => LeafletMarker;
  setLatLng: (latlng: LeafletLatLng) => void;
}

interface LeafletLatLng {
  lat: number;
  lng: number;
}

let leafletLoader: Promise<LeafletNs> | null = null;
let activeMap: LeafletMap | null = null;

export async function pickMapLocation(seed?: {
  latitude?: string;
  longitude?: string;
}): Promise<PickedMapPoint | null> {
  let L: LeafletNs;
  try {
    L = await loadLeaflet();
  } catch {
    await Swal.fire({
      icon: 'error',
      title: 'Map could not load',
      text: 'Enter latitude and longitude, or try again when the network is available.',
      confirmButtonColor: '#1f4e79',
    });
    return null;
  }

  const startLat = Number.parseFloat((seed?.latitude || '').trim());
  const startLng = Number.parseFloat((seed?.longitude || '').trim());
  const hasStart = Number.isFinite(startLat) && Number.isFinite(startLng);
  const viewLat = hasStart ? startLat : BIHAR.lat;
  const viewLng = hasStart ? startLng : BIHAR.lng;
  const viewZoom = hasStart ? 16 : BIHAR.zoom;
  let picked: PickedMapPoint | null = hasStart
    ? pointFrom(startLat, startLng)
    : null;

  const result = await Swal.fire({
    title: 'Point on map',
    html: `
      <div class="rg-map-search">
        <input
          id="rg-map-search-input"
          type="search"
          placeholder="Search by place name"
          autocomplete="off"
        />
        <button type="button" id="rg-map-search-btn">Search</button>
      </div>
      <ul id="rg-map-search-results" class="rg-map-search-results" hidden></ul>
      <div id="rg-map-picker" class="rg-map-picker"></div>
      <p id="rg-map-coords" class="rg-map-coords"></p>
    `,
    width: '42rem',
    showCancelButton: true,
    confirmButtonText: 'Use this point',
    cancelButtonText: 'Cancel',
    confirmButtonColor: '#1f4e79',
    focusConfirm: false,
    didOpen: (dialog: HTMLElement) => {
      const host = dialog.querySelector('#rg-map-picker');
      const meta = dialog.querySelector('#rg-map-coords');
      const searchInput = dialog.querySelector('#rg-map-search-input');
      const searchBtn = dialog.querySelector('#rg-map-search-btn');
      const results = dialog.querySelector('#rg-map-search-results');
      if (
        !(host instanceof HTMLElement) ||
        !(meta instanceof HTMLElement) ||
        !(searchInput instanceof HTMLInputElement) ||
        !(searchBtn instanceof HTMLButtonElement) ||
        !(results instanceof HTMLElement)
      ) {
        return;
      }
      styleSearch(searchInput, searchBtn, results);
      host.style.height = '22rem';
      host.style.borderRadius = '8px';
      host.style.overflow = 'hidden';
      host.style.cursor = 'crosshair';
      meta.style.margin = '0.75rem 0 0';
      meta.style.fontSize = '0.85rem';
      meta.style.lineHeight = '1.45';
      meta.style.color = '#334155';
      writeMeta(meta, picked);

      const map = L.map(host).setView([viewLat, viewLng], viewZoom);
      L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
        maxZoom: 19,
        attribution: '&copy; OpenStreetMap',
      }).addTo(map);
      let marker: LeafletMarker | null = null;
      const place = (latlng: LeafletLatLng, zoom?: number) => {
        picked = pointFrom(latlng.lat, latlng.lng);
        writeMeta(meta, picked);
        if (zoom) {
          map.setView([latlng.lat, latlng.lng], zoom);
        }
        if (marker) {
          marker.setLatLng(latlng);
        } else {
          marker = L.circleMarker(latlng, {
            radius: 9,
            color: '#1f4e79',
            weight: 2,
            fillColor: '#1d4f91',
            fillOpacity: 0.9,
          }).addTo(map);
        }
      };
      map.on('click', (event) => place(event.latlng));
      if (hasStart) {
        place(L.latLng(viewLat, viewLng));
      }

      const runSearch = () => {
        void searchAndShow(searchInput, searchBtn, results, (hit) => {
          place(L.latLng(hit.lat, hit.lng), 16);
          results.hidden = true;
        });
      };
      searchBtn.addEventListener('click', (event) => {
        event.preventDefault();
        event.stopPropagation();
        runSearch();
      });
      searchInput.addEventListener('keydown', (event) => {
        if (event.key !== 'Enter') {
          return;
        }
        event.preventDefault();
        event.stopPropagation();
        runSearch();
      });

      requestAnimationFrame(() => map.invalidateSize());
      setTimeout(() => map.invalidateSize(), 250);
      activeMap = map;
    },
    willClose: () => {
      activeMap?.remove();
      activeMap = null;
    },
    preConfirm: () => {
      if (!picked) {
        Swal.showValidationMessage('Search a place or click the map to drop a pin.');
        return false;
      }
      return picked;
    },
  });

  if (!result.isConfirmed || !result.value) {
    return null;
  }
  return result.value as PickedMapPoint;
}

function pointFrom(lat: number, lng: number): PickedMapPoint {
  const latitude = lat.toFixed(7);
  const longitude = lng.toFixed(7);
  return {
    latitude,
    longitude,
    mapUrl: googleMapsUrl(latitude, longitude),
  };
}

function writeMeta(el: HTMLElement, point: PickedMapPoint | null): void {
  el.textContent = point
    ? `${point.latitude}, ${point.longitude}`
    : 'Search a place or click the map to drop a pin. GPS Location will get a Google Maps link.';
}

interface PlaceHit {
  lat: number;
  lng: number;
  label: string;
}

function styleSearch(
  input: HTMLInputElement,
  button: HTMLButtonElement,
  results: HTMLElement,
): void {
  const row = input.parentElement;
  if (row instanceof HTMLElement) {
    row.style.display = 'flex';
    row.style.gap = '0.5rem';
    row.style.margin = '0 0 0.6rem';
  }
  input.style.flex = '1';
  input.style.minWidth = '0';
  input.style.padding = '0.45rem 0.65rem';
  input.style.border = '1px solid #cbd5e1';
  input.style.borderRadius = '6px';
  input.style.fontSize = '0.9rem';
  button.style.flex = '0 0 auto';
  button.style.padding = '0.45rem 0.85rem';
  button.style.border = '0';
  button.style.borderRadius = '6px';
  button.style.background = '#1f4e79';
  button.style.color = '#fff';
  button.style.cursor = 'pointer';
  button.style.fontSize = '0.9rem';
  results.style.listStyle = 'none';
  results.style.margin = '0 0 0.6rem';
  results.style.padding = '0';
  results.style.maxHeight = '9rem';
  results.style.overflow = 'auto';
  results.style.border = '1px solid #e2e8f0';
  results.style.borderRadius = '6px';
  results.style.textAlign = 'left';
  results.style.background = '#fff';
}

async function searchAndShow(
  input: HTMLInputElement,
  button: HTMLButtonElement,
  list: HTMLElement,
  onPick: (hit: PlaceHit) => void,
): Promise<void> {
  const query = input.value.trim();
  if (query.length < 2) {
    Swal.showValidationMessage('Type at least 2 characters to search.');
    return;
  }
  Swal.resetValidationMessage();
  button.disabled = true;
  list.hidden = false;
  list.replaceChildren();
  const pending = document.createElement('li');
  pending.textContent = 'Searching…';
  pending.style.padding = '0.5rem 0.65rem';
  pending.style.color = '#64748b';
  list.appendChild(pending);
  try {
    const hits = await searchPlaces(query);
    fillResults(list, hits, onPick);
  } catch {
    list.replaceChildren();
    const failed = document.createElement('li');
    failed.textContent = 'Search failed. Try again, or click the map.';
    failed.style.padding = '0.5rem 0.65rem';
    failed.style.color = '#b42318';
    list.appendChild(failed);
  } finally {
    button.disabled = false;
  }
}

function fillResults(
  list: HTMLElement,
  hits: PlaceHit[],
  onPick: (hit: PlaceHit) => void,
): void {
  list.replaceChildren();
  if (!hits.length) {
    const empty = document.createElement('li');
    empty.textContent = 'No places found.';
    empty.style.padding = '0.5rem 0.65rem';
    empty.style.color = '#64748b';
    list.appendChild(empty);
    return;
  }
  for (const hit of hits) {
    const item = document.createElement('li');
    const choice = document.createElement('button');
    choice.type = 'button';
    choice.textContent = hit.label;
    choice.style.display = 'block';
    choice.style.width = '100%';
    choice.style.textAlign = 'left';
    choice.style.border = '0';
    choice.style.background = '#fff';
    choice.style.padding = '0.5rem 0.65rem';
    choice.style.cursor = 'pointer';
    choice.style.font = 'inherit';
    choice.style.color = '#1e293b';
    choice.addEventListener('mouseenter', () => {
      choice.style.background = '#eef4fb';
    });
    choice.addEventListener('mouseleave', () => {
      choice.style.background = '#fff';
    });
    choice.addEventListener('click', (event) => {
      event.preventDefault();
      event.stopPropagation();
      onPick(hit);
    });
    item.appendChild(choice);
    list.appendChild(item);
  }
}

async function searchPlaces(query: string): Promise<PlaceHit[]> {
  try {
    const hits = await searchNominatim(query);
    if (hits.length) {
      return hits;
    }
  } catch {
    /* try Photon */
  }
  return searchPhoton(query);
}

async function searchNominatim(query: string): Promise<PlaceHit[]> {
  const params = new URLSearchParams({
    format: 'jsonv2',
    q: query,
    limit: '6',
    countrycodes: 'in',
    viewbox: '83.19,24.20,88.30,27.52',
    bounded: '0',
  });
  const response = await fetch(`https://nominatim.openstreetmap.org/search?${params}`, {
    headers: { Accept: 'application/json' },
    signal: AbortSignal.timeout(8000),
  });
  if (!response.ok) {
    throw new Error('nominatim failed');
  }
  const rows = (await response.json()) as { lat?: string; lon?: string; display_name?: string }[];
  return rows
    .map((row) => ({
      lat: Number(row.lat),
      lng: Number(row.lon),
      label: (row.display_name || '').trim(),
    }))
    .filter((row) => Number.isFinite(row.lat) && Number.isFinite(row.lng) && row.label);
}

async function searchPhoton(query: string): Promise<PlaceHit[]> {
  const params = new URLSearchParams({
    q: query,
    limit: '6',
    lang: 'en',
    lat: String(BIHAR.lat),
    lon: String(BIHAR.lng),
  });
  const response = await fetch(`https://photon.komoot.io/api/?${params}`, {
    signal: AbortSignal.timeout(8000),
  });
  if (!response.ok) {
    throw new Error('photon failed');
  }
  const data = (await response.json()) as {
    features?: {
      geometry?: { coordinates?: number[] };
      properties?: { name?: string; city?: string; state?: string; country?: string };
    }[];
  };
  return (data.features || [])
    .map((feature) => {
      const coords = feature.geometry?.coordinates || [];
      const lng = Number(coords[0]);
      const lat = Number(coords[1]);
      const props = feature.properties || {};
      const label = [props.name, props.city, props.state, props.country]
        .map((part) => (part || '').trim())
        .filter((part, index, all) => part && all.indexOf(part) === index)
        .join(', ');
      return { lat, lng, label };
    })
    .filter((row) => Number.isFinite(row.lat) && Number.isFinite(row.lng) && row.label);
}

function loadLeaflet(): Promise<LeafletNs> {
  const existing = (window as Window & { L?: LeafletNs }).L;
  if (existing) {
    return Promise.resolve(existing);
  }
  if (leafletLoader) {
    return leafletLoader;
  }
  leafletLoader = new Promise((resolve, reject) => {
    const cssId = 'rg-leaflet-css';
    if (!document.getElementById(cssId)) {
      const css = document.createElement('link');
      css.id = cssId;
      css.rel = 'stylesheet';
      css.href = OSM_CSS;
      document.head.appendChild(css);
    }
    const script = document.createElement('script');
    script.src = OSM_JS;
    script.async = true;
    script.onload = () => {
      const L = (window as Window & { L?: LeafletNs }).L;
      if (!L) {
        leafletLoader = null;
        reject(new Error('Leaflet missing'));
        return;
      }
      resolve(L);
    };
    script.onerror = () => {
      leafletLoader = null;
      reject(new Error('Leaflet failed'));
    };
    document.head.appendChild(script);
  });
  return leafletLoader;
}
