import { useId, useLayoutEffect, useRef, useState, type FormEvent } from "react";
import {
  ApiError,
  createRequestId,
  sendMe,
  type CategoryCreateBody,
  type CategoryDeleteResponse,
  type CategoryItem,
  type CategoryUpdateBody,
} from "../api";
import { useCategories, useRefreshCategories } from "../categories";
import type { CategoryLook } from "../category_lookup";
import { HUE_KEYS, ICON_KEYS, iconPath, isHueKey, isIconKey, type HueKey, type IconKey } from "../category_style";
import { useBumpDataVersion } from "../data_version";
import { useSession } from "../session";
import { CategoryIcon } from "./CategoryIcon";
import {
  BottomSheetDialog,
  CONFLICT_HINT,
  FALLBACK_FIELD_HINT,
  FieldHint,
  type FieldError,
} from "./TransactionSheetFields";
import {
  btnDanger,
  btnDangerSolid,
  btnPrimary,
  btnSecondary,
  Empty,
  InlineError,
  inputBase,
  noticeGood,
  Segmented,
  Skeleton,
  transactionOptions,
} from "./ui";

type Kind = CategoryItem["transaction_type"];

// Mirrors the server limits in repository.py (user_categories).
export const MAX_USER_CATEGORIES = 30;
export const MAX_CATEGORY_NAME = 40;
export const MAX_CATEGORY_KEYWORDS = 20;
export const MAX_CATEGORY_KEYWORD = 40;
const FALLBACK: Record<Kind, string> = { expense: "อื่นๆ", income: "รายรับอื่นๆ" };
const FIELDS: ReadonlySet<string> = new Set(["name", "icon", "hue", "keywords", "confirm"]);

export const ICON_LABELS: Record<IconKey, string> = {
  food: "อาหาร", transport: "เดินทาง", housing: "ที่พัก", bills: "บิล", education: "การศึกษา",
  health: "สุขภาพ", shopping: "ชอปปิง", entertainment: "บันเทิง", other: "อื่นๆ",
  salary: "เงินเดือน", sales: "ขายของ", freelance: "งานพิเศษ", received: "เงินได้รับ", "other-income": "รายรับอื่น",
  coffee: "กาแฟ", pets: "สัตว์เลี้ยง", gifts: "ของขวัญ", games: "เกม", clothes: "เสื้อผ้า", phone: "โทรศัพท์",
  fitness: "ออกกำลังกาย", travel: "ท่องเที่ยว", music: "ดนตรี", beauty: "ความงาม", groceries: "ของใช้เข้าบ้าน",
  family: "ครอบครัว",
};

export const HUE_LABELS: Record<HueKey, string> = {
  orange: "ส้ม", blue: "น้ำเงิน", teal: "เขียวอมฟ้า", slate: "เทาอมฟ้า", indigo: "คราม",
  cyan: "ฟ้า", violet: "ม่วง", amber: "เหลืองอำพัน", grey: "เทา", green: "เขียว",
};

function lookOf(item: CategoryItem): CategoryLook | null {
  return isIconKey(item.icon) && isHueKey(item.hue) ? { icon: item.icon, hue: item.hue } : null;
}

function sameWord(a: string, b: string): boolean {
  return a.toLocaleLowerCase("th") === b.toLocaleLowerCase("th");
}

type View = { mode: "list" } | { mode: "edit"; item: CategoryItem | null };

/** Settings -> หมวดหมู่: the 14 defaults (read-only) plus the user's own categories. */
export function CategoriesSheet({ onClose }: { onClose: () => void }) {
  const [kind, setKind] = useState<Kind>("expense");
  const [view, setView] = useState<View>({ mode: "list" });
  const [status, setStatus] = useState<string | null>(null);
  const title = view.mode === "list" ? "หมวดหมู่" : view.item ? "แก้ไขหมวด" : "เพิ่มหมวด";
  const bodyRef = useRef<HTMLDivElement>(null);

  // The sheet itself scrolls; user rows sit below the 9-14 defaults, so without this the editor
  // (and the list after a save, whose notice is at the top) would open part-way down.
  useLayoutEffect(() => {
    const sheet = bodyRef.current?.closest<HTMLElement>('[role="dialog"], dialog');
    if (sheet) sheet.scrollTop = 0;
  }, [view]);

  return (
    <BottomSheetDialog title={title} onClose={onClose}>
      <div ref={bodyRef}>
      {view.mode === "edit" ? (
        <CategoryEditor
          key={view.item?.id ?? "new"}
          kind={view.item?.transaction_type ?? kind}
          item={view.item}
          onCancel={() => setView({ mode: "list" })}
          onDone={(message) => {
            setStatus(message);
            setView({ mode: "list" });
          }}
        />
      ) : (
        <CategoryList
          kind={kind}
          status={status}
          onKindChange={(next) => {
            setKind(next);
            setStatus(null);
          }}
          onOpen={(item) => {
            setStatus(null);
            setView({ mode: "edit", item });
          }}
        />
      )}
      </div>
    </BottomSheetDialog>
  );
}

