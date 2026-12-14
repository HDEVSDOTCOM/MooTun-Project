import { useRef, useState } from "react";
import { useLocation } from "react-router-dom";
import { ApiError, sendMe, type AiConsent } from "../api";
import { useMe, useSession } from "../session";
import { btnPrimary, btnSecondary, Card, CardTitle, InlineError } from "./ui";

const PATH = "/api/me/ai-consent";

/** Asked once, on whichever tab is opened first. Settings has its own switch. */
export function AiConsentPrompt() {
  const { pathname } = useLocation();
  const { token, signal, requireAuth } = useSession();
  const { data } = useMe<AiConsent>(PATH);
  const [answered, setAnswered] = useState(false);
  const [sending, setSending] = useState(false);
  const [failed, setFailed] = useState(false);
  const busy = useRef(false);
  if (pathname === "/settings" || answered || data?.enabled !== true || data.consented !== null) return null;

  const answer = async (consented: boolean) => {
    if (!token || signal?.aborted || busy.current) return;
    busy.current = true;
    setSending(true);
    setFailed(false);
    try {
      await sendMe<AiConsent>("PUT", PATH, token, { consented });
      if (!signal?.aborted) setAnswered(true);
    } catch (error) {
      if (signal?.aborted) return;
      if (error instanceof ApiError && error.status === 401) requireAuth();
      else setFailed(true);
    } finally {
      busy.current = false;
      setSending(false);
    }
  };

  return (
    <div className="mb-6">
      <Card>
        <CardTitle>ต้องการให้ AI ช่วยอ่านข้อความหรือไม่</CardTitle>
        <p className="mb-3 text-sm text-muted">
          เมื่อระบบไม่สามารถอ่านข้อความบันทึกรายการได้ ระบบจะส่งข้อความนั้น วันที่ปัจจุบัน ชื่อหมวดหมู่และชื่อบัญชีให้บริการ AI ภายนอก (ผ่าน API)
          โดยไม่ส่ง LINE user ID และไม่บันทึกจนกว่าคุณจะกดบันทึก
        </p>
        {data.notice && <p className="mb-3 text-sm font-semibold">{data.notice}</p>}
        <div className="flex gap-3">
          <button type="button" disabled={sending} className={`${btnPrimary} flex-1`} onClick={() => void answer(true)}>ยินยอม</button>
          <button type="button" disabled={sending} className={`${btnSecondary} flex-1`} onClick={() => void answer(false)}>ไม่ใช้งาน</button>
        </div>
        {failed && <InlineError message="บันทึกการตั้งค่าไม่สำเร็จ กรุณาลองอีกครั้ง" />}
      </Card>
    </div>
  );
}
