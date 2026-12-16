import { createContext, useContext } from "react";

export const DataVersionContext = createContext(0);
// Call once after a write that moves money or renames what is shown: every mounted read of the
// version runs again, once. Never add a retry() of such a read for the same write.
export const DataBumpContext = createContext<() => void>(() => {});

// Only mounted reads using this version run again.
export function useDataVersion(): number {
  return useContext(DataVersionContext);
}

export function useBumpDataVersion(): () => void {
  return useContext(DataBumpContext);
}
