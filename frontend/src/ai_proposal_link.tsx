import { useEffect, useState } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import { useAddSheet } from "./add_sheet";
import { ApiError, getMe } from "./api";
import type { AddPrefill } from "./components/AddSheet";
import { AI_PROPOSAL_SEARCH } from "./ai_proposal_query";
import { useSession } from "./session";

// The chat link contains only an opaque ID. Load the proposed fields with the owner's LINE token.
export function AiProposalLink() {
  const location = useLocation();
  const { pathname, search, hash } = location;
  const navigate = useNavigate();
  const { phase, token, signal, requireAuth } = useSession();
  const { open } = useAddSheet();
  const [failed, setFailed] = useState<AbortSignal | null>(null);

  useEffect(() => {
    if (phase !== "ready" || !token || !signal || signal.aborted || pathname !== "/transactions") return;
    if (!AI_PROPOSAL_SEARCH.test(search)) return;
    const request = new AbortController();
    const abort = () => request.abort();
    signal.addEventListener("abort", abort);
    setFailed(null);
    const consume = () => navigate({ pathname, hash }, { replace: true });
    void getMe<AddPrefill>(`/api/me/ai-proposals/${search.slice(4)}`, token, request.signal).then(
      (prefill) => {
        if (request.signal.aborted) return;
        open({ prefill });
        consume();
      },
      (error: unknown) => {
        if (request.signal.aborted) return;
        if (error instanceof ApiError && error.status === 401) {
          requireAuth(); // Keep the link intact for explicit LIFF login.
          return;
        }
        setFailed(signal);
        consume();
      },
    );
    return () => {
      abort();
      signal.removeEventListener("abort", abort);
    };
  }, [phase, token, signal, pathname, search, hash, navigate, requireAuth, open]);

  return failed && failed === signal && !signal.aborted && pathname === "/transactions" ? (
    <p role="status" className="mb-4 text-sm text-muted">ไม่สามารถเปิดข้อเสนอได้ ลิงก์อาจหมดอายุแล้ว สามารถเพิ่มรายการได้ด้วยปุ่ม +</p>
  ) : null;
}
