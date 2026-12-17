// The sheets of ตั้งค่า (accounts, categories) while the app is hidden: session.tsx then takes every
// page down, and with it the sheet and what was typed. Which sheet and editor were open, what the
// editor opened with and what it holds now wait here, in memory only, until the sheet is closed, the
// value is saved or the LINE sign-in is lost (add_sheet.tsx).
import { useEffect, useRef, useState } from "react";
import { ApiError, createRequestId, sendMe, type WriteBody } from "./api";
import { useVisit } from "./scroll";

export type SheetName = "accounts" | "categories";

interface Open {
  sheet: SheetName;
  // The visit it was opened in: another tab or page starts afresh.
  visit: string;
  // The row in the editor, "new" for a new one, null for the list.
  editing: string | null;
  form: Draft<unknown> | null;
}

export interface Draft<T> {
  start: T;
  now: T;
  // The last try to add a new row.
  sent: Sent | null;
}

interface Sent {
  id: string;
  body: WriteBody;
  // Known once its answer came. An edit of that row may have been sent since.
  row: { id: number | null } | null;
  edited: boolean;
  // The server said that this try saved nothing.
  refused: boolean;
}

let open: Open | null = null;

export function forgetSheet(): void {
  open = null;
}

const same = (a: unknown, b: unknown) => JSON.stringify(a) === JSON.stringify(b);

/**
 * Adds the new row of an editor, once (as AddSheet does): a try of unknown outcome is settled with its
 * own request_id before anything else is sent, and if it did go through, changed values edit that row.
 * False when the app was hidden between two steps: the rest waits for the next tap.
 */
export async function addOnce<T>(draft: Draft<T>, path: string, token: string, live: () => boolean,
  create: WriteBody, update: WriteBody): Promise<boolean> {
  const status = (error: unknown) => (error instanceof ApiError ? error.status : 0);
  const post = async (pair: Sent) => {
    pair.row = await sendMe<{ id: number | null }>("POST", path, token, { ...pair.body, request_id: pair.id } as WriteBody);
    if (!pair.row) throw new ApiError(500, "DATA_UNAVAILABLE");
  };
  const pair = draft.sent;
  const unchanged = pair !== null && !pair.edited && same(pair.body, create);
  if (pair && (unchanged || !pair.refused)) {
    if (!pair.row) {
      try {
        await post(pair);
      } catch (error) {
        // Only these say that the first try saved nothing, or that its row was deleted since.
        if (status(error) !== 404 && status(error) !== 422) throw error;
        if (live()) pair.refused = true;
        if (unchanged && status(error) !== 404) throw error;
      }
    }
    if (pair.row && unchanged) return true;
    if (!live()) return false;
    if (pair.row) {
      pair.edited = true;
      try {
        await sendMe("PATCH", `${path}/${pair.row.id}`, token, update);
        return true;
      } catch (error) {
        if (status(error) !== 404) throw error;
        if (!live()) return false;
      }
    }
  }
  const fresh: Sent = { id: createRequestId(), body: create, row: null, edited: false, refused: false };
  draft.sent = fresh;
  try {
    await post(fresh);
    return true;
  } catch (error) {
    if (live() && [404, 409, 422].includes(status(error))) fresh.refused = true;
    throw error;
  }
}

/** Whether the sheet is open, also after the app was hidden with it open. */
export function useSheetOpen(sheet: SheetName): [boolean, (next: boolean) => void] {
  const { id } = useVisit();
  return useState(() => open?.sheet === sheet && open.visit === id);
}

/** The editor open in the sheet, remembered with it. Null is the list. */
export function useSheetEditor(sheet: SheetName): [string | null, (next: string | null) => void] {
  const { id } = useVisit();
  const [editing, setEditing] = useState(() => (open?.sheet === sheet && open.visit === id ? open.editing : null));
  useEffect(() => {
    // An editor has recorded its own form by now (children first); keep it.
    if (open?.sheet !== sheet || open.visit !== id || open.editing !== editing) {
      open = { sheet, visit: id, editing, form: null };
    }
  }, [sheet, id, editing]);
  return [editing, setEditing];
}

/** The row in the editor. It stays the one last read while the list is read again or has lost it. */
export function useEditedRow<T>(editing: string | null, found: T | undefined): T | undefined {
  const last = useRef<{ editing: string | null; row: T } | null>(null);
  if (found !== undefined) last.current = { editing, row: found };
  return found ?? (last.current?.editing === editing ? last.current.row : undefined);
}

export interface SheetForm<T> {
  values: T;
  change: (next: Partial<T>) => void;
  unsaved: boolean;
  draft: Draft<T>;
  // Call it with the values that were saved. What was typed since stays.
  saved: (values: T) => void;
}

/** The values of one editor. An untouched one opens with the row as it is now. */
export function useSheetForm<T extends object>(sheet: SheetName, editing: string, stored: () => T): SheetForm<T> {
  const { id } = useVisit();
  const [draft] = useState<Draft<T>>(() => {
    const kept = open?.sheet === sheet && open.visit === id && open.editing === editing ? open.form as Draft<T> | null : null;
    if (kept && !same(kept.start, kept.now)) return kept;
    const start = stored();
    return { start, now: start, sent: null };
  });
  const [values, setValues] = useState(draft.now);
  useEffect(() => {
    draft.now = values;
    open = { sheet, visit: id, editing, form: draft };
  }, [sheet, id, editing, draft, values]);
  return {
    values,
    change: (next) => setValues((current) => ({ ...current, ...next })),
    unsaved: !same(draft.start, values),
    draft,
    saved: (sent) => {
      if (open?.form === draft && same(draft.now, sent)) open = null;
    },
  };
}
