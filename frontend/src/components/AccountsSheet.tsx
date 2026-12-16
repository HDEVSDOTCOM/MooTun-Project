import { useId, useLayoutEffect, useRef, useState, type FormEvent } from "react";
import { ACCOUNTS_PATH, ACCOUNT_KINDS, useAccounts } from "../accounts";
import { normalizeAmount } from "../amount";
import { ApiError, createRequestId, sendMe, type AccountBody, type AccountItem } from "../api";
import { HUE_KEYS, ICON_KEYS, isHueKey, isIconKey } from "../category_style";
import { useBumpDataVersion } from "../data_version";
import { useSession } from "../session";
import { forgetSheet, useEditedRow, useSheetEditor, useSheetForm } from "../sheet_draft";
import { Amount } from "./Amount";
import { HUE_LABELS, ICON_LABELS } from "./CategoriesSheet";
import { CategoryIcon } from "./CategoryIcon";
import { BottomSheetDialog, FieldHint, refusal, useSheetLeave, useShowRefusal, type FieldError } from "./TransactionSheetFields";
import { btnDanger, btnGhost, btnPrimary, btnSecondary, InlineError, inputBase, noticeGood, Skeleton } from "./ui";

export function AccountLine({ item }: { item: AccountItem }) {
  const look = isIconKey(item.icon) && isHueKey(item.hue) ? { icon: item.icon, hue: item.hue } : null;
  const debt = item.kind === "debt";
  return (
    <>
      <CategoryIcon category="" look={look} />
      <div className="min-w-0 flex-[1_1_4.5rem]">
        <p className="wrap-anywhere font-semibold">{item.name}</p>
        <p className={`text-xs ${debt ? "text-expense-ink" : "text-muted"}`}>
          {ACCOUNT_KINDS[item.kind]}{item.archived && " · เก็บถาวร"}
        </p>
      </div>
      <Amount kind="total" value={item.balance_baht} fit="0.875rem" className={`ms-auto text-end text-sm @max-[13.2rem]:w-full ${debt ? "text-expense-ink" : ""}`} />
    </>
  );
}

const NEW = "new";
const keyOf = (item: AccountItem) => String(item.id ?? "main");

export function AccountsSheet({ onClose }: { onClose: () => void }) {
  const accounts = useAccounts();
  const bump = useBumpDataVersion();
  const [editing, setEditing] = useSheetEditor("accounts");
  const [unsaved, setUnsaved] = useState(false);
  const [status, setStatus] = useState("");
  const body = useRef<HTMLDivElement>(null);
  const busy = useRef(false);
  const items = accounts.data?.items;
  const row = useEditedRow(editing, items?.find((one) => keyOf(one) === editing));
  const item = editing === NEW ? null : row;
  // Back in the app, the row is read again before its editor can open.
  const waiting = editing !== null && editing !== NEW && !row && !items;
  const editor = editing !== null && item !== undefined;

  useLayoutEffect(() => {
    const sheet = body.current?.closest<HTMLElement>('[role="dialog"]');
    if (sheet) sheet.scrollTop = 0;
    sheet?.querySelector("h2")?.focus();
  }, [editor]);

  return (
    <BottomSheetDialog title={editing === NEW ? "เพิ่มบัญชี" : editor || waiting ? "แก้ไขบัญชี" : "จัดการบัญชี"}
      unsaved={editor && unsaved}
      onClose={() => { if (!busy.current) onClose(); }}
      // Hiding the app takes the sheet down to be opened again; any other end forgets it.
      onUnmount={() => { if (!document.hidden) forgetSheet(); }}>
      <div ref={body}>
        {editor ? (
          <AccountEditor key={editing} editing={editing} item={item} busy={busy} onUnsaved={setUnsaved}
            onCancel={() => setEditing(null)} onDone={(message) => {
              setStatus(message);
              setEditing(null);
              bump();
            }} />
        ) : (
          <div className="space-y-3">
            {status && <p role="status" className={noticeGood}>{status}</p>}
            {accounts.error && <InlineError onRetry={accounts.retry} />}
            {accounts.loading && <Skeleton className="h-28" />}
            {/* Not tappable while read again: the editor sends the whole account back, so opening it
                on the old values would undo the change just saved. */}
            <ul inert={accounts.refreshing} aria-busy={accounts.refreshing || undefined} className="@container divide-y divide-line">
              {items?.map((one) => (
                <li key={keyOf(one)}>
                  <button type="button" onClick={() => setEditing(keyOf(one))}
                    className="flex min-h-14 w-full items-center flex-wrap gap-x-2.5 rounded-lg py-3 text-left transition-colors duration-100 hover:bg-inset active:bg-track">
                    <AccountLine item={one} />
                  </button>
                </li>
              ))}
            </ul>
            {!waiting && <button type="button" onClick={() => setEditing(NEW)} className={`${btnPrimary} w-full`}>เพิ่มบัญชี</button>}
          </div>
        )}
      </div>
    </BottomSheetDialog>
  );
}

