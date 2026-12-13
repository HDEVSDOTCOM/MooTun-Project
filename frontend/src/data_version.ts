import { createContext, useContext } from "react";

export const DataVersionContext = createContext(0);

// Only mounted reads using this version re-run after a successful add.
export function useDataVersion(): number {
  return useContext(DataVersionContext);
}
