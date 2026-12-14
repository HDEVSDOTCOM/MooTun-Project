import { createContext, useCallback, useContext, useState, type ReactNode } from "react";
import { AddSheet, type AddPrefill } from "./components/AddSheet";
import { useSession } from "./session";
import { DataBumpContext, DataVersionContext } from "./data_version";

export { useDataVersion } from "./data_version";

type AddOptions = { type?: "expense" | "income"; prefill?: AddPrefill };
interface AddSheetControls {
  open: (options?: AddOptions) => void;
}

const AddSheetContext = createContext<AddSheetControls | null>(null);

export function AddSheetProvider({ children }: { children: ReactNode }) {
  const { phase, signal } = useSession();
  const [sheet, setSheet] = useState<(AddOptions & { signal: AbortSignal | null; instance: number }) | null>(null);
  const [version, setVersion] = useState(0);
  const bump = useCallback(() => setVersion((value) => value + 1), []);
  const open = useCallback((options: AddOptions = {}) => {
    if (phase === "ready" && !signal?.aborted) {
      setSheet((previous) => ({ ...options, signal, instance: (previous?.instance ?? 0) + 1 }));
    }
  }, [phase, signal]);

  return (
    <AddSheetContext.Provider value={{ open }}>
      <DataVersionContext.Provider value={version}>
        <DataBumpContext.Provider value={bump}>
        {children}
        {phase === "ready" && sheet && sheet.signal === signal && !signal?.aborted && (
          <AddSheet
            key={sheet.instance}
            initialType={sheet.type}
            prefill={sheet.prefill}
            onClose={() => setSheet(null)}
            onSaved={bump}
          />
        )}
        </DataBumpContext.Provider>
      </DataVersionContext.Provider>
    </AddSheetContext.Provider>
  );
}

export function useAddSheet(): AddSheetControls {
  const controls = useContext(AddSheetContext);
  if (!controls) throw new Error("useAddSheet outside AddSheetProvider");
  return controls;
}
