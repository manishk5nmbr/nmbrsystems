import { PresetSharing } from './reports-api.service';

/** Saved-report list tabs shared by Interactive Excel and Interactive PPT reports. */
export type PresetTab = 'mine' | 'global' | 'users';

type SharedPreset = PresetSharing & { created_by: string };

export interface PresetOwner {
  id: number;
  name: string;
}

/** `users` is the admin-only view of every user's reports, optionally narrowed to one owner. */
export function presetsForTab<T extends SharedPreset>(
  items: T[],
  tab: PresetTab,
  ownerId: number | null = null,
): T[] {
  if (tab === 'mine') {
    return items.filter((item) => item.is_mine);
  }
  if (tab === 'global') {
    return items.filter((item) => item.is_global);
  }
  return ownerId == null ? items : items.filter((item) => item.owner_id === ownerId);
}

export function presetOwners<T extends SharedPreset>(items: T[]): PresetOwner[] {
  const owners = new Map<number, string>();
  for (const item of items) {
    if (item.owner_id != null && !owners.has(item.owner_id)) {
      owners.set(item.owner_id, item.created_by || `User #${item.owner_id}`);
    }
  }
  return [...owners]
    .map(([id, name]) => ({ id, name }))
    .sort((a, b) => a.name.localeCompare(b.name));
}
