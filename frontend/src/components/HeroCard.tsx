import type { CSSProperties, ReactNode } from "react";

const colors = {
  summary: "bg-hero-summary text-on-hero-summary",
  analysis: "bg-hero-analysis text-on-hero-analysis",
  savings: "bg-hero-savings text-on-hero-savings",
};

export function HeroCard({ tab, children, className = "", style, busy }: {
  tab: keyof typeof colors;
  children: ReactNode;
  className?: string;
  style?: CSSProperties;
  busy?: boolean;
}) {
  return <section style={style} aria-busy={busy || undefined} className={`rounded-3xl p-[min(1rem,5vw)] shadow-card sm:p-6 ${colors[tab]} ${className}`}>{children}</section>;
}

export function InsetTile({ children }: { children: ReactNode }) {
  return <div className="@container min-w-0 rounded-2xl bg-hero-tile px-2.5 py-2 text-on-hero-tile sm:p-3">{children}</div>;
}
