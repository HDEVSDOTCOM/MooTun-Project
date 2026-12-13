import { useRef, useState } from "react";
import { ApiError, sendMe, type ExportResponse } from "./api";
import { previewMode } from "./dev/mode";
import { openExternalUrl } from "./liff";
import { useSession } from "./session";

// Share the authenticated download flow between Settings and the Summary shortcut.
export function useCsvExport() {
  const { token, requireAuth, signal } = useSession();
  const available = Boolean(token) && !(import.meta.env.DEV && previewMode);
  const [sending, setSending] = useState(false);
  const [statusMessage, setStatusMessage] = useState<string | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const busy = useRef(false);

  const handleExport = async () => {
    if (!available || !token || signal?.aborted || busy.current) return;
    busy.current = true;
    setSending(true);
    setStatusMessage(null);
    setErrorMessage(null);
    try {
      const response = await sendMe<ExportResponse>("POST", "/api/me/export", token, {});
      if (signal?.aborted) return;
      if (!response || typeof response.url !== "string" || !openExternalUrl(response.url)) {
        setErrorMessage("ไม่สามารถเปิดลิงก์ดาวน์โหลดได้ กรุณาลองอีกครั้ง");
      } else {
        setStatusMessage("กำลังเปิดลิงก์ดาวน์โหลด CSV (ลิงก์ใช้ได้ 10 นาที)");
      }
    } catch (error) {
      if (signal?.aborted) return;
      if (error instanceof ApiError && error.status === 401) {
        requireAuth();
      } else if (error instanceof ApiError && error.code === "NOT_FOUND") {
        setErrorMessage("ยังไม่มีรายการสำหรับส่งออก");
      } else {
        setErrorMessage("ไม่สามารถสร้างลิงก์ดาวน์โหลดได้ชั่วคราว กรุณาลองอีกครั้ง");
      }
    } finally {
      busy.current = false;
      setSending(false);
    }
  };

  return { available, sending, statusMessage, errorMessage, handleExport };
}