type Action = "save" | "archive" | "delete";
const FAILED: Record<Action, string> = {
  save: "บันทึกบัญชีไม่สำเร็จ กรุณาลองอีกครั้ง",
  archive: "บันทึกบัญชีไม่สำเร็จ กรุณาลองอีกครั้ง",
  delete: "ลบบัญชีไม่สำเร็จ กรุณาลองอีกครั้ง",
};
const FIELDS = ["name", "kind", "icon", "hue", "opening_balance_baht"];

function AccountEditor({ editing, item, busy, onUnsaved, onCancel, onDone }: {
  editing: string;
  item: AccountItem | null;
  busy: { current: boolean };
  onUnsaved: (unsaved: boolean) => void;
  onCancel: () => void;
  onDone: (message: string) => void;
}) {
  const { token, requireAuth } = useSession();
  const leave = useSheetLeave();
  const form = useSheetForm("accounts", editing, () => ({
    name: item?.name ?? "", kind: item?.kind ?? "cash", icon: item?.icon ?? "other", hue: item?.hue ?? "violet",
    opening: item?.opening_balance_baht ?? "0",
  }));
  const { name, kind, icon, hue, opening } = form.values;
  const [field, setField] = useState<FieldError | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [sending, setSending] = useState<Action | null>(null);
  const [confirm, setConfirm] = useState(false);
  const element = useRef<HTMLFormElement>(null);
  const id = useId();
  const path = item ? `${ACCOUNTS_PATH}/${item.id ?? "main"}` : ACCOUNTS_PATH;
  const unsaved = form.unsaved && !sending;

  useLayoutEffect(() => onUnsaved(unsaved), [onUnsaved, unsaved]);
  useShowRefusal(element, field);

  const run = async (action: Action, draft?: AccountBody) => {
    if (!token || busy.current) return;
    const typed = form.values;
    busy.current = true;
    setSending(action);
    setError(null);
    setField(null);
    try {
      if (action === "delete") {
        const result = await sendMe<{ archived: boolean }>("DELETE", path, token, { confirm: true });
        form.saved(typed);
        onDone(result?.archived ? "เก็บบัญชีถาวรเรียบร้อยแล้ว" : "ลบบัญชีเรียบร้อยแล้ว");
      } else if (action === "archive" && item) {
        await sendMe("PATCH", path, token, {
          name: item.name, kind: item.kind, icon: item.icon, hue: item.hue,
          opening_balance_baht: item.opening_balance_baht, archived: !item.archived,
        });
        form.saved(typed);
        onDone(item.archived ? "เปิดใช้บัญชีอีกครั้งเรียบร้อยแล้ว" : "เก็บบัญชีถาวรเรียบร้อยแล้ว");
      } else if (draft) {
        const signature = JSON.stringify(draft);
        // Kept with the draft: a new account whose answer was lost while the app was hidden is sent
        // again with its own id, and stays one account.
        if (!item && form.draft.sent?.signature !== signature) form.draft.sent = { signature, id: createRequestId() };
        const body = !item && form.draft.sent ? { ...draft, request_id: form.draft.sent.id } : draft;
        await sendMe(item ? "PATCH" : "POST", path, token, body);
        form.saved(typed);
        onDone("บันทึกบัญชีเรียบร้อยแล้ว");
      }
    } catch (reason) {
      if (reason instanceof ApiError && reason.status === 401) requireAuth();
      else if (reason instanceof ApiError && reason.field && reason.detail) {
        setField({ field: FIELDS.includes(reason.field) ? reason.field : "form", message: reason.detail });
      } else setError((reason instanceof ApiError && reason.detail) || FAILED[action]);
    } finally {
      busy.current = false;
      setSending(null);
    }
  };

  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const balance = normalizeAmount(opening, true);
    if (!name.trim()) { setField({ field: "name", message: "กรุณากรอกชื่อบัญชี" }); return; }
    if (!balance.ok) { setField({ field: "opening_balance_baht", message: balance.error }); return; }
    void run("save", { name: name.trim(), kind, icon, hue, opening_balance_baht: balance.value });
  };

  const change = (next: Partial<typeof form.values>, key: string) => {
    form.change(next);
    if (field?.field === key) setField(null);
  };
  const message = (key: string) => (field?.field === key ? field.message : null);
  const props = (key: string) => refusal(`${id}-${key}`, message(key));
  const hint = (key: string) => <FieldHint id={`${id}-${key}-hint`} message={message(key)} />;
  const input = (key: string) => `mt-1 ${inputBase}${message(key) ? " border-negative" : ""}`;
  return (
    <form ref={element} onSubmit={submit} className="space-y-4" noValidate>
      <fieldset disabled={sending !== null} className="min-w-0 space-y-4">
        <div>
          <label htmlFor={`${id}-name`} className="text-sm text-muted">ชื่อบัญชี</label>
          <input {...props("name")} className={input("name")} value={name} maxLength={40}
            autoComplete="off" readOnly={item?.is_main} onChange={(event) => change({ name: event.target.value }, "name")} />
          {hint("name")}
        </div>
        <div>
          <label htmlFor={`${id}-kind`} className="text-sm text-muted">ประเภทบัญชี</label>
          <select {...props("kind")} disabled={item?.is_main} className={input("kind")} value={kind}
            onChange={(event) => change({ kind: event.target.value as AccountBody["kind"] }, "kind")}>
            {Object.entries(ACCOUNT_KINDS).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
          </select>
          {hint("kind")}
        </div>
        <div>
          <label htmlFor={`${id}-opening_balance_baht`} className="text-sm text-muted">ยอดเริ่มต้น (บาท)</label>
          <input {...props("opening_balance_baht")} className={`tabular-nums ${input("opening_balance_baht")}`} value={opening} autoComplete="off"
            inputMode={kind === "debt" ? "text" : "decimal"}
            onChange={(event) => change({ opening: event.target.value }, "opening_balance_baht")} />
          {kind === "debt" && <p className="mt-1 text-xs text-muted">กรุณาระบุยอดหนี้เป็นจำนวนติดลบ เช่น −500</p>}
          {hint("opening_balance_baht")}
        </div>
        <div className="flex items-end gap-2">
          <div className="mb-1"><CategoryIcon category="" look={isIconKey(icon) && isHueKey(hue) ? { icon, hue } : null} /></div>
          {/* One below the other when a large font leaves no room for the colour names. */}
          <div className="grid min-w-0 flex-1 grid-cols-[repeat(auto-fit,minmax(min(100%,6.75rem),1fr))] gap-2">
            <div className="min-w-0">
              <label htmlFor={`${id}-icon`} className="text-sm text-muted">ไอคอน</label>
              <select {...props("icon")} className={input("icon")} value={icon} onChange={(event) => change({ icon: event.target.value }, "icon")}>
                {ICON_KEYS.map((key) => <option key={key} value={key}>{ICON_LABELS[key]}</option>)}
              </select>
              {hint("icon")}
            </div>
            <div className="min-w-0">
              <label htmlFor={`${id}-hue`} className="text-sm text-muted">สี</label>
              <select {...props("hue")} className={input("hue")} value={hue} onChange={(event) => change({ hue: event.target.value }, "hue")}>
                {HUE_KEYS.map((key) => <option key={key} value={key}>{HUE_LABELS[key]}</option>)}
              </select>
              {hint("hue")}
            </div>
          </div>
        </div>
        {hint("form")}
        {error && <InlineError message={error} />}
        <div className="flex gap-2">
          <button type="button" onClick={() => leave(onCancel)} className={`${btnSecondary} flex-1`}>กลับ</button>
          <button type="submit" className={`${btnPrimary} flex-1`}>{sending === "save" ? "กำลังบันทึก…" : "บันทึกบัญชี"}</button>
        </div>
      </fieldset>
      {item && !item.is_main && (
        <div className="space-y-2 border-t border-line pt-2">
          {confirm ? (
            <>
              <p className="text-sm text-muted">บัญชีที่มีรายการจะถูกเก็บถาวรและยังสามารถดูประวัติได้</p>
              <div className="flex flex-wrap gap-2">
                <button type="button" className={btnDanger} disabled={sending !== null} onClick={() => void run("delete")}>
                  {sending === "delete" ? "กำลังลบ…" : "ยืนยันการลบ"}
                </button>
                <button type="button" className={btnGhost} disabled={sending !== null} onClick={() => setConfirm(false)}>ยกเลิก</button>
              </div>
            </>
          ) : (
            <div className="flex flex-wrap gap-1">
              {/* It keeps the account as it was saved, so what was typed here would be lost. */}
              <button type="button" className={btnGhost} disabled={sending !== null} onClick={() => leave(() => void run("archive"))}>
                {sending === "archive" ? "กำลังบันทึก…" : item.archived ? "เปิดใช้บัญชีอีกครั้ง" : "เก็บถาวร"}
              </button>
              <button type="button" className={`${btnGhost} text-expense-ink`} disabled={sending !== null}
                onClick={() => setConfirm(true)}>ลบบัญชี</button>
            </div>
          )}
        </div>
      )}
    </form>
  );
}
