"use client";

import Link from "next/link";

import { api } from "@/lib/api";
import type { HealthDragger, HealthReport, HealthTrendPoint } from "@/lib/types";

function tier(score: number | null | undefined): string {
  if (score == null) return "text-neutral-500";
  if (score >= 80) return "text-green-400";
  if (score >= 60) return "text-yellow-400";
  if (score >= 40) return "text-orange-400";
  return "text-red-400";
}

function barColor(score: number | null | undefined): string {
  if (score == null) return "bg-neutral-600";
  if (score >= 80) return "bg-green-500";
  if (score >= 60) return "bg-yellow-500";
  if (score >= 40) return "bg-orange-500";
  return "bg-red-500";
}

const SUBS: { key: keyof HealthReport["sub_scores"]; label: string }[] = [
  { key: "test_coverage", label: "Test coverage" },
  { key: "doc_coverage", label: "Doc coverage" },
  { key: "staleness", label: "Staleness" },
  { key: "dead_code", label: "Dead code" },
];

export function HealthCard({ repoId, report }: { repoId: string; report: HealthReport }) {
  const overall = report.overall;
  return (
    <div className="space-y-6">
      <div className="flex items-center gap-6 rounded-lg border border-neutral-800 bg-neutral-900/50 p-6">
        <div className="text-center">
          <div className={`text-5xl font-semibold ${tier(overall)}`}>
            {overall == null ? "—" : Math.round(overall)}
          </div>
          <div className="mt-1 text-xs text-neutral-500">health</div>
          {/* eslint-disable-next-line @next/next/no-img-element -- dynamic SVG badge from the API */}
          <img src={api.repoHealthBadgeUrl(repoId)} alt="health badge" className="mt-3 h-5" />
        </div>
        <div className="flex-1 space-y-2">
          {SUBS.map(({ key, label }) => {
            const v = report.sub_scores[key];
            return (
              <div key={key}>
                <div className="flex justify-between text-xs">
                  <span className="text-neutral-400">{label}</span>
                  <span className="text-neutral-300">{v == null ? "n/a" : `${Math.round(v)}`}</span>
                </div>
                <div className="mt-0.5 h-1.5 w-full overflow-hidden rounded-full bg-neutral-800">
                  <div
                    className={`h-full ${barColor(v)}`}
                    style={{ width: `${v == null ? 0 : Math.max(2, v)}%` }}
                  />
                </div>
              </div>
            );
          })}
        </div>
        <Sparkline points={report.trend} />
      </div>

      {report.staleness_confidence === "low" && (
        <p className="text-xs text-neutral-500">
          Staleness shown with low confidence (no commit history available for this index).
        </p>
      )}

      <div className="grid gap-4 sm:grid-cols-2">
        {SUBS.map(({ key, label }) => (
          <Draggers key={key} repoId={repoId} title={label} items={report.draggers[key] ?? []} />
        ))}
      </div>
    </div>
  );
}

function Sparkline({ points }: { points: HealthTrendPoint[] }) {
  const vals = points.map((p) => p.overall).filter((v): v is number => v != null);
  if (vals.length < 2) return <div className="w-28 text-center text-xs text-neutral-600">no trend yet</div>;
  const w = 112;
  const h = 40;
  const min = Math.min(...vals);
  const max = Math.max(...vals);
  const span = max - min || 1;
  const step = w / (vals.length - 1);
  const path = vals
    .map((v, i) => `${i === 0 ? "M" : "L"}${(i * step).toFixed(1)},${(h - ((v - min) / span) * h).toFixed(1)}`)
    .join(" ");
  return (
    <svg width={w} height={h} className="shrink-0">
      <path d={path} fill="none" stroke="#a3a3a3" strokeWidth="1.5" />
    </svg>
  );
}

function Draggers({
  repoId,
  title,
  items,
}: {
  repoId: string;
  title: string;
  items: HealthDragger[];
}) {
  if (items.length === 0) return null;
  return (
    <div className="rounded-md border border-neutral-800 p-3">
      <div className="mb-2 flex items-center justify-between">
        <span className="text-sm text-neutral-300">Dragging down: {title}</span>
        <Link href={`/repo/${repoId}/gaps`} className="text-xs text-neutral-500 underline">
          all gaps →
        </Link>
      </div>
      <ul className="space-y-1 text-xs text-neutral-400">
        {items.slice(0, 5).map((d) => (
          <li key={d.gap_id} className="truncate">
            <span className="text-neutral-600">{d.score.toFixed(2)}</span> {d.title}
          </li>
        ))}
      </ul>
    </div>
  );
}