function CategoryList({ kind, status, onKindChange, onOpen }: {
  kind: Kind;
  status: string | null;
  onKindChange: (next: Kind) => void;
  onOpen: (item: CategoryItem | null) => void;
}) {
  const { data, error, retry } = useCategories();
  const all: CategoryItem[] = data?.items
    ?? (data ? (["expense", "income"] as const).flatMap((type) => data[type].map((name) => ({
      id: null, name, transaction_type: type, icon: "other", hue: "grey", keywords: [], is_default: true,
    }))) : []);
  const rows = all.filter((item) => item.transaction_type === kind);
  const ownCount = all.filter((item) => !item.is_default).length;
  const full = ownCount >= MAX_USER_CATEGORIES;

  let body;
  if (error && !data) body = <InlineError onRetry={retry} />;
  else if (!data) body = <Skeleton className="h-48" />;
  else if (rows.length === 0) body = <Empty title="ยังไม่มีหมวด" />;
  else {
    body = (
      <ul aria-label={kind === "expense" ? "หมวดรายจ่าย" : "หมวดรายรับ"} className="divide-y divide-line">
        {rows.map((item) => (
          <li key={`${item.is_default ? "d" : "u"}:${item.id ?? item.name}`}>
            {item.is_default ? (
              <div className="flex min-h-14 items-center gap-3 py-2">
                <CategoryIcon category={item.name} type={kind} look={null} />
                <span className="min-w-0 flex-1 truncate font-medium">{item.name}</span>
                <span className="shrink-0 rounded-full bg-track px-2 py-0.5 text-xs text-ink-2">ตั้งต้น</span>
              </div>
            ) : (
              <button
                type="button"
                aria-label={`แก้ไขหมวด ${item.name}`}
                onClick={() => onOpen(item)}
                className="flex min-h-14 w-full items-center gap-3 rounded-lg py-2 text-left transition-colors duration-100 active:bg-track"
              >
                <CategoryIcon category={item.name} type={kind} look={lookOf(item)} />
                <span className="min-w-0 flex-1">
                  <span className="block truncate font-medium">{item.name}</span>
                  {item.keywords.length > 0 && (
                    <span className="block truncate text-xs text-muted">{item.keywords.join(" · ")}</span>
                  )}
                </span>
                <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" strokeWidth="1.7"
                  strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" className="shrink-0 text-muted">
                  <path d="M9 6l6 6-6 6" />
                </svg>
              </button>
            )}
          </li>
        ))}
      </ul>
    );
  }

  return (
    <div className="space-y-4">
      <Segmented label="ประเภทหมวด" value={kind} options={transactionOptions} onChange={onKindChange} />
      {status && <div role="status" className={noticeGood}>{status}</div>}
      {body}
      <p className="text-sm text-muted">
        ไม่สามารถแก้ไขหรือลบหมวดตั้งต้นได้ · หมวดของคุณ {ownCount}/{MAX_USER_CATEGORIES}
        {full ? " ครบจำนวนแล้ว กรุณาลบหมวดที่ไม่ใช้ก่อนเพิ่มใหม่" : ""}
      </p>
      <button
        type="button"
        disabled={!data || full}
        onClick={() => onOpen(null)}
        className={`${btnPrimary} w-full gap-2`}
      >
        <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" strokeWidth="2"
          strokeLinecap="round" aria-hidden="true">
          <path d="M12 5v14M5 12h14" />
        </svg>
        เพิ่มหมวด
      </button>
    </div>
  );
}

