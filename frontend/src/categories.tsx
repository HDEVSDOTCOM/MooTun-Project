import { createContext, useCallback, useContext, useMemo, useState, type ReactNode } from "react";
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

/** The categories list: the single source for pickers and category styles. */
export function useCategories(): Resource<Categories> {
  return useMe<Categories>(CATEGORIES_PATH, useContext(RevisionContext).revision);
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
