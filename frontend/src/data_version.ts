import { createContext, useContext } from "react";

export const DataVersionContext = createContext(0);
// Bumps the version so mounted reads load again (after an add, or a category rename/delete).
export const DataBumpContext = createContext<() => void>(() => {});

// Only mounted reads using this version re-run after a successful add.
export function useDataVersion(): number {
  return useContext(DataVersionContext);
}

export function useBumpDataVersion(): () => void {
  return useContext(DataBumpContext);
}