function CategoryEditor({ kind, item, onCancel, onDone }: {
  kind: Kind;
  item: CategoryItem | null;
  onCancel: () => void;
  onDone: (message: string) => void;
}) {
  const { token, requireAuth } = useSession();
  const refresh = useRefreshCategories();
  const bump = useBumpDataVersion();
  const nameId = useId();
  const keywordId = useId();
  const [name, setName] = useState(item?.name ?? "");
  const [icon, setIcon] = useState<IconKey>(
    item && isIconKey(item.icon) ? item.icon : kind === "income" ? "other-income" : "other",
  );
  const [hue, setHue] = useState<HueKey>(item && isHueKey(item.hue) ? item.hue : "blue");
  const [keywords, setKeywords] = useState<string[]>(item?.keywords ?? []);
  const [draft, setDraft] = useState("");
  const [fieldError, setFieldError] = useState<FieldError | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [sending, setSending] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const busy = useRef(false);
  // Same request_id while retrying identical values; a fresh one once anything changes.
  const pendingRequest = useRef<{ signature: string; id: string } | null>(null);
  const editingId = item?.id ?? null;

  const errorFor = (field: string) => (fieldError?.field === field ? fieldError.message : null);
  const clearField = (field: string) => {
    if (fieldError?.field === field) setFieldError(null);
    setErrorMessage(null);
  };

  // Returns the list with the draft word added, or null (and a hint) when it cannot be added.
  const withDraft = (list: string[]): string[] | null => {
    const word = draft.trim().replace(/\s+/g, " ");
    if (!word) return list;
    if (word.length > MAX_CATEGORY_KEYWORD) {
      setFieldError({ field: "keywords", message: `คำแต่ละคำต้องยาวไม่เกิน ${MAX_CATEGORY_KEYWORD} ตัวอักษร` });
      return null;
    }
    if (list.some((existing) => sameWord(existing, word))) {
      setFieldError({ field: "keywords", message: `มีคำว่า “${word}” อยู่แล้ว` });
      return null;
    }
    if (list.length >= MAX_CATEGORY_KEYWORDS) {
      setFieldError({ field: "keywords", message: `เพิ่มคำได้ไม่เกิน ${MAX_CATEGORY_KEYWORDS} คำ` });
      return null;
    }
    return [...list, word];
  };

  const addKeyword = () => {
    const next = withDraft(keywords);
    if (!next || next === keywords) return;
    setKeywords(next);
    setDraft("");
    clearField("keywords");
  };

  const handleError = (error: unknown, fallback: string) => {
    if (error instanceof ApiError && error.status === 401) {
      requireAuth();
    } else if (error instanceof ApiError && error.code === "INVALID_FIELD" && error.field && FIELDS.has(error.field)) {
      setFieldError({ field: error.field, message: error.detail ?? FALLBACK_FIELD_HINT });
    } else if (error instanceof ApiError && error.code === "NOT_FOUND") {
      refresh();
      setErrorMessage("ไม่พบหมวดนี้ อาจถูกลบไปก่อนหน้านี้");
    } else if (error instanceof ApiError && error.code === "CONFLICT") {
      setErrorMessage(error.detail ?? CONFLICT_HINT);
    } else if (error instanceof ApiError && error.detail) {
      setErrorMessage(error.detail);
    } else {
      setErrorMessage(fallback);
    }
  };

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (!token || busy.current) return;
    setErrorMessage(null);
    const trimmed = name.trim();
    if (!trimmed) {
      setFieldError({ field: "name", message: "กรุณาระบุชื่อหมวด" });
      return;
    }
    if (trimmed.length > MAX_CATEGORY_NAME) {
      setFieldError({ field: "name", message: `ชื่อหมวดต้องยาวไม่เกิน ${MAX_CATEGORY_NAME} ตัวอักษร` });
      return;
    }
    // A word still in the box counts, so nothing typed is silently dropped.
    const words = withDraft(keywords);
    if (!words) return;
    if (words !== keywords) {
      setKeywords(words);
      setDraft("");
    }
    const base: CategoryUpdateBody = { name: trimmed, icon, hue, keywords: words };

    busy.current = true;
    setSending(true);
    setFieldError(null);
    try {
      if (editingId !== null) {
        await sendMe<CategoryItem>("PATCH", `/api/me/categories/${editingId}`, token, base);
      } else {
        const signature = JSON.stringify([kind, base]);
        if (pendingRequest.current?.signature !== signature) {
          pendingRequest.current = { signature, id: createRequestId() };
        }
        const body: CategoryCreateBody = { request_id: pendingRequest.current.id, transaction_type: kind, ...base };
        await sendMe<CategoryItem>("POST", "/api/me/categories", token, body);
        pendingRequest.current = null;
      }
      busy.current = false;
      refresh();
      bump();
      onDone(editingId !== null ? `บันทึกหมวด ${trimmed} เรียบร้อยแล้ว` : `เพิ่มหมวด ${trimmed} เรียบร้อยแล้ว`);
    } catch (error) {
      busy.current = false;
      setSending(false);
      handleError(error, "บันทึกหมวดไม่สำเร็จ กรุณาลองอีกครั้ง");
    }
  };

  const remove = async () => {
    if (!token || editingId === null || busy.current) return;
    busy.current = true;
    setSending(true);
    setErrorMessage(null);
    setFieldError(null);
    try {
      const result = await sendMe<CategoryDeleteResponse>("DELETE", `/api/me/categories/${editingId}`, token, { confirm: true });
      busy.current = false;
      refresh();
      bump();
      const moved = typeof result?.moved === "number" ? result.moved : 0;
      const target = typeof result?.moved_to === "string" ? result.moved_to : FALLBACK[kind];
      onDone(moved > 0 ? `ลบหมวด ${item?.name} เรียบร้อยแล้ว ย้าย ${moved} รายการไปที่ ${target}` : `ลบหมวด ${item?.name} เรียบร้อยแล้ว`);
    } catch (error) {
      busy.current = false;
      setSending(false);
      handleError(error, "ลบหมวดไม่สำเร็จ กรุณาลองอีกครั้ง");
    }
  };

  const look: CategoryLook = { icon, hue };
  const nameError = errorFor("name");
  const keywordError = errorFor("keywords");

  return (
    <form onSubmit={(event) => void submit(event)} noValidate className="space-y-5">
      <div className="flex items-center gap-3 rounded-xl bg-track p-3">
        <CategoryIcon category={name.trim() || "หมวดใหม่"} type={kind} look={look} />
        <div className="min-w-0">
          <p className="truncate font-medium">{name.trim() || "หมวดใหม่"}</p>
          <p className="text-xs text-ink-2">{kind === "expense" ? "รายจ่าย" : "รายรับ"}</p>
        </div>
      </div>

      <div>
        <label htmlFor={nameId} className="text-sm text-muted">ชื่อหมวด</label>
        <input
          id={nameId}
          name="name"
          value={name}
          maxLength={MAX_CATEGORY_NAME}
          disabled={sending}
          autoComplete="off"
          placeholder="เช่น กาแฟ"
          aria-invalid={nameError !== null}
          onChange={(event) => {
            setName(event.target.value);
            clearField("name");
          }}
          className={`mt-1 ${inputBase}${nameError ? " border-negative" : ""}`}
        />
        <FieldHint message={nameError} />
      </div>

      <div>
        <p className="text-sm text-muted">ไอคอน</p>
        <div role="radiogroup" aria-label="ไอคอน" className="mt-2 grid grid-cols-5 gap-2">
          {ICON_KEYS.map((key) => {
            const selected = icon === key;
            return (
              <button
                key={key}
                type="button"
                role="radio"
                aria-checked={selected}
                aria-label={ICON_LABELS[key]}
                disabled={sending}
                onClick={() => {
                  setIcon(key);
                  clearField("icon");
                }}
                className={`grid min-h-11 aspect-square place-items-center rounded-xl border-2 transition-colors duration-150 ${
                  selected ? "border-brand" : "border-transparent"
                }`}
                style={{ color: `var(--color-hue-${hue})`, backgroundColor: `var(--color-hue-${hue}-soft)` }}
              >
                <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor"
                  strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                  <path d={iconPath(key)} />
                </svg>
              </button>
            );
          })}
        </div>
        <FieldHint message={errorFor("icon")} />
      </div>

      <div>
        <p className="text-sm text-muted">สี</p>
        <div role="radiogroup" aria-label="สี" className="mt-2 grid grid-cols-5 gap-2">
          {HUE_KEYS.map((key) => {
            const selected = hue === key;
            return (
              <button
                key={key}
                type="button"
                role="radio"
                aria-checked={selected}
                aria-label={HUE_LABELS[key]}
                disabled={sending}
                onClick={() => {
                  setHue(key);
                  clearField("hue");
                }}
                className={`grid min-h-11 place-items-center rounded-full border-2 transition-colors duration-150 ${
                  selected ? "border-brand" : "border-transparent"
                }`}
              >
                <span
                  aria-hidden="true"
                  className="grid size-7 place-items-center rounded-full text-card"
                  style={{ backgroundColor: `var(--color-hue-${key})` }}
                >
                  {selected && (
                    <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" strokeWidth="2.5"
                      strokeLinecap="round" strokeLinejoin="round">
                      <path d="M5 12l5 5 9-10" />
                    </svg>
                  )}
                </span>
              </button>
            );
          })}
        </div>
        <FieldHint message={errorFor("hue")} />
      </div>

      <div>
        <label htmlFor={keywordId} className="text-sm text-muted">
          คำที่ใช้จับคู่ ({keywords.length}/{MAX_CATEGORY_KEYWORDS})
        </label>
        <p className="text-xs text-muted">เมื่อข้อความในแชตมีคำเหล่านี้ ระบบจะจัดเข้าหมวดนี้</p>
        <div className="mt-2 flex gap-2">
          <input
            id={keywordId}
            value={draft}
            maxLength={MAX_CATEGORY_KEYWORD}
            disabled={sending}
            autoComplete="off"
            placeholder="เช่น ลาเต้"
            aria-invalid={keywordError !== null}
            onChange={(event) => {
              setDraft(event.target.value);
              clearField("keywords");
            }}
            onKeyDown={(event) => {
              if (event.key === "Enter") {
                event.preventDefault();
                addKeyword();
              }
            }}
            className={`${inputBase} min-w-0 flex-1${keywordError ? " border-negative" : ""}`}
          />
          <button
            type="button"
            disabled={sending || !draft.trim()}
            onClick={addKeyword}
            className={`${btnSecondary} shrink-0`}
          >
            เพิ่มคำ
          </button>
        </div>
        <FieldHint message={keywordError} />
        {keywords.length > 0 && (
          <ul aria-label="คำที่ใช้จับคู่" className="mt-2 flex flex-wrap gap-2">
            {keywords.map((word) => (
              <li key={word} className="flex min-w-0 max-w-full items-center rounded-full bg-track pl-3 text-sm">
                <span className="min-w-0 truncate">{word}</span>
                <button
                  type="button"
                  aria-label={`ลบคำ ${word}`}
                  disabled={sending}
                  onClick={() => {
                    setKeywords(keywords.filter((existing) => existing !== word));
                    clearField("keywords");
                  }}
                  className="grid size-11 shrink-0 place-items-center rounded-full text-muted hover:text-ink"
                >
                  <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" strokeWidth="1.7"
                    strokeLinecap="round" aria-hidden="true">
                    <path d="M6 6l12 12M18 6L6 18" />
                  </svg>
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>

      {errorMessage && <InlineError message={errorMessage} />}

      <div className="flex gap-3">
        <button type="button" disabled={sending} onClick={onCancel} className={`${btnSecondary} flex-1`}>
          ยกเลิก
        </button>
        <button type="submit" disabled={sending} className={`${btnPrimary} flex-1`}>
          {sending && !confirming ? "กำลังบันทึก…" : "บันทึก"}
        </button>
      </div>

      {editingId !== null && (
        <div className="border-t border-line pt-4">
          {!confirming ? (
            <button
              type="button"
              disabled={sending}
              onClick={() => {
                setConfirming(true);
                setErrorMessage(null);
              }}
              className={`${btnDanger} w-full`}
            >
              ลบหมวดนี้
            </button>
          ) : (
            <div role="alert" className="space-y-3 rounded-xl border border-expense-ink bg-expense-soft p-4">
              <p className="font-medium text-negative">ยืนยันลบหมวด {item?.name}</p>
              <p className="text-sm text-ink-2">
                รายการทั้งหมดในหมวดนี้จะย้ายไปที่ “{FALLBACK[kind]}” ยอดรวมไม่เปลี่ยน และคำที่จำไว้สำหรับหมวดนี้จะถูกลบ
              </p>
              <FieldHint message={errorFor("confirm")} />
              <div className="flex gap-3">
                <button type="button" disabled={sending} onClick={() => setConfirming(false)} className={`${btnSecondary} flex-1`}>
                  ยกเลิก
                </button>
                <button type="button" disabled={sending} onClick={() => void remove()} className={`${btnDangerSolid} flex-1`}>
                  {sending ? "กำลังลบ…" : "ยืนยันลบ"}
                </button>
              </div>
            </div>
          )}
        </div>
      )}
    </form>
  );
}
