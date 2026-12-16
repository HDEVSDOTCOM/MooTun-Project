import { Fragment } from "react";
import { NavLink, useLocation } from "react-router-dom";
import { useAddSheet } from "../add_sheet";
import { releaseScroll } from "../scroll";
import { useSession } from "../session";

const ICONS: Record<string, string> = {
  summary: "M3 11.5 12 4l9 7.5V20a1 1 0 0 1-1 1h-5v-6h-6v6H4a1 1 0 0 1-1-1z",
  analysis: "M5 20V11M12 20V5M19 20v-7",
  transactions: "M8 6h12M8 12h12M8 18h12M4 6h.01M4 12h.01M4 18h.01",
  savings: "M12 3v18M17 7.5C17 5.6 14.8 5 12 5S7 5.9 7 8s2.2 2.6 5 3.2 5 1.4 5 3.6-2.2 3.2-5 3.2-5-.8-5-2.7",
  settings: "M12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6zM19.4 13a7.5 7.5 0 0 0 0-2l2-1.6-2-3.4-2.4 1a7.4 7.4 0 0 0-1.7-1L15 3.5h-4L10.7 6a7.4 7.4 0 0 0-1.7 1l-2.4-1-2 3.4 2 1.6a7.5 7.5 0 0 0 0 2l-2 1.6 2 3.4 2.4-1a7.4 7.4 0 0 0 1.7 1l.3 2.5h4l.3-2.5a7.4 7.4 0 0 0 1.7-1l2.4 1 2-3.4z",
};

// Must match SPA_TABS in webapp_routes.py.
export const TABS = [
  { path: "summary", label: "สรุป" },
  { path: "analysis", label: "วิเคราะห์" },
  { path: "transactions", label: "รายการ" },
  { path: "savings", label: "การออม" },
  { path: "settings", label: "ตั้งค่า" },
] as const;

export function TabBar() {
  const { phase } = useSession();
  const { open } = useAddSheet();
  const { pathname } = useLocation();
  const canAdd = phase === "ready";

  return (
    <nav
      aria-label="เมนูหลัก"
      className="fixed inset-x-0 bottom-0 z-10 border-t border-line bg-card pb-[env(safe-area-inset-bottom)]"
    >
      <ul className={`mx-auto grid max-w-xl ${canAdd ? "grid-cols-[repeat(2,minmax(0,1.5fr))_3.25rem_repeat(3,minmax(0,1fr))]" : "grid-cols-5"}`}>
        {TABS.map((tab, index) => (
          <Fragment key={tab.path}>
            {canAdd && index === 2 && (
              <li className="relative">
                <button
                  type="button"
                  aria-label="เพิ่มรายการ"
                  aria-haspopup="dialog"
                  onClick={() => open()}
                  className="absolute inset-x-0 -top-[var(--tab-action-rise)] mx-auto grid size-11 place-items-center rounded-full bg-brand text-on-brand shadow-action ring-2 ring-card transition-[scale,filter] duration-100 hover:brightness-95 active:scale-[0.96]"
                >
                  <svg viewBox="0 0 24 24" width="24" height="24" fill="none" stroke="currentColor" strokeWidth="2"
                    strokeLinecap="round" aria-hidden="true">
                    <path d="M12 5v14M5 12h14" />
                  </svg>
                </button>
              </li>
            )}
            <li className="min-w-0">
              <NavLink
                to={`/${tab.path}`}
                // Tapping the tab that is already open goes back to the top.
                onClick={() => {
                  if (pathname !== `/${tab.path}`) return;
                  releaseScroll();
                  window.scrollTo?.(0, 0);
                }}
                className={({ isActive }) =>
                  `flex min-h-[var(--tab-bar-height)] flex-col items-center justify-center gap-0.5 rounded-lg text-xs transition-colors duration-100 active:bg-track ${isActive ? "font-medium text-brand" : "text-muted"}`
                }
              >
                <svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" strokeWidth="1.5"
                  strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                  <path d={ICONS[tab.path]} />
                </svg>
                {tab.label}
              </NavLink>
            </li>
          </Fragment>
        ))}
      </ul>
    </nav>
  );
}
