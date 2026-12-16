import { useId, useLayoutEffect, useRef, useState, type FormEvent } from "react";
import { ACCOUNTS_PATH, ACCOUNT_KINDS, useAccounts } from "../accounts";
import { normalizeAmount } from "../amount";
import { ApiError, createRequestId, sendMe, type AccountBody, type AccountItem } from "../api";
import { HUE_KEYS, ICON_KEYS, isHueKey, isIconKey } from "../category_style";
import { useBumpDataVersion } from "../data_version";
import { baht, isNegative } from "../money";
import { useSession } from "../session";
import { HUE_LABELS, ICON_LABELS } from "./CategoriesSheet";
import { CategoryIcon } from "./CategoryIcon";
import { BottomSheetDialog, FieldHint, type FieldError } from "./TransactionSheetFields";
import { btnDanger, btnGhost, btnPrimary, btnSecondary, InlineError, inputBase, noticeGood, Skeleton } from "./ui";

export function AccountLine({ item }: { item: AccountItem }) {
  const look = isIconKey(item.icon) && isHueKey(item.hue) ? { icon: item.icon, hue: item.hue } : null;
  const debt = item.kind === "debt";
  const negative = isNegative(item.balance_baht);
  return (
    <>
      <CategoryIcon category="" look={look} />
      <div className="min-w-0 flex-1">
        <p className="break-words font-semibold">{item.name}</p>
        <p className={`text-xs ${debt ? "text-expense-ink" : "text-muted"}`}>
          {ACCOUNT_KINDS[item.kind]}{item.archived && " · เก็บถาวร"}
        </p>
      </div>
      <span className={`max-w-[52%] break-words text-end text-sm font-bold tabular-nums ${debt || negative ? "text-expense-ink" : "text-ink"}`}>
        {baht(item.balance_baht)}
      </span>
    </>
  );
}

export function AccountsSheet({ onClose }: { onClose: () => void }) {
  const accounts = useAccounts();
  const bump = useBumpDataVersion();
  const [editing, setEditing] = useState<AccountItem | null | undefined>();
  const [status, setStatus] = useState("");
  const body = useRef<HTMLDivElement>(null);
  const busy = useRef(false);

  useLayoutEffect(() => {
    const sheet = body.current?.closest<HTMLElement>('[role="dialog"]');
    if (sheet) sheet.scrollTop = 0;
    sheet?.querySelector("h2")?.focus();
  }, [editing]);

  return (
    <BottomSheetDialog title={editing ? "แก้ไขบัญชี" : editing === null ? "เพิ่มบัญชี" : "จัดการบัญชี"}
      onClose={() => { if (!busy.current) onClose(); }}>
      <div ref={body}>
        {editing !== undefined ? (
          <AccountEditor item={editing} busy={busy} onCancel={() => setEditing(undefined)} onDone={(message) => {
            setStatus(message);
            setEditing(undefined);
            bump();
          }} />
        ) : (
          <div className="space-y-3">
            {status && <p role="status" className={noticeGood}>{status}</p>}
            {accounts.error && <InlineError onRetry={accounts.retry} />}
            {accounts.loading && <Skeleton className="h-28" />}
            {/* Not tappable while read again: the editor sends the whole account back, so opening it
                on the old values would undo the change just saved. */}
            <ul inert={accounts.refreshing} aria-busy={accounts.refreshing || undefined} className="divide-y divide-line">
              {accounts.data?.items?.map((item) => (
                <li key={item.id ?? "main"}>
                  <button type="button" onClick={() => setEditing(item)}
                    className="flex min-h-14 w-full items-center gap-2.5 rounded-lg py-3 text-left transition-colors duration-100 hover:bg-inset active:bg-track">
                    <AccountLine item={item} />
                  </button>
                </li>
              ))}
            </ul>
            <button type="button" onClick={() => setEditing(null)} className={`${btnPrimary} w-full`}>เพิ่มบัญชี</button>
          </div>
        )}
      </div>
    </BottomSheetDialog>
  );
}

