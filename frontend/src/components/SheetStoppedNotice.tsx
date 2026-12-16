import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { sendMe } from "../api";
import { useSession } from "../session";
import { btnSecondary } from "./ui";

/** Says once that the linked Google Sheet stopped. It stays until the page is left; Settings keeps the details. */
export function SheetStoppedNotice() {
  const { token, summary, refreshSummary } = useSession();
  const stopped = summary?.sheet_stopped === true;
  const [shown, setShown] = useState(stopped);

  useEffect(() => {
    if (!stopped || !token) return;
    setShown(true);
    // A failed report only means the notice shows again next time.
    sendMe("POST", "/api/me/sheet/notice-seen", token, {}).then(() => refreshSummary?.(), () => {});
  }, [stopped, token, refreshSummary]);

  if (!shown) return null;
  return (
    <div role="alert" className="space-y-3 rounded-2xl border border-line bg-card p-4 shadow-card">
      <div className="space-y-1">
        <p className="font-medium text-negative">ระบบหยุดส่งรายการลงชีตชั่วคราว</p>
        <p className="text-sm text-ink-2">การบันทึกรายการยังใช้งานได้ตามปกติ กรุณาตรวจสอบชีตที่เชื่อมไว้</p>
      </div>
      <Link to="/settings?section=sheets" className={`${btnSecondary} w-full`}>ตรวจสอบชีต</Link>
    </div>
  );
}
