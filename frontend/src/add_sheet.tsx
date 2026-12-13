import { createContext, useCallback, useContext, useState, type ReactNode } from "react";
import { AddSheet } from "./components/AddSheet";
import { useSession } from "./session";

type AddOptions = { type?: "expense" | "income" };
interface AddSheetControls {
  open: (options?: AddOptions) => void;
}

const AddSheetContext = createContext<AddSheetControls | null>(null);
const DataVersionContext = createContext(0);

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

// Pass to useMe for reads affected by creating a transaction; only mounted reads re-run.
export function useDataVersion(): number {
  return useContext(DataVersionContext);
}
