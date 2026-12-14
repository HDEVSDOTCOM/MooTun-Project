import { createContext, useCallback, useContext, useMemo, useRef, useState, type ReactNode } from "react";
import type { Categories } from "./api";
import { buildCategoryLookup, CategoryLookupContext } from "./category_lookup";
import { useMe, type Resource } from "./session";

export const CATEGORIES_PATH = "/api/me/categories";

// Category writes (the Settings categories sheet) call refresh() so every categories read runs
// again. A transaction save does not change categories, so it never triggers a re-read here;
// the add/edit sheets read the list fresh each time they open anyway.
const RevisionContext = createContext<{ revision: number; refresh: () => void }>({ revision: 0, refresh: () => {} });

export function useRefreshCategories(): () => void {
  return useContext(RevisionContext).refresh;
}

/**
 * The categories list: the single source for pickers and category styles. While a re-read
 * loads, the last good list stays so open pickers and icons do not flicker.
 */
export function useCategories(): Resource<Categories> {
  const resource = useMe<Categories>(CATEGORIES_PATH, useContext(RevisionContext).revision);
  const kept = useRef<Categories | null>(null);
  if (resource.data) kept.current = resource.data;
  if (resource.data || resource.error || !kept.current) return resource;
  return { ...resource, data: kept.current };
}

function LookupSource({ children }: { children: ReactNode }) {
  const { data } = useCategories();
  const lookup = useMemo(() => buildCategoryLookup(data), [data]);
  return <CategoryLookupContext.Provider value={lookup}>{children}</CategoryLookupContext.Provider>;
}

/** Gives every icon below the signed-in user's category styles (name -> icon, hue). */
export function CategoryLookupProvider({ children }: { children: ReactNode }) {
  const [revision, setRevision] = useState(0);
  const refresh = useCallback(() => setRevision((value) => value + 1), []);
  const value = useMemo(() => ({ revision, refresh }), [revision, refresh]);
  return (
    <RevisionContext.Provider value={value}>
      <LookupSource>{children}</LookupSource>
    </RevisionContext.Provider>
  );
}
