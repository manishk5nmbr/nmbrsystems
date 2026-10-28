import { InteractivePresetFilterItem } from './reports-api.service';

/** Setup diff helpers shared by the Interactive Excel and Interactive PPT compare dialogs. */
export type CompareState = 'same' | 'changed' | 'only-a' | 'only-b';

export interface CompareRow {
  key: string;
  label: string;
  a: string;
  b: string;
  state: CompareState;
}

export interface ListDiff<T> {
  both: T[];
  onlyA: T[];
  onlyB: T[];
  sameOrder: boolean;
}

export function compareFilters(
  a: InteractivePresetFilterItem[],
  b: InteractivePresetFilterItem[],
): CompareRow[] {
  const keyOf = (filter: InteractivePresetFilterItem) => `${filter.type}:${filter.key}`;
  const left = new Map(a.map((filter) => [keyOf(filter), filter]));
  const right = new Map(b.map((filter) => [keyOf(filter), filter]));
  return [...new Set([...left.keys(), ...right.keys()])].map((key) => {
    const fa = left.get(key);
    const fb = right.get(key);
    const state: CompareState = !fb
      ? 'only-a'
      : !fa
        ? 'only-b'
        : fa.summary === fb.summary
          ? 'same'
          : 'changed';
    return { key, label: (fa || fb)!.label, a: fa?.summary || '—', b: fb?.summary || '—', state };
  });
}

/** Which items (columns, slides) are in A, in B, or in both — keyed by `keyOf`. */
export function compareLists<T>(a: T[], b: T[], keyOf: (item: T) => string): ListDiff<T> {
  const keysA = new Set(a.map(keyOf));
  const keysB = new Set(b.map(keyOf));
  const both = a.filter((item) => keysB.has(keyOf(item)));
  const orderB = b.filter((item) => keysA.has(keyOf(item))).map(keyOf);
  return {
    both,
    onlyA: a.filter((item) => !keysB.has(keyOf(item))),
    onlyB: b.filter((item) => !keysA.has(keyOf(item))),
    sameOrder: both.every((item, index) => keyOf(item) === orderB[index]),
  };
}

export function compareLabel(item: {
  title: string;
  created_by: string;
  is_mine: boolean;
  is_global: boolean;
}): string {
  const owner = item.is_mine ? 'You' : item.created_by || 'Unknown';
  return `${item.title} · ${owner}${item.is_global ? ' · Global' : ''}`;
}
