import { lazy, Suspense, useEffect, useState } from "react";
import { BrowserRouter, Navigate, Route, Routes, useLocation } from "react-router-dom";
import { AddSheetProvider } from "./add_sheet";
import { AiProposalLink } from "./ai_proposal_link";
import { CategoryLookupProvider } from "./categories";
import { TabBar, TABS } from "./components/TabBar";
import { btnPrimary, btnSecondary, Card, Skeleton } from "./components/ui";
import { tripFundUrl } from "./liff";
import { Savings } from "./routes/Savings";
import { Settings } from "./routes/Settings";
import { Start } from "./routes/Start";
import { Summary } from "./routes/Summary";
import { Transactions } from "./routes/Transactions";
import { ScrollKeeper, useReturnToPlace } from "./scroll";
import { SessionProvider, useSession } from "./session";

// Chart.js only loads when the Analysis tab opens.
const Analysis = lazy(() => import("./routes/Analysis").then((module) => ({ default: module.Analysis })));

export function App() {
  return (
    <BrowserRouter basename="/app">
      <ScrollKeeper>
        <SessionProvider>
          <AddSheetProvider>
            <CategoryLookupProvider>
              <Layout />
            </CategoryLookupProvider>
          </AddSheetProvider>
        </SessionProvider>
      </ScrollKeeper>
    </BrowserRouter>
  );
}

// The start page stands alone: no header, tab bar or + button around it.
function Layout() {
  const { pathname } = useLocation();
  // Each tab names itself for screen readers and in the document title.
  const name = TABS.find((tab) => `/${tab.path}` === pathname.replace(/\/+$/, ""))?.label;
  useEffect(() => {
    document.title = name ? `${name} · MooTun` : "MooTun";
  }, [name]);

  if (pathname === "/start") {
    return (
      <div className="mx-auto flex min-h-dvh max-w-xl flex-col px-gutter pt-[max(1rem,env(safe-area-inset-top))]">
        <Main className="flex flex-1 flex-col" />
      </div>
    );
  }
  return (
    <>
      <div className="mx-auto min-h-dvh max-w-xl px-gutter pt-[max(1.25rem,env(safe-area-inset-top))] pb-[calc(var(--tab-bar-height)+var(--tab-action-rise)+1.25rem+env(safe-area-inset-bottom))]">
        <Header />
        <AiProposalLink />
        <Main name={name} />
      </div>
      <TabBar />
    </>
  );
}

export function Header() {
  // config.json arrives while the session connects; reading the session re-renders then.
  useSession();
  const tripFund = tripFundUrl();
  return (
    <header className="mb-6 flex flex-wrap items-center gap-2">
      <p className="text-lg font-medium">หมูตุ๋น</p>
      {tripFund && (
        <a href={tripFund} className="ms-auto inline-flex min-h-11 items-center gap-2 text-sm text-ink-2 transition-colors duration-150 hover:text-ink">
          <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" strokeWidth="1.5"
            strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
            <path d="M9 7V5a2 2 0 0 1 2-2h2a2 2 0 0 1 2 2v2M4 7h16a1 1 0 0 1 1 1v10a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1V8a1 1 0 0 1 1-1zM3 13h18" />
          </svg>
          หารค่าทริปกลุ่ม (TripFund)
        </a>
      )}
    </header>
  );
}

function Main({ className, name }: { className?: string; name?: string }) {
  return (
    <main className={className}>
      {name && <h1 className="sr-only">{name}</h1>}
      <Screen />
    </main>
  );
}

// Connecting takes a second or two. When LINE or the server never answers, placeholders alone would
// leave no way on.
const SLOW_CONNECTION_MS = 8000;

function Connecting({ message }: { message: string }) {
  const [slow, setSlow] = useState(false);
  useEffect(() => {
    const timer = window.setTimeout(() => setSlow(true), SLOW_CONNECTION_MS);
    return () => window.clearTimeout(timer);
  }, []);
  return (
    <div className="space-y-6" aria-busy="true">
      <p role="status" className={slow ? "text-sm text-ink-2" : "sr-only"}>
        {slow ? "ใช้เวลาเชื่อมต่อนานกว่าปกติ กรุณารอสักครู่ หรือลองอีกครั้ง" : message}
      </p>
      {/* The whole page again: a LINE SDK that hangs cannot be started a second time. */}
      {slow && <button type="button" onClick={() => window.location.reload()} className={btnSecondary}>ลองอีกครั้ง</button>}
      <Skeleton className="h-48 rounded-2xl" />
      <Skeleton className="h-40 rounded-2xl" />
    </div>
  );
}

function Screen() {
  const { phase, message, detail, canLogin, login, reload } = useSession();
  useReturnToPlace(phase === "ready");

  if (phase === "connecting") return <Connecting message={message} />;

  if (phase !== "ready") {
    return (
      <Card>
        <p role="status" aria-live="polite">{message}</p>
        {detail && <p className="mt-2 break-words text-xs text-ink-2">รหัส: {detail}</p>}
        <div className="mt-4 flex flex-wrap gap-3">
          {canLogin && (
            <button type="button" onClick={login} className={btnPrimary}>
              เข้าสู่ระบบ LINE
            </button>
          )}
          <button type="button" onClick={reload} className={btnSecondary}>
            ลองอีกครั้ง
          </button>
        </div>
      </Card>
    );
  }

  return (
    <Routes>
      <Route index element={<Navigate to="/summary" replace />} />
      <Route path="summary" element={<Summary />} />
      <Route path="analysis" element={<Suspense fallback={<Skeleton className="h-72 rounded-2xl" />}><Analysis /></Suspense>} />
      <Route path="transactions" element={<Transactions />} />
      <Route path="savings" element={<Savings />} />
      <Route path="settings" element={<Settings />} />
      <Route path="start" element={<Start />} />
      <Route path="*" element={<Navigate to="/summary" replace />} />
    </Routes>
  );
}
