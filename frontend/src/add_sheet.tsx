import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { AddSheet, type AddPrefill } from "./components/AddSheet";
import { useSession } from "./session";
import { forgetSheet } from "./sheet_draft";
import { DataBumpContext, DataVersionContext } from "./data_version";

type AddOptions = { type?: "expense" | "income"; prefill?: AddPrefill };
interface AddSheetControls {
  open: (options?: AddOptions) => void;
}

const AddSheetContext = createContext<AddSheetControls | null>(null);

export function AddSheetProvider({ children }: { children: ReactNode }) {
  const { phase, signal } = useSession();
  const ready = phase === "ready" && !signal?.aborted;
  // Kept while the app is hidden or reconnecting, so the sheet comes back with what was typed.
  const [sheet, setSheet] = useState<(AddOptions & { instance: number }) | null>(null);
  const opened = useRef(0);
  const [version, setVersion] = useState(0);
  const bump = useCallback(() => setVersion((value) => value + 1), []);
  const open = useCallback((options: AddOptions = {}) => {
    if (!ready) return;
    opened.current += 1;
    setSheet({ ...options, instance: opened.current });
  }, [ready]);
  const controls = useMemo(() => ({ open }), [open]);

  // Someone else may sign in next.
  useEffect(() => {
    if (phase !== "auth") return;
    setSheet(null);
    forgetSheet();
  }, [phase]);

  return (
    <AddSheetContext.Provider value={controls}>
      <DataVersionContext.Provider value={version}>
        <DataBumpContext.Provider value={bump}>
        {children}
        {sheet && (
          <AddSheet
            key={sheet.instance}
            initialType={sheet.type}
            prefill={sheet.prefill}
            shown={ready}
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