function AccountEditor({ item, busy, onCancel, onDone }: {
  item: AccountItem | null;
  busy: { current: boolean };
  onCancel: () => void;
  onDone: (message: string) => void;
}) {
  const { token, requireAuth } = useSession();
  const [name, setName] = useState(item?.name ?? "");
  const [kind, setKind] = useState(item?.kind ?? "cash");
  const [icon, setIcon] = useState(item?.icon ?? "other");
  const [hue, setHue] = useState(item?.hue ?? "violet");
  const [opening, setOpening] = useState(item?.opening_balance_baht ?? "0");
  const [field, setField] = useState<FieldError | null>(null);
  const [error, setError] = useState(false);
  const [sending, setSending] = useState(false);
  const [confirm, setConfirm] = useState(false);
  const pending = useRef<{ signature: string; id: string } | null>(null);
  const id = useId();
  const path = item ? `${ACCOUNTS_PATH}/${item.id ?? "main"}` : ACCOUNTS_PATH;

  const run = async (action: "save" | "archive" | "delete", draft?: AccountBody) => {
    if (!token || busy.current) return;
    busy.current = true;
    setSending(true);
    setError(false);
    setField(null);
    try {
      if (action === "delete") {
        const result = await sendMe<{ archived: boolean }>("DELETE", path, token, { confirm: true });
        onDone(result?.archived ? "เก็บบัญชีถาวรเรียบร้อยแล้ว" : "ลบบัญชีเรียบร้อยแล้ว");
      } else if (action === "archive" && item) {
        await sendMe("PATCH", path, token, {
          name: item.name, kind: item.kind, icon: item.icon, hue: item.hue,
          opening_balance_baht: item.opening_balance_baht, archived: !item.archived,
        });
        onDone(item.archived ? "เปิดใช้บัญชีอีกครั้งเรียบร้อยแล้ว" : "เก็บบัญชีถาวรเรียบร้อยแล้ว");
      } else if (draft) {
        const signature = JSON.stringify(draft);
        if (!item && pending.current?.signature !== signature) pending.current = { signature, id: createRequestId() };
        const body = !item && pending.current ? { ...draft, request_id: pending.current.id } : draft;
        await sendMe(item ? "PATCH" : "POST", path, token, body);
        onDone("บันทึกบัญชีเรียบร้อยแล้ว");
      }
    } catch (reason) {
      if (reason instanceof ApiError && reason.status === 401) requireAuth();
      else if (reason instanceof ApiError && reason.field && reason.detail) {
        const editable = ["name", "kind", "icon", "hue", "opening_balance_baht"].includes(reason.field);
        setField({ field: editable ? reason.field : "form", message: reason.detail });
      } else setError(true);
    } finally {
      busy.current = false;
      setSending(false);
    }
  };

  const submit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const balance = normalizeAmount(opening, true);
    if (!name.trim()) { setField({ field: "name", message: "กรุณากรอกชื่อบัญชี" }); return; }
    if (!balance.ok) { setField({ field: "opening_balance_baht", message: balance.error }); return; }
    void run("save", { name: name.trim(), kind, icon, hue, opening_balance_baht: balance.value });
  };

  const hint = (key: string) => <FieldHint message={field?.field === key ? field.message : null} />;
  return (
    <form onSubmit={submit} className="space-y-4" noValidate>
      <fieldset disabled={sending} className="min-w-0 space-y-4">
        <div>
          <label htmlFor={`${id}-name`} className="text-sm text-muted">ชื่อบัญชี</label>
          <input id={`${id}-name`} className={`mt-1 ${inputBase}`} value={name} maxLength={40}
            autoComplete="off" readOnly={item?.is_main} onChange={(event) => setName(event.target.value)} />
          {hint("name")}
        </div>
        <div>
          <label htmlFor={`${id}-kind`} className="text-sm text-muted">ประเภทบัญชี</label>
          <select id={`${id}-kind`} disabled={item?.is_main} className={`mt-1 ${inputBase}`} value={kind}
            onChange={(event) => setKind(event.target.value as AccountBody["kind"])}>
            {Object.entries(ACCOUNT_KINDS).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
          </select>
          {hint("kind")}
        </div>
        <div>
          <label htmlFor={`${id}-opening`} className="text-sm text-muted">ยอดเริ่มต้น (บาท)</label>
          <input id={`${id}-opening`} className={`mt-1 tabular-nums ${inputBase}`} value={opening}
            inputMode={kind === "debt" ? "text" : "decimal"} onChange={(event) => setOpening(event.target.value)} />
          {kind === "debt" && <p className="mt-1 text-xs text-muted">กรุณาระบุยอดหนี้เป็นจำนวนติดลบ เช่น −500</p>}
          {hint("opening_balance_baht")}
        </div>
        <div className="flex items-end gap-2">
          <div className="mb-1"><CategoryIcon category="" look={isIconKey(icon) && isHueKey(hue) ? { icon, hue } : null} /></div>
          <div className="grid min-w-0 flex-1 grid-cols-2 gap-2">
            <div className="min-w-0">
              <label htmlFor={`${id}-icon`} className="text-sm text-muted">ไอคอน</label>
              <select id={`${id}-icon`} className={`mt-1 ${inputBase}`} value={icon} onChange={(event) => setIcon(event.target.value)}>
                {ICON_KEYS.map((key) => <option key={key} value={key}>{ICON_LABELS[key]}</option>)}
              </select>
              {hint("icon")}
            </div>
            <div className="min-w-0">
              <label htmlFor={`${id}-hue`} className="text-sm text-muted">สี</label>
              <select id={`${id}-hue`} className={`mt-1 ${inputBase}`} value={hue} onChange={(event) => setHue(event.target.value)}>
                {HUE_KEYS.map((key) => <option key={key} value={key}>{HUE_LABELS[key]}</option>)}
              </select>
              {hint("hue")}
            </div>
          </div>
        </div>
        {hint("form")}
        {error && <InlineError />}
        <div className="flex gap-2">
          <button type="button" onClick={onCancel} className={`${btnSecondary} flex-1`}>กลับ</button>
          <button type="submit" className={`${btnPrimary} flex-1`}>บันทึกบัญชี</button>
        </div>
      </fieldset>
      {item && !item.is_main && (
        <div className="space-y-2 border-t border-line pt-2">
          {confirm ? (
            <>
              <p className="text-sm text-muted">บัญชีที่มีรายการจะถูกเก็บถาวรและยังสามารถดูประวัติได้</p>
              <div className="flex flex-wrap gap-2">
                <button type="button" className={btnDanger} disabled={sending} onClick={() => void run("delete")}>ยืนยันการลบ</button>
                <button type="button" className={btnGhost} disabled={sending} onClick={() => setConfirm(false)}>ยกเลิก</button>
              </div>
            </>
          ) : (
            <div className="flex flex-wrap gap-1">
              <button type="button" className={btnGhost} disabled={sending} onClick={() => void run("archive")}>
                {item.archived ? "เปิดใช้บัญชีอีกครั้ง" : "เก็บถาวร"}
              </button>
              <button type="button" className={`${btnGhost} text-expense-ink`} disabled={sending}
                onClick={() => setConfirm(true)}>ลบบัญชี</button>
            </div>
          )}
        </div>
      )}
    </form>
  );
}
