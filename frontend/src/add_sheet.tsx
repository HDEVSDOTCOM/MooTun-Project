import { createContext, useCallback, useContext, useState, type ReactNode } from "react";
import { AddSheet } from "./components/AddSheet";
import { useSession } from "./session";
import { DataVersionContext } from "./data_version";

export { useDataVersion } from "./data_version";

type AddOptions = { type?: "expense" | "income" };
interface AddSheetControls {
  open: (options?: AddOptions) => void;
}

const AddSheetContext = createContext<AddSheetControls | null>(null);

export function AddSheetProvider({ children }: { children: ReactNode }) {
  const { phase, signal } = useSession();
  const [sheet, setSheet] = useState<{ type: AddOptions["type"]; signal: AbortSignal | null } | null>(null);
  const [version, setVersion] = useState(0);
  const open = useCallback(({ type }: AddOptions = {}) => {
    if (phase === "ready" && !signal?.aborted) setSheet({ type, signal });
  }, [phase, signal]);

  return (
    <AddSheetContext.Provider value={{ open }}>
      <DataVersionContext.Provider value={version}>
        {children}
        {phase === "ready" && sheet && sheet.signal === signal && !signal?.aborted && (
          <AddSheet
            initialType={sheet.type}
            onClose={() => setSheet(null)}
            onSaved={() => setVersion((value) => value + 1)}
          />
        )}
      </DataVersionContext.Provider>
    </AddSheetContext.Provider>
  );
}

export function useAddSheet(): AddSheetControls {
  const controls = useContext(AddSheetContext);
  if (!controls) throw new Error("useAddSheet outside AddSheetProvider");
  return controls;
}
