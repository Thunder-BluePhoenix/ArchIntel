import type { Severity } from "@/lib/types";

const STYLES: Record<Severity, string> = {
  critical: "bg-red-500/20 text-red-300 border-red-500/40",
  high: "bg-orange-500/20 text-orange-300 border-orange-500/40",
  medium: "bg-yellow-500/20 text-yellow-300 border-yellow-500/40",
  low: "bg-sky-500/20 text-sky-300 border-sky-500/40",
  info: "bg-neutral-700/40 text-neutral-300 border-neutral-600/40",
};

const FAMILY_STYLES: Record<string, string> = {
  coverage: "bg-emerald-500/15 text-emerald-300 border-emerald-500/30",
  consistency: "bg-violet-500/15 text-violet-300 border-violet-500/30",
  staleness: "bg-amber-500/15 text-amber-300 border-amber-500/30",
  optimization: "bg-cyan-500/15 text-cyan-300 border-cyan-500/30",
  infrastructure: "bg-rose-500/15 text-rose-300 border-rose-500/30",
};

export function SeverityBadge({ severity }: { severity: Severity }) {
  return (
    <span
      className={`inline-block rounded border px-1.5 py-0.5 text-[10px] font-medium uppercase ${STYLES[severity]}`}
    >
      {severity}
    </span>
  );
}

export function FamilyBadge({ family }: { family: string }) {
  const cls = FAMILY_STYLES[family] ?? FAMILY_STYLES.coverage;
  return (
    <span className={`inline-block rounded border px-1.5 py-0.5 text-[10px] uppercase ${cls}`}>
      {family}
    </span>
  );
}
