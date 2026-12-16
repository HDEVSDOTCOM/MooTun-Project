import { useId, type ReactNode } from "react";
import { useKept } from "../scroll";
import { Card } from "./ui";

/** One group of settings: its heading, then one card whose parts are divided by lines. */
export function SettingsGroup({ title, children }: { title: string; children: ReactNode }) {
  const id = useId();
  return (
    <section aria-labelledby={id}>
      <h2 id={id} className="mb-2 px-1 text-lg font-semibold">{title}</h2>
      <Card className="divide-y divide-line py-1">{children}</Card>
    </section>
  );
}

/** A part that shows more than a row: a form, or text to read before using its button. */
export const settingsPart = "py-3";
/** A part that is one row, with anything it opens below it. */
export const settingsRowPart = "py-1";

const row = "group/row -mx-2 flex min-h-11 w-[calc(100%+1rem)] cursor-pointer items-center gap-3 rounded-lg px-2 py-2 text-start transition-colors duration-100 active:bg-track disabled:cursor-default disabled:active:bg-transparent";

const paths = {
  // Opens a sheet, opens something below the row, downloads a file, writes to or goes to the user's Google Sheet.
  sheet: "m9 6 6 6-6 6",
  below: "m6 9 6 6 6-6",
  upload: "M12 15V4M7.5 8.5 12 4l4.5 4.5M5 19h14",
  outside: "M8 16 17 7M9 7h8v8",
  download: "M12 4v11m-4.5-4.5L12 15l4.5-4.5M5 19h14",
};

function RowIcon({ kind, turned = "" }: { kind: keyof typeof paths; turned?: string }) {
  return (
    <svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round"
      strokeLinejoin="round" className={`size-5 shrink-0 text-muted group-disabled/row:opacity-60 ${turned}`}>
      <path d={paths[kind]} />
    </svg>
  );
}

/** A simple action. The label is its name for a screen reader, and the help text its description. */
export function SettingsRow({ label, help, kind, expanded, disabled, onClick }: {
  label: string;
  help?: string;
  kind: keyof typeof paths;
  expanded?: boolean;
  disabled?: boolean;
  onClick: () => void;
}) {
  const id = useId();
  return (
    <button type="button" disabled={disabled} onClick={onClick} aria-expanded={expanded}
      aria-labelledby={id} aria-describedby={help ? `${id}-help` : undefined} className={row}>
      <span className="min-w-0 flex-1">
        <span id={id} className="block font-semibold group-disabled/row:opacity-60">{label}</span>
        {help && <span id={`${id}-help`} className="block text-sm text-muted">{help}</span>}
      </span>
      <RowIcon kind={kind} turned={expanded ? "rotate-180" : ""} />
    </button>
  );
}

/** Text that is folded until it is asked for, and still open after a look at the chat. */
export function SettingsFold({ name, label, children }: { name: string; label: string; children: ReactNode }) {
  const [open, setOpen] = useKept(name, false);
  return (
    <details open={open} onToggle={(event) => setOpen(event.currentTarget.open)} className={`group ${settingsRowPart}`}>
      <summary className={`${row} list-none [&::-webkit-details-marker]:hidden`}>
        <span className="min-w-0 flex-1 font-semibold">{label}</span>
        <RowIcon kind="below" turned="group-open:rotate-180" />
      </summary>
      <div className="pt-1 pb-3">{children}</div>
    </details>
  );
}
